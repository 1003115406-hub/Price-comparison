"""טוען מחירים מסניפים ב-STORES ושומר ב-SQLite (data/prices.db).
הרצה:  python fetch_prices.py        (נדרש/מועיל מ-IP ישראלי)
ללא תלות חיצונית מלבד israeli-prices (sqlite3 מובנה בפייתון)."""
import sqlite3, datetime, pathlib
import israeli_prices as ilp

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "prices.db"
SCHEMA = ROOT / "schema.sql"

STORES = [
    ("city-market", "019"),  # סיטי מרקט פינסקר 21, פתח תקווה (Bina)
]

def to_agorot(d):
    return int((d * 100).to_integral_value())

def main():
    DB_PATH.parent.mkdir(exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.executescript(SCHEMA.read_text(encoding="utf-8"))
    now = datetime.datetime.now().isoformat(timespec="seconds")

    for chain, store_id in STORES:
        try:
            sf = ilp.get_stores(chain)
            st = next((s for s in sf.stores if s.store_id.lstrip("0") == store_id.lstrip("0")), None)
            pf = ilp.get_prices(chain, store_id=store_id)
        except Exception as e:
            print(f"[{chain}/{store_id}] נכשל: {e}"); continue

        db.execute("""INSERT INTO stores (chain, store_id, name, address, city) VALUES (?,?,?,?,?)
                      ON CONFLICT(chain, store_id) DO UPDATE SET name=excluded.name,
                      address=excluded.address, city=excluded.city""",
                   (chain, store_id, getattr(st, "name", None), getattr(st, "address", None), getattr(st, "city", None)))
        store_pk = db.execute("SELECT id FROM stores WHERE chain=? AND store_id=?", (chain, store_id)).fetchone()[0]

        prods, prices = [], []
        for it in pf.items:
            if not it.gtin or it.price is None:
                continue
            prods.append((it.gtin, (it.name or "")[:255], (it.manufacturer or "")[:255]))
            prices.append((store_pk, it.gtin, to_agorot(it.price),
                           it.price_update_time.isoformat() if it.price_update_time else None, now))
        with db:
            db.executemany("""INSERT INTO products (gtin,name,manufacturer) VALUES (?,?,?)
                              ON CONFLICT(gtin) DO UPDATE SET name=excluded.name""", prods)
            db.execute("DELETE FROM prices WHERE store_pk=?", (store_pk,))
            db.executemany("INSERT INTO prices (store_pk,gtin,price_agorot,price_updated,fetched_at) VALUES (?,?,?,?,?)", prices)
        print(f"{chain}/{store_id}: {len(prices)} מוצרים עלו ל-DB")
    db.close()

if __name__ == "__main__":
    main()
