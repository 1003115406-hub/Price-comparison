"""Collects ingredient texts from Open Food Facts (ODbL) by barcode into docs/data/ingredients.json.
Which barcodes to look up comes from data/prices.db (run python/build_db.py first): products sold in the most stores first.
Usage: python python/fetch_ingredients.py --limit 6000 --max-minutes 100"""
import argparse, datetime, json, pathlib, sqlite3, sys, time, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import catalog

UA = "PriceComparisonPT/0.1 (personal project; github.com/1003115406-hub/Price-comparison)"
RECHECK_DAYS = 60
BATCH = 50
PACE = 7.0          # seconds between batch requests (Open Food Facts search allows ~10/min)
FIELDS = "code,product_name,ingredients_text,ingredients_text_he,lang"
CANARY = ["3017620422003", "5449000000996"]   # known products, used to verify batch mode works


def ean(g):
    g = str(g).lstrip("0")
    return g.zfill(13) if len(g) <= 13 else g


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            if e.code in (429, 503) and attempt < 4:
                wait = min(int(e.headers.get("Retry-After") or 0) or 30 * 2 ** attempt, 300)
                print(e.code, "- waiting", wait, "s", flush=True); time.sleep(wait); continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt < 4: time.sleep(5 * (attempt + 1)); continue
            raise


def query_batch(codes):
    """-> {ean: product} for the codes Open Food Facts knows. Raises if the answer looks incomplete."""
    url = "https://world.openfoodfacts.org/api/v2/search?" + urllib.parse.urlencode(
        {"code": ",".join(codes), "fields": FIELDS, "page_size": 100})
    d = _get(url) or {}
    prods = d.get("products") or []
    if int(d.get("count") or 0) > len(prods):
        raise ValueError("incomplete batch answer: count=%s got=%d" % (d.get("count"), len(prods)))
    return {ean(p["code"]): p for p in prods if p.get("code")}


def query_one(g):
    url = "https://world.openfoodfacts.org/api/v2/product/%s.json?fields=%s" % (g, FIELDS)
    d = _get(url)
    return d.get("product") if d and d.get("status") == 1 else None


def make_record(p, today):
    if p is None:
        return {"x": "not_found", "d": today.isoformat()}
    he = (p.get("ingredients_text_he") or "").strip()
    text, lang = (he, "he") if he else ((p.get("ingredients_text") or "").strip(), p.get("lang") or "und")
    if not text: status = "no_text"
    elif "\ufffd" in text: status = "bad_text"
    else:
        rec = catalog.text_record(text, lang, "openfoodfacts")
        if rec: return rec
        status = "bad_text"
    return {"x": status, "d": today.isoformat()}


def batch_mode_ok():
    try:
        got = query_batch(CANARY)
        ok = all(ean(c) in got for c in CANARY)
    except Exception as e:
        print("batch check failed:", str(e)[:100]); ok = False
    print("batch mode:", "on" if ok else "off (falling back to single lookups)", flush=True)
    return ok


def sold_products():
    """[(gtin, name)] of every product in the latest build, sold in more stores first."""
    db = pathlib.Path(__file__).resolve().parent.parent / "data" / "prices.db"
    if not db.exists():
        raise SystemExit("data/prices.db not found - run python/build_db.py first")
    con = sqlite3.connect(db)
    return con.execute("SELECT p.gtin, p.name FROM products p JOIN prices pr ON pr.gtin = p.gtin "
                       "GROUP BY p.gtin ORDER BY COUNT(*) DESC, p.gtin").fetchall()


def pending_items(rows, today, products):
    out = []
    for gtin, name in products:
        row = rows.get(catalog.key(gtin))
        r = row[3] if row else None
        if r and ("t" in r or (today - datetime.date.fromisoformat(r["d"])).days < RECHECK_DAYS):
            continue
        out.append((ean(gtin), name))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=6000)
    ap.add_argument("--max-minutes", type=float, default=100)
    args = ap.parse_args()
    deadline = time.time() + args.max_minutes * 60
    rows = catalog.load()
    today = datetime.date.today()
    pending = pending_items(rows, today, sold_products())
    todo = pending[:args.limit]
    print("pending:", len(pending), "| this run:", len(todo), flush=True)
    if not todo: return
    batch_on = batch_mode_ok()
    counts, handled = {}, 0
    step = BATCH if batch_on else 1
    for i in range(0, len(todo), step):
        if time.time() > deadline:
            print("time budget reached - stopping", flush=True); break
        chunk = todo[i:i + step]
        try:
            if batch_on:
                found = query_batch([g for g, _ in chunk])
                prods = [found.get(g) for g, _ in chunk]
            else:
                prods = [query_one(chunk[0][0])]
        except urllib.error.HTTPError as e:
            print("HTTP", e.code, "- stopping run", flush=True); break
        except Exception as e:
            print("error", str(e)[:100], "- stopping run", flush=True); break
        for (g, name), p in zip(chunk, prods):
            rec = make_record(p, today)
            status = rec.get("x", "found")
            counts[status] = counts.get(status, 0) + 1
            catalog.set_ing(rows, g, name, rec)
        catalog.save(rows); handled += len(chunk)
        if (i // step) % 10 == 0: print("progress:", handled, "/", len(todo), counts, flush=True)
        time.sleep(PACE if batch_on else 1.2)
    print("run results:", handled, "handled", counts, flush=True)


if __name__ == "__main__":
    main()
