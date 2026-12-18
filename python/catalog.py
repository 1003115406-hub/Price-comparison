"""Ingredients database. Source of truth: data/ingredients.src.json (committed in the repo; changed only by
fetch_ingredients.py, `merge`, `add`). It is published to docs/data/ingredients.json, which the page loads lazily.
Row: [gtin (14 digits), name, manufacturer, record]
record: {"t": text, "i": [canonical names], "l": lang, "s": source}  or  {"x": status, "d": date} (looked up, nothing found).
Records with s="manual" are never overwritten by other sources. Products with ingredients but no price are kept.
Prices are not stored here: they live in docs/data/prices/*.json (written by export_static.py).
Add hand-collected ingredients:  python python/catalog.py add FILE.json"""
import datetime, hashlib, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from ingredients_lib import ingredients
import normalize

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "ingredients.src.json"
DATA_DIR = ROOT / "docs" / "data"
OUT = DATA_DIR / "ingredients.json"
PRICES = DATA_DIR / "prices"

_dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def key(g):
    return str(g).strip().lstrip("0").zfill(14)


def load(path=SRC):
    d = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {key(r[0]): list(r) for r in d.get("items", [])}


def universe():
    """Priced products from the branch files: {gtin: [name, manufacturer, number of branches]}, ordered by (name, gtin)."""
    uni = {}
    for f in sorted(PRICES.glob("*.json")) if PRICES.exists() else []:
        for r in json.loads(f.read_text(encoding="utf-8"))["rows"]:
            e = uni.setdefault(r[0], [r[1], r[2], 0])
            e[2] += 1
    return dict(sorted(uni.items(), key=lambda kv: (kv[1][0], kv[0])))


def normalized(row):
    """Every write goes through here: manufacturer cleaned, ingredient names canonical (see normalize.py)."""
    r = list(row)
    r[2] = normalize.clean_mfg(r[2])
    if isinstance(r[3], dict) and r[3].get("i"):
        r[3] = {**r[3], "i": normalize.canon_list(r[3]["i"])}
    return r


def save(rows, uni=None, path=SRC):
    """Writes the source file, then publishes docs/data/ingredients.json."""
    body = ",\n".join(_dump(normalized(r)) for r in sorted(rows.values(), key=lambda r: (r[1], r[0])) if r[3])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"items":[\n%s\n]}\n' % body, encoding="utf-8")
    publish(rows, uni)


def publish(rows, uni=None, out=OUT):
    """Page file: only records with text, with the current product name/manufacturer when the product has a price.
    `queried` = products looked up (priced, or with text)."""
    uni = universe() if uni is None else uni
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    items, queried = [], 0
    for k, r in rows.items():
        rec = r[3]
        if not rec or not (k in uni or rec.get("t")):
            continue
        queried += 1
        if rec.get("t"):
            name, mfg = (uni[k][0], uni[k][1]) if k in uni else (r[1], r[2])
            items.append(normalized([k, name, mfg, rec]))
    items.sort(key=lambda r: (r[1], r[0]))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text('{"generated_at":%s,"queried":%d,"items":[\n%s\n]}\n' % (_dump(now), queried, ",\n".join(_dump(r) for r in items)), encoding="utf-8")
    return len(items), queried


def ingredients_hash(rec):
    """Stable SHA-1 prefix of a record's canonical ingredient list (or raw text)."""
    if not isinstance(rec, dict):
        return ""
    items = rec.get("i")
    if isinstance(items, list) and items:
        basis = "|".join(str(x).strip().lower() for x in items if str(x).strip())
    else:
        basis = " ".join(str(rec.get("t") or "").strip().lower().split())
    if not basis:
        return ""
    return hashlib.sha1(basis.encode("utf-8")).hexdigest()[:12]


def set_ing(rows, gtin, name, rec, mfg=""):
    """Puts an ingredient record on the row of this barcode. Manual text is never overwritten.

    Health ratings (h, hr, hf) are kept ONLY when the ingredients hash matches (h_src),
    preventing stale explanations from sticking to updated ingredient text.
    """
    k = key(gtin)
    row = rows.setdefault(k, [k, name or k, mfg or "", None])
    old = row[3] or {}
    if old.get("s") == "manual" and rec.get("s") != "manual":
        return
    merged = dict(rec)
    old_hash = ingredients_hash(old)
    new_hash = ingredients_hash(merged)
    same_ingredients = bool(new_hash and old_hash == new_hash)
    if same_ingredients:
        for hf_key in ("h", "hr", "hf", "h_src"):
            if hf_key not in merged and hf_key in old:
                merged[hf_key] = old[hf_key]
    # Product image is tied to the barcode identity, not the ingredient text:
    # never drop a known image when a later merge/fetch record has none.
    for img_key in ("img", "img_src"):
        if img_key not in merged and old.get(img_key):
            merged[img_key] = old[img_key]
    row[3] = merged


