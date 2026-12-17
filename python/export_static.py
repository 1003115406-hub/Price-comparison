import datetime
import json
import os
import pathlib
import re
import sqlite3
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_db
import catalog
import normalize
import categories
import matching
import quality

# display names of the chains in the branch picker (the chain/store_id values come from data/sources.json only)
CHAIN_LABELS = {"carrefour": "קרפור", "shufersal": "שופרסל", "rami-levy": "רמי לוי", "freshmarket": "פרש מרקט", "mahsanei-hashuk": "מחסני השוק", "netiv-hachesed": "נתיב החסד", "osher-ad": "אושר עד"}


def main() -> None:
    db_path = "data/prices.db"
    os.makedirs("docs", exist_ok=True)
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row

    stores = [
        dict(r)
        for r in con.execute(
            """
            SELECT s.id, s.chain, s.store_id,
                   COALESCE(NULLIF(s.name, ''), s.chain) AS label,
                   COALESCE(s.city, '') AS city, COALESCE(s.address, '') AS address,
                   COUNT(pr.gtin) AS item_count,
                   MAX(pr.fetched_at) AS fetched_at
            FROM stores s
            LEFT JOIN prices pr ON pr.store_pk = s.id AND pr.price_agorot > 0
            GROUP BY s.id
            ORDER BY s.id
            """
        )
    ]

    # date of the price file each store was built from (taken from its file name)
    sources = json.loads((build_db.ROOT / "data" / "sources.json").read_text(encoding="utf-8"))
    for s in stores:
        for src in sources:
            if (src["chain"], src["store_id"]) == (s["chain"], s["store_id"]):
                m = re.search(r"-(\d{4})(\d\d)(\d\d)", pathlib.Path(build_db.latest(src)).name)
                if m:
                    s["file_date"] = f"{m[3]}.{m[2]}.{m[1]}"

    # kind: online branches have no physical address and are not "near" anyone.
    # lat/lng come from data/store_geo.json (a one-time geocoding cache, keyed "<chain>-<store_id>"); stores without an entry simply have no coordinates.
    geo_path = build_db.ROOT / "data" / "store_geo.json"
    geo = json.loads(geo_path.read_text(encoding="utf-8")) if geo_path.exists() else {}
    for s in stores:
        s["kind"] = "online" if s.get("city") == "אינטרנט" else "physical"
        g = geo.get(f"{s['chain']}-{s['store_id']}")
        if s["kind"] == "physical" and g and isinstance(g.get("lat"), (int, float)) and isinstance(g.get("lng"), (int, float)):
            s["lat"], s["lng"], s["geo_quality"] = g["lat"], g["lng"], g.get("quality", "street")

    grouped: dict[str, list] = {}
    for r in con.execute(
        """
        SELECT p.gtin, p.name, COALESCE(p.manufacturer, '') AS mfg,
               pr.store_pk, pr.price_agorot,
               pr.name AS sname, pr.qty, pr.unit, pr.unit_price_agorot, pr.uom, pr.weighted
        FROM products p
        JOIN prices pr ON pr.gtin = p.gtin
        ORDER BY p.name
        """
    ):
        if (r["price_agorot"] or 0) <= 0:   # a zero/negative price is a placeholder row, never a real shelf price
            continue
        gtin = r["gtin"]
        entry = grouped.get(gtin)
        cname = normalize.fix_name(r["name"] or "")
        if entry is None:
            entry = [gtin, cname, r["mfg"], {}, {}, []]
            grouped[gtin] = entry
        if r["mfg"]:
            entry[5].append(r["mfg"])
        entry[3][str(r["store_pk"])] = int(r["price_agorot"])
        sname_raw = re.sub(r"^[\\/]+", "", (r["sname"] or "").strip())
        if re.match(r"^~\d+$", entry[1]) and sname_raw and not re.match(r"^~\d+$", sname_raw):
            entry[1] = sname_raw
        sname_clean = " ".join(sname_raw.split())
        canon_clean = " ".join((entry[1] or "").split())
        is_prefix = bool(sname_clean and canon_clean.startswith(sname_clean))
        info = {"n": "" if is_prefix else sname_raw, "q": r["qty"], "u": r["unit"],
                "p": r["unit_price_agorot"], "m": r["uom"], "w": r["weighted"]}
        info = {k: v for k, v in info.items() if v not in (None, "", 0, "0", "0.00", "לא ידוע")}
        info = normalize.norm_info(info)
        if info:
            entry[4].setdefault(str(r["store_pk"]), {}).update(info)

    # cross-store fixes that must run on every refresh (see python/matching.py)
    previous = quality.load_previous()
    qreport = {}
    matching.infer_missing_units(grouped, qreport)
    matching.merge_weighted_produce(grouped, qreport)
    reconcile_units(grouped)
    reconcile_packs_and_units(grouped)
    write_split(stores, grouped)
    quality.write_report(stores, grouped, qreport, previous)
    n, q = catalog.publish(catalog.load())
    print(f"Ingredients published: {n} with text, {q} looked up")
    cres = categories.build(write=True)
    print(f"Categories published: {cres['classified']}/{cres['total']} items")


