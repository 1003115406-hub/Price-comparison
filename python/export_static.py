import os
import pathlib
import sqlite3
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import catalog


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

    grouped: dict[str, list] = {}
    for r in con.execute(
        """
        SELECT p.gtin, p.name, COALESCE(p.manufacturer, '') AS mfg,
               pr.store_pk, pr.price_agorot
        FROM products p
        JOIN prices pr ON pr.gtin = p.gtin
        ORDER BY p.name
        """
    ):
        gtin = r["gtin"]
        entry = grouped.get(gtin)
        if entry is None:
            entry = [gtin, r["name"], r["mfg"], {}]
            grouped[gtin] = entry
        entry[3][str(r["store_pk"])] = int(r["price_agorot"])

    # keep the ingredients already in the single database; prices are replaced
    _, old = catalog.load()
    rows = {catalog.key(g): e for g, e in grouped.items()}
    for k, o in old.items():
        if len(o) < 5:
            continue
        if k in rows:
            rows[k].append(o[4])
        elif "t" in o[4]:
            rows[k] = [o[0], o[1], o[2], {}, o[4]]
    catalog.save(stores, rows)
    print(f"Exported {len(rows)} products to {catalog.PATH}")


if __name__ == "__main__":
    main()
