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
        if entry is None:
            entry = [gtin, r["name"], r["mfg"], {}, {}]
            grouped[gtin] = entry
        entry[3][str(r["store_pk"])] = int(r["price_agorot"])
        info = {"n": r["sname"] if r["sname"] != entry[1] else "", "q": r["qty"], "u": r["unit"],
                "p": r["unit_price_agorot"], "m": r["uom"], "w": r["weighted"]}
        info = {k: v for k, v in info.items() if v not in (None, "", 0, "0", "0.00", "לא ידוע")}
        info = normalize.norm_info(info)
        if info:
            entry[4].setdefault(str(r["store_pk"]), {}).update(info)

    # keep the ingredients already in the single database; prices are replaced
    _, old = catalog.load()
    rows = {catalog.key(g): e[:4] + [None, e[4]] for g, e in grouped.items()}
    for k, o in old.items():
        if len(o) < 5 or not o[4]:
            continue
        if k in rows:
            rows[k][4] = o[4]
        elif "t" in o[4] and k.isdigit():
            rows[k] = [o[0], o[1], o[2], {}, o[4]]
    catalog.save(stores, rows)
    print(f"Exported {len(rows)} products to {catalog.PATH}")
    write_split(stores, grouped, rows)


def write_split(stores, grouped, rows):
    """docs/data/: stores.json + prices/<chain>-<store_id>.json per branch + ingredients.json (loaded lazily by the page).
    Price row: [gtin, name, manufacturer, price_agorot, {n,q,u,f,z,p,m,w}]. The name is the canonical product name
    (keep_names from sources.json is already applied in build_db, so POS abbreviations never win over other branches)."""
    out = pathlib.Path(catalog.PATH).parent / "data"
    pdir = out / "prices"
    pdir.mkdir(parents=True, exist_ok=True)
    for f in pdir.glob("*.json"):
        f.unlink()
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = []
    for s in stores:
        sid = f"{s['chain']}-{s['store_id']}"
        pk = str(s["id"])
        lst = []
        for g, e in grouped.items():
            if pk in e[3]:
                lst.append([catalog.key(g), e[1], normalize.clean_mfg(e[2]), e[3][pk], e[4].get(pk, {})])
        lst.sort(key=lambda r: (r[1], r[0]))
        fn = f"{sid}.json"
        (pdir / fn).write_text('{"s":%s,"rows":[\n%s\n]}\n' % (dump(sid), ",\n".join(dump(r) for r in lst)), encoding="utf-8")
        m = {k: v for k, v in s.items() if k != "id"}
        meta.append({"id": sid, **m, "file": f"prices/{fn}"})
    (out / "stores.json").write_text(dump({"generated_at": now, "stores": meta}) + "\n", encoding="utf-8")
    # ingredients: only records with text; "queried" = how many products were looked up at all
    ing = [[r[0], r[1], r[2], r[4]] for r in sorted(rows.values(), key=lambda r: (r[1], r[0]))
           if len(r) > 4 and r[4] and r[4].get("t")]
    queried = sum(1 for r in rows.values() if len(r) > 4 and r[4])
    (out / "ingredients.json").write_text(
        '{"generated_at":%s,"queried":%d,"items":[\n%s\n]}\n' % (dump(now), queried, ",\n".join(dump(r) for r in ing)), encoding="utf-8")
    print(f"Split export: {len(meta)} stores, {len(ing)} ingredient records")


if __name__ == "__main__":
    main()