def text_record(text, lang, source):
    parts = ingredients(text)
    return {"t": text, "i": parts, "l": lang, "s": source} if parts else None


def add(file):
    raw = pathlib.Path(file).read_text(encoding="utf-8-sig")
    entries = json.loads(raw)
    rows = load()
    n = 0
    for e in entries:
        text = e.get("text") or ", ".join(e.get("רכיבים") or [])
        rec = text_record(text, e.get("lang", "he"), "manual")
        if rec:
            set_ing(rows, e.get("gtin") or e["ברקוד"], e.get("name") or e.get("שם_מוצר"), rec); n += 1
    save(rows)
    print("added/updated", n, "| rows:", len(rows))


def merge(file):
    """Merges an uploaded ingredients file: the repo format {"items": [[gtin,name,mfg,record]]}, the old
    data.json format {"items": [[gtin,name,mfg,prices,record,...]]}, or {"products":[{barcode,name,manufacturer,
    ingredients_text,source}]}. Prices are ignored. Unknown barcodes are added without prices."""
    data = json.loads(pathlib.Path(file).read_text(encoding="utf-8-sig"))
    if "products" in data:
        entries = []
        for p in data["products"]:
            rec = text_record((p.get("ingredients_text") or "").strip(), "he", p.get("source") or "manual")
            entries.append((p["barcode"], p.get("name"), p.get("manufacturer"), rec))
    else:
        entries = []
        for r in data["items"]:
            rec = r[4] if len(r) > 4 else (r[3] if len(r) == 4 and isinstance(r[3], dict) and ("t" in r[3] or "x" in r[3]) else None)
            entries.append((r[0], r[1], r[2], rec))
    rows = load()
    added = updated = 0
    for gtin, name, mfg, rec in entries:
        if not (str(gtin).isdigit() and rec and rec.get("t")):
            continue
        k = key(gtin)
        if k in rows:
            set_ing(rows, k, rows[k][1], rec); updated += 1
        else:
            set_ing(rows, k, name, rec, mfg); added += 1
    save(rows)
    print("updated", updated, "| added", added, "| of", len(entries))


def merge_health(file):
    """Merges pre-computed Almog Health Index ratings (h, hr, hf) from any AI-generated JSON file
    into existing ingredient records and publishes docs/data/ingredients.json.
    Accepts a JSON array or {"items": [...]} / {"products": [...]} with keys:
      gtin/barcode, h/score (1-10), hr/reason (Hebrew explanation), optional hf/flags (list).
    """
    data = json.loads(pathlib.Path(file).read_text(encoding="utf-8-sig"))
    entries = data if isinstance(data, list) else (data.get("products") or data.get("items") or [])
    rows = load()
    updated = 0
    for e in entries:
        if not isinstance(e, dict):
            continue
        g = e.get("gtin") or e.get("barcode") or ""
        if not str(g).strip().isdigit():
            continue
        k = key(g)
        if k not in rows or not isinstance(rows[k][3], dict) or not rows[k][3].get("t"):
            continue
        try:
            sc = int(round(float(e.get("h") if e.get("h") is not None else e.get("score"))))
        except (TypeError, ValueError):
            continue
        if not (1 <= sc <= 10):
            continue
        reason = str(e.get("hr") or e.get("reason") or "").strip()
        if not reason:
            continue
        flags = [str(f).strip() for f in (e.get("hf") or e.get("flags") or []) if str(f).strip()][:4]
        rec = dict(rows[k][3])
        rec["h"] = sc
        rec["hr"] = reason
        rec["h_src"] = ingredients_hash(rec)
        if flags:
            rec["hf"] = flags
        else:
            rec.pop("hf", None)
        rows[k][3] = rec
        updated += 1
    save(rows)
    print("health updated", updated, "| of", len(entries))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "add": add(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "merge": merge(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "health": merge_health(sys.argv[2])
    else: print(__doc__)
