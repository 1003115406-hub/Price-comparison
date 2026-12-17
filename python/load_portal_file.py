"""Loads one PriceFull file (.gz/.xml, Israeli price-transparency format) into data/prices.db.
Works offline on a file you downloaded yourself; no network and no extra packages.

Usage:
  python load_portal_file.py FILE --chain carrefour --store-id 407 \
      --name "בעיר חפץ חיים (1171)" --address "הרצל 28" --city "פתח תקווה"

--store-id is what YOU assign to the branch (it need not equal <StoreID> inside the file;
a mismatch is printed as a warning). Prices are stored in agorot (integers).
Only items with a real barcode (8-14 digits) are loaded; internal short codes are skipped.
"""
import argparse, datetime, gzip, pathlib, re, sqlite3
import xml.etree.ElementTree as ET
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "prices.db"
SCHEMA = ROOT / "schema.sql"

MAX_UNCOMPRESSED_BYTES = 150 * 1024 * 1024  # 150 MB cap against decompression bombs


def _read_bounded(stream, limit=None, label="stream"):
    if limit is None:
        limit = MAX_UNCOMPRESSED_BYTES
    chunks, total = [], 0
    while True:
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise ValueError(f"{label} exceeded {limit} bytes uncompressed limit")
        chunks.append(chunk)
    return b"".join(chunks)


def read_xml(path):
    import io
    raw = pathlib.Path(path).read_bytes()
    if raw[:4] == b"PK\x03\x04":  # some portal downloads are ZIP archives even when named .gz
        import zipfile
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            assert len(names) == 1, f"expected one file in zip, found {names}"
            info = z.getinfo(names[0])
            if info.file_size > MAX_UNCOMPRESSED_BYTES:
                raise ValueError(f"zip member exceeded {MAX_UNCOMPRESSED_BYTES} bytes uncompressed limit")
            with z.open(info) as zf:
                raw = _read_bounded(zf, label=f"zip:{names[0]}")
    if raw[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gf:
            raw = _read_bounded(gf, label="gzip")
    return ET.fromstring(raw.decode("utf-8-sig"))

def product_key(code, name, chain, store_id):
    """Return a canonical GTIN-14 or a stable ID scoped to one branch.

    Some portals use short internal ItemCode values for weighed, bakery and
    in-store products. A leading ~EAN in ItemName is a recoverable barcode;
    otherwise keep the item searchable but never pretend its SKU is a GTIN.
    """
    code = str(code or "").strip()
    name = str(name or "").strip()
    if code.isdigit() and 8 <= len(code) <= 14:
        return code.zfill(14)
    embedded = re.fullmatch(r"~\s*(\d{8,14})", name)
    if embedded:
        return embedded.group(1).zfill(14)
    if code and len(code) <= 64 and name and not re.fullmatch(r"~\s*\d{8,14}", name):
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", code)
        return f"LOCAL:{chain}:{store_id}:{safe}"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--chain", required=True)
    ap.add_argument("--store-id", required=True)
    ap.add_argument("--name"); ap.add_argument("--address"); ap.add_argument("--city")
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--keep-names", action="store_true",
                    help="do not overwrite the name of a product another store already loaded (for POS-style abbreviated names)")
    ap.add_argument("--allow-store-mismatch", action="store_true",
                    help="proceed even if <StoreID> inside the XML differs from --store-id")
    a = ap.parse_args()

    root = read_xml(a.file)
    inner = (root.findtext("StoreID") or root.findtext("StoreId") or "").strip()
    if inner and inner.lstrip("0") != a.store_id.lstrip("0"):
        msg = f"<StoreID> inside file is {inner}, expected {a.store_id}"
        if not a.allow_store_mismatch:
            raise SystemExit(f"ERROR: {msg} (pass --allow-store-mismatch to override)")
        print(f"WARNING: {msg}")

    prods, prices, skipped = {}, [], 0
    now = datetime.datetime.now().isoformat(timespec="seconds")
    for it in root.find("Items"):
        g = lambda k: (it.findtext(k) or "").strip()
        code, price = g("ItemCode"), g("ItemPrice")
        name = g("ItemName") or g("ItemNm")
        if not price:
            skipped += 1; continue
        try:
            price_value = Decimal(price)
        except Exception:
            skipped += 1; continue
        gtin = product_key(code, name, a.chain, a.store_id)
        if not gtin or (gtin.startswith("LOCAL:") and price_value <= 0):
            skipped += 1; continue
        if price_value <= Decimal("0.05") and re.search(r"(?:קופון|הנחת קופון|שובר|מתנה)", name):
            skipped += 1; continue
        if gtin in prods:
            skipped += 1; continue
        # A name consisting only of ~EAN is a barcode placeholder, not a product name.
        if re.fullmatch(r"~\s*\d{8,14}", name):
            name = ""
        prods[gtin] = (gtin, name[:255], (g("ManufactureName") or g("ManufacturerName"))[:255])
        agorot = int((price_value * 100).to_integral_value())
        up = g("UnitOfMeasurePrice").replace(",", ".")
        up_agorot = None
        if up:
            try:
                up_val = Decimal(up)
                if up_val > 0:
                    up_agorot = int((up_val * 100).to_integral_value())
            except Exception:
                up_agorot = None
        qty_raw = g("Quantity").replace(",", ".")
        prices.append((gtin, agorot, g("PriceUpdateTime") or g("PriceUpdateDate") or None,
                       (g("ItemName") or g("ItemNm"))[:255], qty_raw, g("UnitQty"),
                       up_agorot,
                       g("UnitOfMeasure"), int((g("bIsWeighted") or g("BisWeighted")) == "1")))

    pathlib.Path(a.db).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(a.db)
    db.executescript(SCHEMA.read_text(encoding="utf-8"))
    with db:
        db.execute("""INSERT INTO stores (chain, store_id, name, address, city) VALUES (?,?,?,?,?)
                      ON CONFLICT(chain, store_id) DO UPDATE SET name=excluded.name,
                      address=excluded.address, city=excluded.city""",
                   (a.chain, a.store_id, a.name, a.address, a.city))
        pk = db.execute("SELECT id FROM stores WHERE chain=? AND store_id=?", (a.chain, a.store_id)).fetchone()[0]
        on_conflict = (
            "DO UPDATE SET manufacturer=CASE WHEN length(trim(COALESCE(products.manufacturer,''))) < 2 "
            "THEN excluded.manufacturer ELSE products.manufacturer END"
            if a.keep_names else
            "DO UPDATE SET name=COALESCE(NULLIF(excluded.name,''), products.name), manufacturer=CASE "
            "WHEN length(trim(excluded.manufacturer)) > length(trim(COALESCE(products.manufacturer,''))) "
            "THEN excluded.manufacturer ELSE products.manufacturer END"
        )
        db.executemany("INSERT INTO products (gtin,name,manufacturer) VALUES (?,?,?) ON CONFLICT(gtin) " + on_conflict, list(prods.values()))
        db.execute("DELETE FROM prices WHERE store_pk=?", (pk,))
        db.executemany("INSERT INTO prices VALUES (?,?,?,?,?,?,?,?,?,?,?)", [(pk, g, p, t, now, *x) for g, p, t, *x in prices])
    print(f"{a.chain}/{a.store_id}: loaded {len(prices)} prices, skipped {skipped}")
    db.close()

if __name__ == "__main__":
    main()
