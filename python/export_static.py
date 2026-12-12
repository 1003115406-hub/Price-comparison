import datetime
import json
import os
import sqlite3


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

    payload = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "stores": stores,
        "items": list(grouped.values()),
    }
    out_path = "docs/data.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    print(f"Exported {len(payload['items'])} items to {out_path} ({os.path.getsize(out_path)} bytes)")


if __name__ == "__main__":
    main()
