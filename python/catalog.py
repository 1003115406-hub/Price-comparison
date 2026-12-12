"""The ONE database: docs/data.json. One row per barcode (GTIN-14), never duplicated.
Row: [gtin, name, manufacturer, {store: price_agorot}, ingredients or null, {store: {n: name in that store, q: quantity, u: unit, p: unit price (agorot), m: per, w: weighted}}]
ingredients: {"t": text, "i": [list], "l": lang, "s": source} or {"x": status, "d": date} (looked up, nothing found).
Add hand-collected ingredients:  python python/catalog.py add FILE.json"""
import datetime, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from ingredients_lib import ingredients

PATH = pathlib.Path(__file__).resolve().parent.parent / "docs" / "data.json"


def key(g):
    return str(g).strip().lstrip("0").zfill(14)


def load(path=PATH):
    d = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return d.get("stores", []), {key(r[0]): r for r in d.get("items", [])}


def save(stores, rows, path=PATH):
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = ",\n".join(dump(r) for r in sorted(rows.values(), key=lambda r: (r[1], r[0])))
    path.write_text('{"generated_at":%s,"stores":%s,"items":[\n%s\n]}\n' % (dump(now), dump(stores), body), encoding="utf-8")


def set_ing(rows, gtin, name, rec):
    """Puts an ingredient record on the row of this barcode. Manual text is never overwritten."""
    k = key(gtin)
    row = rows.setdefault(k, [k, name or k, "", {}])
    old = (row[4] if len(row) > 4 else None) or {}
    if old.get("s") == "manual" and rec.get("s") != "manual": return
    row[4:5] = [rec]


def text_record(text, lang, source):
    parts = ingredients(text)
    return {"t": text, "i": parts, "l": lang, "s": source} if parts else None


def add(file):
    raw = pathlib.Path(file).read_text(encoding="utf-8-sig")
    entries = json.loads(raw)
    stores, rows = load()
    n = 0
    for e in entries:
        text = e.get("text") or ", ".join(e.get("רכיבים") or [])
        rec = text_record(text, e.get("lang", "he"), "manual")
        if rec:
            set_ing(rows, e.get("gtin") or e["ברקוד"], e.get("name") or e.get("שם_מוצר"), rec); n += 1
    save(stores, rows)
    print("added/updated", n, "| rows:", len(rows))


def merge(file):
    """Adds the ingredients from a data.json-shaped file. Prices in it are ignored; unknown barcodes are skipped."""
    other = json.loads(pathlib.Path(file).read_text(encoding="utf-8-sig"))["items"]
    stores, rows = load()
    n = 0
    for r in other:
        k = key(r[0])
        if k in rows and len(r) > 4 and r[4] and r[4].get("t"):
            set_ing(rows, k, rows[k][1], r[4]); n += 1
    save(stores, rows)
    print("merged", n, "of", len(other))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "add": add(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "merge": merge(sys.argv[2])
    else: print(__doc__)
