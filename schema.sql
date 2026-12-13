-- SQLite. מחירים נשמרים באגורות (מספר שלם) כדי להימנע משגיאות עיגול.
CREATE TABLE IF NOT EXISTS stores (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  chain TEXT NOT NULL,
  store_id TEXT NOT NULL,
  name TEXT, address TEXT, city TEXT,
  UNIQUE (chain, store_id)
);
CREATE TABLE IF NOT EXISTS products (
  gtin TEXT PRIMARY KEY,          -- GTIN-14 קנוני או LOCAL:<chain>:<store>:<internal-code> למוצר ללא ברקוד
  name TEXT NOT NULL,
  manufacturer TEXT
);
CREATE TABLE IF NOT EXISTS prices (
  store_pk INTEGER NOT NULL REFERENCES stores(id),
  gtin TEXT NOT NULL REFERENCES products(gtin),
  price_agorot INTEGER NOT NULL,
  price_updated TEXT,             -- זמן עדכון מהקובץ של הרשת
  fetched_at TEXT NOT NULL,       -- מתי אנחנו הורדנו
  name TEXT, qty TEXT, unit TEXT, unit_price_agorot INTEGER, uom TEXT, weighted INTEGER,  -- כפי שמופיע בקובץ של הסניף
  PRIMARY KEY (store_pk, gtin)
);
CREATE INDEX IF NOT EXISTS idx_prices_gtin ON prices(gtin);
