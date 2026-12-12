"""The ingredients database: docs/data/ingredients.json (the only data file that is kept in git).
Prices are NOT stored here: they are rebuilt on every run and published per store (see export_static.py).

File: {"generated_at": ..., "items": [[gtin, name, manufacturer, record], ...]}   one row per barcode (GTIN-14)
record: {"t": text, "i": [list], "l": lang, "s": source}  or  {"x": status, "d": date}  (looked up, nothing found)
Add hand-collected ingredients:  python python/catalog.py add FILE.json
Merge an uploaded file:          python python/catalog.py merge FILE.json"""
import datetime, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from ingredients_lib import ingredients

PATH = pathlib.Path(__file__).resolve().parent.parent / "docs" / "data" / "ingredients.json"


def key(g):
    return str(g).strip().lstrip("0").zfill(14)


def load(path=PATH):
    d = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {key(r[0]): r for r in d.get("items", [])}


def save(rows, path=PATH):
    dump = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = ",\n".join(dump(r) for r in sorted(rows.values(), key=lambda r: (r[1], r[0])))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"generated_at":%s,"items":[\n%s\n]}\n' % (dump(now), body), encoding="utf-8")


def set_ing(rows, gtin, name, rec, mfg=""):
    """Puts an ingredient record on the row of this barcode. Manual text is never overwritten."""
    k = key(gtin)
    row = rows.setdefault(k, [k, name or k, mfg or "", None])
    old = row[3] or {}
    if old.get("s") == "manual" and rec.get("s") != "manual": return
    row[3] = rec


def text_record(text, lang, source):
    parts = ingredients(text)
    return {"t": text, "i": parts, "l": lang, "s": source} if parts else None


def add(file):
    entries = json.loads(pathlib.Path(file).read_text(encoding="utf-8-sig"))
    rows = load()
    n = 0
    for e in entries:
        text = e.get("text") or ", ".join(e.get("רכיבים") or [])
        rec = text_record(text, e.get("lang", "he"), "manual")
        if rec:
            set_ing(rows, e.get("gtin") or e["ברקוד"], e.get("name") or e.get("שם_מוצר"), rec); n += 1
    save(rows)
    print("added/updated", n, "| rows:", len(rows))


def merge(file):
    """Merges an uploaded ingredients file: {"items": rows} (new shape [gtin,name,mfg,record], or the old
    data.json shape with the record at index 4) or {"products": [{barcode, name, manufacturer, ingredients_text, source}]}.
    Prices are ignored. Unknown barcodes are added (shown in the ingredients tab only)."""
    data = json.loads(pathlib.Path(file).read_text(encoding="utf-8-sig"))
    if "products" in data:
        entries = []
        for p in data["products"]:
            rec = text_record((p.get("ingredients_text") or "").strip(), "he", p.get("source") or "manual")
            entries.append((p["barcode"], p.get("name"), p.get("manufacturer"), rec))
    else:
        entries = [(r[0], r[1], r[2], r[4] if len(r) > 4 else (r[3] if len(r) == 4 else None)) for r in data["items"]]
    rows = load()
    added = updated = 0
    for gtin, name, mfg, rec in entries:
        if not (str(gtin).isdigit() and isinstance(rec, dict) and rec.get("t")):
            continue
        k = key(gtin)
        if k in rows:
            set_ing(rows, k, rows[k][1], rec); updated += 1
        else:
            rows[k] = [k, name or k, mfg or "", rec]; added += 1
    save(rows)
    print("updated", updated, "| added", added, "| of", len(entries))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "add": add(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "merge": merge(sys.argv[2])
    else: print(__doc__)
