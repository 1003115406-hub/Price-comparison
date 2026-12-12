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


if __name__ == "__main__":
    main()