def reconcile_units(grouped):
    """Unify g vs ml mismatches across branches for the same GTIN when base quantities match (e.g. 250g vs 250ml)."""
    for e in grouped.values():
        infos = e[4]
        if len(infos) < 2:
            continue
        ml_zs = [inf["z"] for inf in infos.values() if inf.get("f") == "ml" and inf.get("z")]
        if not ml_zs:
            continue
        ref_z = ml_zs[0]
        for inf in infos.values():
            if inf.get("f") == "g" and inf.get("z") and 0.9 <= (inf["z"] / ref_z) <= 1.1:
                inf["f"] = "ml"
                if inf.get("u") == "גרם":
                    inf["u"] = 'מ"ל'
                elif inf.get("u") == 'ק"ג':
                    inf["u"] = "ליטר"

def _set_size(info, fam, z):
    if fam == "g":
        if z >= 1000 and z % 1000 == 0:
            info["q"], info["u"] = int(z // 1000), 'ק"ג'
        else:
            info["q"], info["u"] = int(z) if z == int(z) else z, "גרם"
    elif fam == "ml":
        if z >= 1000 and z % 1000 == 0:
            info["q"], info["u"] = int(z // 1000), "ליטר"
        else:
            info["q"], info["u"] = int(z) if z == int(z) else z, 'מ"ל'
    elif fam == "u":
        info["q"], info["u"] = int(z) if z == int(z) else z, "יח'"
    elif fam == "m":
        info["q"], info["u"] = int(z) if z == int(z) else z, "מטר"
    info["f"] = fam
    info["z"] = int(z) if z == int(z) else z


def reconcile_packs_and_units(grouped):
    """Smart build-time normalization for pack/unit mismatches and wrong unit prices across changing price files."""
    for e in grouped.values():
        cname, prices, infos = e[1], e[3], e[4]
        if not prices:
            continue
        p_vals = [v for v in prices.values() if v and v > 0]
        if not p_vals:
            continue
        p_ratio = max(p_vals) / min(p_vals)

        # 1. Fix u=='u' & z==1 placeholders (e.g. 12 eggs marked as q=1)
        u_others = [inf["z"] for inf in infos.values() if inf.get("f") == "u" and inf.get("z", 0) >= 2]
        for pk, inf in infos.items():
            if inf.get("f") == "u" and inf.get("z") == 1 and not inf.get("w"):
                nm_sz = normalize.size_from_name(inf.get("n") or cname)
                target_u = None
                if nm_sz and nm_sz[0] == "u" and nm_sz[1] >= 2:
                    target_u = nm_sz[1]
                elif u_others and len(set(u_others)) == 1 and p_ratio < 2.0:
                    target_u = u_others[0]
                if target_u:
                    _set_size(inf, "u", target_u)

        # 2. Multipack name (e.g. 24*156g or 330ml*24) priced as single unit
        nm_sz = normalize.size_from_name(cname)
        if nm_sz and nm_sz[0] in ("g", "ml") and nm_sz[2] >= 4:
            fam, single, pack, total = nm_sz
            has_single_branch = any(
                inf.get("f") == fam and inf.get("z") and 0.9 * single <= inf["z"] <= 1.1 * single
                for inf in infos.values()
            )
            single_priced = (min(p_vals) / pack < 150) or (has_single_branch and p_ratio < 3.0)
            if single_priced:
                for pk in prices:
                    inf = infos.setdefault(pk, {})
                    if not inf.get("f") or (inf.get("f") == fam and inf.get("z", 0) >= 0.9 * total):
                        _set_size(inf, fam, single)

        # 3. Explicit weight/volume in canonical name vs outlier branch z (e.g. 264g vs 430g)
        if nm_sz and nm_sz[0] in ("g", "ml") and nm_sz[2] == 1:
            fam, single = nm_sz[0], nm_sz[1]
            agree_other = [inf.get("z") for inf in infos.values() if inf.get("f") == fam and inf.get("z")]
            for pk, inf in infos.items():
                if inf.get("f") == fam and inf.get("z") and single > 0:
                    z = inf["z"]
                    if abs(z - single) / single > 0.15:
                        # Do not override if it is an exact multipack multiple (2x..24x) or if 2+ branches agree on z
                        is_mult = z > single and abs(z / single - round(z / single)) < 0.02 and 2 <= round(z / single) <= 24
                        peers_same = sum(1 for oz in agree_other if abs(oz - z) / z <= 0.05)
                        if not is_mult and peers_same <= 1:
                            _set_size(inf, fam, single)

        # 4. Recompute/verify unit price p & label m
        for pk, price in prices.items():
            inf = infos.get(pk)
            if not inf or inf.get("w") or not price or price <= 0:
                continue
            f, z = inf.get("f"), inf.get("z")
            if f in ("g", "ml", "u", "m") and z and z > 0:
                if f in ("g", "ml"):
                    default_m = "ל-100 גרם" if f == "g" else 'ל-100 מ"ל'
                    if inf.get("m") in ('לק"ג', "לליטר"):
                        exp_p = round(price / z * 1000)
                        m_lbl = inf["m"]
                    else:
                        exp_p = round(price / z * 100)
                        m_lbl = default_m
                elif f == "u":
                    exp_p = round(price / z)
                    m_lbl = "ליחידה"
                else:
                    exp_p = round(price / z)
                    m_lbl = "למטר"
                cur_p = inf.get("p")
                if not cur_p or cur_p <= 0 or (exp_p > 0 and abs(cur_p - exp_p) / exp_p > 0.15):
                    inf["p"] = exp_p
                    inf["m"] = m_lbl

def write_split(stores, grouped):
    """docs/data/: stores.json + prices/<chain>-<store_id>.json per branch (ingredients.json is published by catalog.publish).
    Price row: [gtin, name, manufacturer, price_agorot, {n,q,u,f,z,p,m,w}]. The name is the canonical product name
    (keep_names from sources.json is already applied in build_db, so POS abbreviations never win over other branches)."""
    out = catalog.DATA_DIR
    pdir = out / "prices"
    pdir.mkdir(parents=True, exist_ok=True)
    stage_dir = out / "prices.tmp"
    if stage_dir.exists():
        for old_f in stage_dir.glob("*"):
            old_f.unlink()
    stage_dir.mkdir(parents=True, exist_ok=True)
    written_names = set()
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = []
    for e in grouped.values():
        e[4] = normalize.fix_liters(e[4])
    canon_cache = {}
    for g, e in grouped.items():
        candidates = []
        for raw_nm in [e[1]] + [i.get("n", "") for i in e[4].values()]:
            fnm = normalize.fix_name(raw_nm)
            if not fnm or re.match(r"^~\d+$", fnm):
                continue
            words = fnm.split()
            dangling = 1 if (words and len(words[-1]) == 1 and not words[-1].isdigit()) or fnm.count("(") != fnm.count(")") else 0
            has_size = 1 if normalize.size_from_name(fnm) else 0
            candidates.append((dangling, -has_size, -len(words), -len(fnm), fnm))
        if candidates:
            candidates.sort()
            best_name = candidates[0][4]
        else:
            best_name = normalize.fix_name(e[1]) or ("מוצר " + str(g).lstrip("0"))

        mfg_pool = []
        for raw_m in ([e[2]] + (e[5] if len(e) > 5 else [])):
            cm = normalize.clean_mfg(raw_m)
            if cm:
                mfg_pool.append(cm)
        best_mfg = ""
        if mfg_pool:
            freq = {}
            for cm in mfg_pool:
                freq[cm] = freq.get(cm, 0) + 1
            best_name_low = best_name.lower()
            mfg_keys = list(freq.keys())
            best_mfg = max(
                mfg_keys,
                key=lambda cm: (
                    1 if re.search(r"(?<![א-תa-z0-9])" + re.escape(cm.lower()) + r"(?![א-תa-z0-9])", best_name_low) else 0,
                    0 if any(other != cm and other.startswith(cm) for other in mfg_keys) else 1,
                    freq[cm],
                    len(cm),
                ),
            )
        canon_cache[g] = (best_name, best_mfg)

    for s in stores:
        sid = f"{s['chain']}-{s['store_id']}"
        pk = str(s["id"])
        lst = []
        for g, e in grouped.items():
            if pk in e[3]:
                info = e[4].get(pk, {})
                if info.get("n"):
                    info = {**info, "n": normalize.fix_name(info["n"])}
                name, mfg = canon_cache[g]
                if info.get("n") and info["n"] == name:
                    info = {k: v for k, v in info.items() if k != "n"}
                lst.append([catalog.key(g), name, mfg, e[3][pk], info])
        lst.sort(key=lambda r: (r[1], r[0]))
        fn = f"{sid}.json"
        (stage_dir / fn).write_text('{"s":%s,"rows":[\n%s\n]}\n' % (dump(sid), ",\n".join(dump(r) for r in lst)), encoding="utf-8")
        written_names.add(fn)
        m = {k: v for k, v in s.items() if k != "id"}
        m["item_count"] = len(lst)
        meta.append({"id": sid, **m, "chain_label": CHAIN_LABELS.get(s["chain"], s["chain"]), "file": f"prices/{fn}"})
    for fn in written_names:
        os.replace(stage_dir / fn, pdir / fn)
    for stale in pdir.glob("*.json"):
        if stale.name not in written_names:
            stale.unlink()
    try:
        stage_dir.rmdir()
    except OSError:
        pass
    stores_tmp = out / "stores.json.tmp"
    stores_tmp.write_text(dump({"generated_at": now, "stores": meta}) + "\n", encoding="utf-8")
    os.replace(stores_tmp, out / "stores.json")
    print(f"Split export: {len(meta)} stores")


if __name__ == "__main__":
    main()
