"""Collects ingredient texts from Open Food Facts (ODbL) by barcode. Resumable.
Usage: python python/fetch_ingredients.py --limit 1000
Results are appended to data/ingredients/products.jsonl. Manual entries
(data/ingredients/manual.jsonl) always take precedence and are never queried."""
import argparse, datetime, json, pathlib, time, urllib.error, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "ingredients" / "products.jsonl"
MAN = ROOT / "data" / "ingredients" / "manual.jsonl"
UA = "PriceComparisonPT/0.1 (personal project; github.com/1003115406-hub/Price-comparison)"
RECHECK_DAYS = 60

def ean(g):
    g = str(g).lstrip("0")
    return g.zfill(13) if len(g) <= 13 else g

def load(path):
    out = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line); out[ean(r["gtin"])] = r
    return out

def query(g):
    url = ("https://world.openfoodfacts.org/api/v2/product/%s.json?fields=code,product_name,"
           "ingredients_text,ingredients_text_he,lang" % g)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.load(r)
            return d.get("product") if d.get("status") == 1 else None
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            if e.code == 429 and attempt < 3:
                wait = min(int(e.headers.get("Retry-After") or 0) or 30 * 2 ** attempt, 300)
                print("429 rate limit - waiting", wait, "s"); time.sleep(wait); continue
            raise

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--limit", type=int, default=1000)
    limit = ap.parse_args().limit
    items = json.loads((ROOT / "docs" / "data.json").read_text(encoding="utf-8"))["items"]
    items.sort(key=lambda i: -len(i[3]))            # products sold in more branches first
    done, manual = load(DB), load(MAN)
    today = datetime.date.today()
    pending, seen = [], set()
    for it in items:
        g = ean(it[0])
        if g in seen or g in manual: continue
        seen.add(g)
        r = done.get(g)
        if r and (r["status"] == "found" or (today - datetime.date.fromisoformat(r["fetched"])).days < RECHECK_DAYS):
            continue
        pending.append((g, it[1]))
    print("pending:", len(pending), "| this run:", min(limit, len(pending)))
    DB.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    with DB.open("a", encoding="utf-8") as f:
        for g, name in pending[:limit]:
            try:
                p = query(g)
            except urllib.error.HTTPError as e:
                print("HTTP", e.code, "- stopping run"); break
            except Exception as e:
                print("error", g, str(e)[:80]); time.sleep(2); continue
            rec = {"gtin": g, "name": name, "fetched": today.isoformat(), "source": "openfoodfacts"}
            if p is None:
                rec["status"] = "not_found"
            else:
                he = (p.get("ingredients_text_he") or "").strip()
                text, lang = (he, "he") if he else ((p.get("ingredients_text") or "").strip(), p.get("lang") or "und")
                if not text: rec["status"] = "no_text"
                elif "\ufffd" in text: rec["status"] = "bad_text"
                else: rec.update(status="found", text=text, lang=lang)
            counts[rec["status"]] = counts.get(rec["status"], 0) + 1
            f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush()
            time.sleep(1.2)
    print("run results:", counts)

if __name__ == "__main__":
    main()
