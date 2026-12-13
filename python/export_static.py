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

# display names of the chains in the branch picker (the chain/store_id values come from data/sources.json only)
CHAIN_LABELS = {"carrefour": "קרפור", "city-market": "סיטי מרקט", "shufersal": "שופרסל", "rami-levy": "רמי לוי"}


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
                   COUNT(pr.gtin) AS item_count
            FROM stores s
            LEFT JOIN prices pr ON pr.store_pk = s.id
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
        gtin = r["gtin"]
        entry = grouped.get(gtin)
        cname = re.sub(r"^[\\/]+", "", (r["name"] or "").strip()).replace("מבשרת שיניים", "מברשת שיניים")
        if entry is None:
            entry = [gtin, cname, r["mfg"], {}, {}]
            grouped[gtin] = entry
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

    reconcile_units(grouped)
    write_split(stores, grouped)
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

def write_split(stores, grouped):
    """docs/data/: stores.json + prices/<chain>-<store_id>.json per branch (ingredients.json is published by catalog.publish).
    Price row: [gtin, name, manufacturer, price_agorot, {n,q,u,f,z,p,m,w}]. The name is the canonical product name
    (keep_names from sources.json is already applied in build_db, so POS abbreviations never win over other branches)."""
    out = catalog.DATA_DIR
    pdir = out / "prices"
    pdir.mkdir(parents=True, exist_ok=True)
    for f in pdir.glob("*.json"):
        f.unlink()
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = []
    for e in grouped.values():
        e[4] = normalize.fix_liters(e[4])
    for s in stores:
        sid = f"{s['chain']}-{s['store_id']}"
        pk = str(s["id"])
        lst = []
        for g, e in grouped.items():
            if pk in e[3]:
                info = e[4].get(pk, {})
                if info.get("n"):
                    info = {**info, "n": normalize.fix_name(info["n"])}
                longer = [i.get("n", "") for i in e[4].values() if e[1] and i.get("n", "").startswith(e[1])]
                name = normalize.fix_name(max(longer + [e[1]], key=len))
                lst.append([catalog.key(g), name, normalize.clean_mfg(e[2]), e[3][pk], info])
        lst.sort(key=lambda r: (r[1], r[0]))
        fn = f"{sid}.json"
        (pdir / fn).write_text('{"s":%s,"rows":[\n%s\n]}\n' % (dump(sid), ",\n".join(dump(r) for r in lst)), encoding="utf-8")
        m = {k: v for k, v in s.items() if k != "id"}
        meta.append({"id": sid, **m, "chain_label": CHAIN_LABELS.get(s["chain"], s["chain"]), "file": f"prices/{fn}"})
    (out / "stores.json").write_text(dump({"generated_at": now, "stores": meta}) + "\n", encoding="utf-8")
    print(f"Split export: {len(meta)} stores")


if __name__ == "__main__":
    main()
