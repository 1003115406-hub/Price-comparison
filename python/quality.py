"""Data-quality gate. Runs at the end of every export (daily CI refresh) and writes docs/data/quality.json.

Hard errors stop the workflow BEFORE the commit step, so the live site keeps the last good data instead of publishing a broken refresh:
  - a store has no items, or lost more than MAX_DROP of its items since the previous export (partial / truncated download)
  - a store's unit coverage fell by more than MAX_COVERAGE_DROP points (a price file changed format)
  - the produce matcher merged less than half of what it merged last time (matcher broke or a feed changed)
  - more than 0.5% of a store's rows have a price <= 0 or above 5,000 ₪ (a stray row is only a warning)
Everything else (old files, low coverage, skipped produce groups) is a warning that is recorded in quality.json.
"""
import datetime
import json
import pathlib
import re

import catalog
import matching
import normalize

MAX_DROP = 0.30
MAX_COVERAGE_DROP = 0.15
MAX_SANE_PRICE_AGOROT = 500_000            # 5,000 ₪ shelf price
MAX_SANE_UNIT_100_AGOROT = 25_000          # 250 ₪ per 100g / 100ml
MAX_SANE_UNIT_EACH_AGOROT = 150_000        # 1,500 ₪ per unit / meter
MAX_SIZE_DISAGREE_RATIO = 2.5
STALE_DAYS = 3


def _path():
    return catalog.DATA_DIR / "quality.json"


def load_previous():
    """Counts from the last published export. Call BEFORE write_split overwrites docs/data/."""
    prev = {}
    try:
        meta = json.loads((catalog.DATA_DIR / "stores.json").read_text(encoding="utf-8"))
        prev["items"] = {s["id"]: s.get("item_count", 0) for s in meta.get("stores", [])}
    except Exception:
        prev["items"] = {}
    try:
        q = json.loads(_path().read_text(encoding="utf-8"))
        prev["coverage"] = {s["id"]: s.get("unit_coverage") for s in q.get("stores", [])}
        prev["produce"] = q.get("produce_groups_merged")
    except Exception:
        prev["coverage"], prev["produce"] = {}, None
    return prev


def build_report(stores, grouped, qreport, previous=None, today=None):
    previous = previous or {"items": {}, "coverage": {}, "produce": None}
    today = today or datetime.date.today()
    errors, warnings, rows = [], [], []
    for s in stores:
        sid, pk = f"{s['chain']}-{s['store_id']}", str(s["id"])
        n = with_unit = local = produce = bad_price = bad_unit = 0
        for g, e in grouped.items():
            if pk not in e[3]:
                continue
            n += 1
            is_produce = g.startswith(matching.PRODUCE_PREFIX)
            produce += is_produce
            local += g.startswith("LOCAL:") and not is_produce
            info = e[4].get(pk, {})
            if info.get("f"):
                with_unit += 1
            price = e[3][pk]
            if price <= 0 or price > MAX_SANE_PRICE_AGOROT:
                bad_price += 1
            up = normalize.unit_price_per_base(price, info) if price > 0 else None
            if up is not None:
                val = up[0]
                limit = MAX_SANE_UNIT_100_AGOROT if info.get("f") in ("g", "ml") else MAX_SANE_UNIT_EACH_AGOROT
                if val > limit:
                    bad_unit += 1
        cov = round(with_unit / n, 3) if n else 0
        age = None
        m = re.match(r"(\d\d)\.(\d\d)\.(\d{4})", s.get("file_date") or "")
        if m:
            age = (today - datetime.date(int(m[3]), int(m[2]), int(m[1]))).days
        rows.append({"id": sid, "items": n, "local_items": local, "produce_items": produce, "unit_coverage": cov,
                     "bad_unit_prices": bad_unit, "file_date": s.get("file_date"), "age_days": age})
        if n == 0:
            errors.append(f"{sid}: no items")
        if bad_price:
            (errors if bad_price > max(5, n * 0.005) else warnings).append(f"{sid}: {bad_price} rows with a price <= 0 or above 5,000 ₪")
        if bad_unit:
            (errors if bad_unit > max(5, n * 0.005) else warnings).append(f"{sid}: {bad_unit} rows with an absurd unit price")
        prev_n = previous["items"].get(sid)
        if prev_n and n < prev_n * (1 - MAX_DROP):
            errors.append(f"{sid}: item count fell from {prev_n} to {n}")
        prev_c = (previous["coverage"] or {}).get(sid)
        if prev_c and cov < prev_c - MAX_COVERAGE_DROP:
            errors.append(f"{sid}: unit coverage fell from {prev_c} to {cov}")
        if age is not None and age >= STALE_DAYS:
            warnings.append(f"{sid}: price file is {age} days old")
        if cov < 0.5:
            warnings.append(f"{sid}: only {cov:.0%} of items have a unit/size, size warnings are limited")
    size_disagreements = 0
    for g, e in grouped.items():
        if g.startswith("LOCAL:"):
            continue
        fam_vals = {}
        for pk, inf in e[4].items():
            f, z = inf.get("f"), inf.get("z")
            if f in ("g", "ml", "u", "m") and z and z > 0:
                fam_vals.setdefault(f, []).append((pk, float(z)))
        for f, items in fam_vals.items():
            if len(items) < 2:
                continue
            zs = [z for _, z in items]
            if max(zs) / min(zs) > MAX_SIZE_DISAGREE_RATIO:
                size_disagreements += 1
    if size_disagreements:
        warnings.append(f"{size_disagreements} GTINs have cross-branch size ratio > {MAX_SIZE_DISAGREE_RATIO}x")
    merged = qreport.get("produce_groups_merged", 0)
    if previous.get("produce") and merged < previous["produce"] * 0.5:
        errors.append(f"produce matcher merged {merged} groups, previously {previous['produce']}")
    return {"generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "stores": rows, "size_disagreements": size_disagreements, **qreport, "warnings": warnings, "errors": errors}


def write_report(stores, grouped, qreport, previous=None, strict=True):
    rep = build_report(stores, grouped, qreport, previous)
    _path().write_text(json.dumps(rep, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    for w in rep["warnings"]:
        print("QUALITY WARNING:", w)
    for e in rep["errors"]:
        print("QUALITY ERROR:", e)
    print(f"Quality report: {len(rep['errors'])} errors, {len(rep['warnings'])} warnings, produce groups {rep.get('produce_groups_merged')}, units inferred {rep.get('units_inferred')}")
    if strict and rep["errors"]:
        raise SystemExit("Data-quality gate failed: not publishing this refresh (see errors above)")
    return rep
