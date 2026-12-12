"""The ONE database: docs/data.json. One row per barcode (GTIN-14), never duplicated.
Row: [gtin, name, manufacturer, {store: price_agorot}, ingredients or null, {store: {n: name in that store, q: quantity (number), u: unit label, f: size family g/ml/u/m, z: size in base units, p: unit price (agorot), m: ready "per ..." label, w: weighted}}]
Normalized when written (python/normalize.py): the page only displays and compares these fields.
ingredients: {"t": text, "i": [canonical names], "l": lang, "s": source} or {"x": status, "d": date} (looked up, nothing found).
Add hand-collected ingredients:  python python/catalog.py add FILE.json"""
import datetime, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from ingredients_lib import ingredients
import normalize

PATH = pathlib.Path(__file__).resolve().parent.parent / "docs" / "data.json"


def key(g):
    return str(g).strip().lstrip("0").zfill(14)


def load(path=PATH):
    d = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return d.get("stores", []), {key(r[0]): r for r in d.get("items", [])}


def normalized(row):
    """Every write goes through here: manufacturer cleaned, ingredient names canonical (see normalize.py)."""
    r = list(row)
    r[2] = normalize.clean_mfg(r[2])
    if len(r) > 4 and isinstance(r[4], dict) and r[4].get("i"):
        r[4] = {**r[4], "i": normalize.canon_list(r[4]["i"])}
    return r


def save(stores, rows, path=PATH):
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = ",\n".join(dump(normalized(r)) for r in sorted(rows.values(), key=lambda r: (r[1], r[0])))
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
    """Merges an uploaded ingredients file, either data.json-shaped {"items": rows} or
    {"products": [{barcode, name, manufacturer, ingredients_text, source}]}. Prices are ignored.
    Unknown barcodes are added without prices (shown in the ingredients tab only)."""
    data = json.loads(pathlib.Path(file).read_text(encoding="utf-8-sig"))
    if "products" in data:
        entries = []
        for p in data["products"]:
            rec = text_record((p.get("ingredients_text") or "").strip(), "he", p.get("source") or "manual")
            entries.append((p["barcode"], p.get("name"), p.get("manufacturer"), rec))
    else:
        entries = [(r[0], r[1], r[2], r[4] if len(r) > 4 else None) for r in data["items"]]
    stores, rows = load()
    added = updated = 0
    for gtin, name, mfg, rec in entries:
        if not (str(gtin).isdigit() and rec and rec.get("t")):
            continue
        k = key(gtin)
        if k in rows:
            set_ing(rows, k, rows[k][1], rec); updated += 1
        else:
            rows[k] = [k, name or k, mfg or "", {}, rec]; added += 1
    save(stores, rows)
    print("updated", updated, "| added", added, "| of", len(entries))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "add": add(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "merge": merge(sys.argv[2])
    else: print(__doc__)
