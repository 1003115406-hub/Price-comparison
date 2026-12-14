"""Downloads the latest PromoFull of each automatically-downloaded branch, keeps only simple public
(non-club, non-coupon) promotions that are active today, and writes docs/data/promos/<chain>-<store_id>.json.

Usage: python python/promos.py [--dry]
Run AFTER python/export_static.py (it reads docs/data/prices/<id>.json for shelf prices).
Never fails the build: a store whose download/parse fails keeps its previous promos file.

Output per store: {"generated_at", "src": <portal file name>, "today": "YYYY-MM-DD",
                   "p": {gtin14: [rule, ...]}}
rule = {"d": description, "e": end date,
        "q": units, "t": bundle total in agorot, "u": unit price in agorot}   # fixed price (e.g. 2 for 15)
     | {"d", "e", "pc": percent, "u": unit price in agorot}                   # percent off the shelf price
     | {"d", "e"}                                                              # shown as text only (1+1, mix-and-match, ...)
Club-only promos, coupons, basket-threshold promos and weekday/hour-limited promos are skipped.
"""
import argparse
import datetime
import gzip
import html
import io
import json
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import matrixcatalog_fetch as mc  # noqa: E402
import ramilevy_fetch as rl  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data" / "promos"
PRICES = ROOT / "docs" / "data" / "prices"
UA = {"User-Agent": "Mozilla/5.0 (personal price-comparison project)"}
SHUFERSAL = "https://prices.shufersal.co.il"
# site key -> (portal, portal store number)
STORES = {
    "shufersal-334": ("shufersal", "334"),
    "shufersal-15": ("shufersal", "15"),
    "rami-levy-034": ("rami", "034"),
    "rami-levy-039": ("rami", "039"),
    "freshmarket-022": ("freshmarket", "022"),
    "shufersal-22": ("shufersal", "22"),
    "shufersal-300": ("shufersal", "300"),
    "mahsanei-hashuk-263": ("matrixcatalog", "263"),
    "netiv-hachesed-042": ("netiv-hachesed", "042"),
}
MAX_ITEMS_PER_PROMO = 3000          # bigger than this is a store-wide promo, not a product promo
MAX_RULES_PER_GTIN = 3
AUDIENCE_ONLY = re.compile(r"תו זהב|מועדון|חברי|גמלא|סטודנט|עובדי|חייל|קשיש|תושב", re.I)  # benefits for a specific audience, not for everyone
BASKET_CONDITION = re.compile(r"(קני(?:ה|יה)|קניה)\s*מעל|מעל\s*\d+\s*(?:ש\"?ח|₪)|בקנית\s*מעל|מינימום\s*קניה", re.I)


def today_il():
    return datetime.datetime.now(ZoneInfo("Asia/Jerusalem")).date().isoformat()


def to_root(data):
    if data[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            data = z.read([n for n in z.namelist() if not n.endswith("/")][0])
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return ET.fromstring(data)


# ------------------------------------------------------------------ downloads
_cerberus_names = {}


def cerberus_listing(user):
    if user not in _cerberus_names:
        pwd = rl.PASSWORD if user == rl.USER else ""
        page = rl.request(rl.BASE + "/login").decode("utf-8", "replace")
        rl.request(rl.BASE + "/login/user", {"username": user, "password": pwd, "Submit": "Sign in", "csrftoken": rl.csrf(page)})
        page = rl.request(rl.BASE + "/file").decode("utf-8", "replace")
        form = {"sEcho": "1", "iColumns": "5", "sColumns": ",,,,", "iDisplayStart": "0", "iDisplayLength": "100000",
                "mDataProp_0": "fname", "mDataProp_1": "typeLabel", "mDataProp_2": "size", "mDataProp_3": "ftime",
                "mDataProp_4": "", "sSearch": "", "bRegex": "false", "iSortingCols": "0", "cd": "/", "csrftoken": rl.csrf(page)}
        raw = rl.request(rl.BASE + "/file/json/dir", form, {"X-Requested-With": "XMLHttpRequest"}).decode("utf-8", "replace")
        _cerberus_names[user] = [(e.get("fname") or e.get("name")) for e in json.loads(raw).get("aaData", []) if isinstance(e, dict)]
    return _cerberus_names[user]


def fetch_cerberus(user, store):
    short = store.lstrip("0")
    names = [n for n in cerberus_listing(user) if n.lower().startswith("promofull") and re.search(r"-0*%s-\d" % short, n)]
    if not names:
        raise RuntimeError("no PromoFull listed")
    name = max(names, key=lambda n: rl.stamp(n, short))
    return name, rl.request(rl.BASE + "/file/d/" + urllib.parse.quote(name))


def fetch_rami(store):
    return fetch_cerberus(rl.USER, store)


def fetch_freshmarket(store):
    return fetch_cerberus("freshmarket", store)


def fetch_shufersal(store):
    req = urllib.request.Request(f"{SHUFERSAL}/FileObject/UpdateCategory?catID=4&storeId={store}&sort=Time&sortdir=Desc", headers=UA)
    page = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    cands = []
    for href in re.findall(r"""href=["']([^"']+)["']""", page):
        href = html.unescape(href)
        m = re.search(r"/(PromoFull[^/?]*?-0*%s-\d{8}-\d{6}\.gz)" % re.escape(store), href)
        if m:
            cands.append((m[1], href))
    if not cands:
        raise RuntimeError("no PromoFull listed")
    name, href = max(cands, key=lambda c: re.sub(r"\D", "", c[0].split("-", 1)[-1])[-14:])
    return name, urllib.request.urlopen(urllib.request.Request(href, headers=UA), timeout=120).read()


def fetch_matrixcatalog(store):
    name, data = mc.fetch_latest(store, chain_id="7290661400001", chain_name="מחסני השוק", file_type="PromoFull")
    if not name or not data:
        raise RuntimeError("no PromoFull listed")
    return name, data


def fetch_local(chain_dir, store):
    folder = ROOT / "data" / "raw" / chain_dir / store
    cands = [p for p in folder.glob("[Pp]romo[Ff]ull*") if p.is_file()]
    if not cands:
        raise RuntimeError(f"no local PromoFull in {folder}")
    p = max(cands, key=lambda f: (re.sub(r"\D", "", f.name)[-14:], f.stat().st_mtime))
    return p.name, p.read_bytes()


FETCH = {"rami": fetch_rami, "freshmarket": fetch_freshmarket, "shufersal": fetch_shufersal, "matrixcatalog": fetch_matrixcatalog, "netiv-hachesed": lambda store: fetch_local("netiv-hachesed", store)}


# ------------------------------------------------------------------ parsing
def tx(e, *names):
    for n in names:
        v = e.findtext(n)
        if v is not None and v.strip():
            return v.strip()
    return ""


def dec(s):
    try:
        return Decimal(s) if s not in ("", None) else None
    except InvalidOperation:
        return None


def number_in_text(value, text):
    """True if the number appears in text as a standalone number (14.9 matches '14.90' and '14.9')."""
    cands = {format(value.normalize(), "f"), format(value, ".2f"), format(value, ".1f")}
    if value == value.to_integral_value():
        cands.add(str(int(value)))
    text = text.replace(",", ".")
    return any(re.search(r"(?<![\d.])" + re.escape(c) + r"(?!\.?\d)", text) for c in cands)


def club_ok(p):
    ids = set()
    for tag in ("ClubID", "ClubId"):
        for e in p.iter(tag):
            m = re.match(r"\s*(\d+)", e.text or "")
            if m:
                ids.add(int(m.group(1)))
    return (not ids) or (0 in ids)


def classify(desc, minq, price, rate):
    """-> rule fields for one item of a promotion (without d/e)."""
    pm = re.search(r"(\d+(?:\.\d+)?)\s*%", desc)
    if rate and rate > 0 and pm and abs(Decimal(pm.group(1)) - rate) <= Decimal("0.6") and (minq is None or minq <= 1):
        return {"pc": float(rate.quantize(Decimal("0.1")))}
    if price and price > 0 and minq and minq >= 1 and minq == minq.to_integral_value() and minq <= 50 and number_in_text(price, desc):
        return {"q": int(minq), "t": int((price * 100).to_integral_value())}
    return {}


def parse(root, today):
    """-> list of (gtin14, rule dict). Handles both XML layouts (Groups/PromotionItem and flat Item)."""
    out = []
    for p in root.iter("Promotion"):
        desc = tx(p, "PromotionDescription")
        start = (tx(p, "PromotionStartDate") or tx(p, "PromotionStartDateTime"))[:10]
        end = (tx(p, "PromotionEndDate") or tx(p, "PromotionEndDateTime"))[:10]
        if not desc or not (start <= today <= end):
            continue
        ar = p.find("AdditionalRestrictions")
        coupon = (ar.findtext("AdditionalIsCoupon") if ar is not None else None) or tx(p, "AdditionalIsCoupon")
        active = (ar.findtext("AdditionalIsActive") if ar is not None else None)
        if coupon.strip() == "1" or (active is not None and active.strip() == "0"):
            continue
        if tx(p, "PromotionDays") or not club_ok(p) or BASKET_CONDITION.search(desc) or AUDIENCE_ONLY.search(desc):
            continue
        groups = p.findall("./Groups/Group")
        entries = []   # (itemcode, minq, price, rate)
        if groups:
            if any((dec(tx(g, "MinPurchaseAmount")) or 0) > 0 for g in groups):
                continue
            single = len(groups) == 1
            for g in groups:
                for it in g.findall("./PromotionItems/PromotionItem"):
                    entries.append((tx(it, "ItemCode"), dec(tx(it, "MinQty")), dec(tx(it, "DiscountedPrice")), dec(tx(it, "DiscountRate")), single))
        else:
            single = True
            minq, price, rate = dec(tx(p, "MinQty")), dec(tx(p, "DiscountedPrice")), dec(tx(p, "DiscountRate"))
            for it in p.findall("./PromotionItems/Item"):
                entries.append((tx(it, "ItemCode"), minq, price, rate, single))
        if not entries or len(entries) > MAX_ITEMS_PER_PROMO:
            continue
        for code, minq, price, rate, single in entries:
            if not (code.isdigit() and 8 <= len(code) <= 14) or set(code) == {"0"}:
                continue
            fields = classify(desc, minq, price, rate) if single else {}
            out.append((code.zfill(14), dict({"d": desc[:90], "e": end}, **fields)))
    return out


# ------------------------------------------------------------------ build per store
def shelf_prices(site_id):
    f = PRICES / f"{site_id}.json"
    if not f.exists():
        return None
    rows = json.loads(f.read_text(encoding="utf-8"))["rows"]
    return {str(r[0]).zfill(14): r[3] for r in rows}


def build(site_id, root, today, shelf):
    best = {}
    for gtin, rule in parse(root, today):
        if gtin not in shelf:
            continue
        price = shelf[gtin]
        if "t" in rule:
            unit = round(rule["t"] / rule["q"])
            if unit >= price:          # not actually cheaper than the shelf price: ignore the numbers
                rule = {"d": rule["d"], "e": rule["e"]}
            else:
                rule["u"] = unit
        elif "pc" in rule:
            rule["u"] = round(price * (1 - rule["pc"] / 100))
        best.setdefault(gtin, {})[rule["d"]] = rule
    result = {}
    for gtin, rules in best.items():
        ordered = sorted(rules.values(), key=lambda r: (r.get("u", 10**9), r["d"]))
        result[gtin] = ordered[:MAX_RULES_PER_GTIN]
    return result


def write_step_summary(payload):
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    lines = [
        "### סיכום עדכון מבצעים",
        "",
        f"- עודכנו: **{payload['updated']}**",
        f"- נכשלו: **{payload['failed']}**",
        f"- דולגו (אין קובץ מחירים): **{payload['skipped']}**",
        "",
        "| סניף | מצב | פרטים |",
        "|---|---|---|",
    ]
    for site_id, result in payload["stores"].items():
        detail = result.get("error") or result.get("src") or "אין קובץ מחירים"
        lines.append(f"| `{site_id}` | {result['status']} | {detail} |")
    with open(summary_path, "a", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="do not write files")
    args = ap.parse_args()
    today = today_il()
    OUT.mkdir(parents=True, exist_ok=True)
    outcomes = {}
    updated = failed = skipped = 0

    for site_id, (portal, store) in STORES.items():
        try:
            shelf = shelf_prices(site_id)
            if shelf is None:
                print(f"[{site_id}] no price file, skipped")
                outcomes[site_id] = {"status": "skipped_no_price_file"}
                skipped += 1
                continue

            name, data = FETCH[portal](store)
            root = to_root(data)
            inner = (root.findtext("StoreID") or root.findtext("StoreId") or "").strip()
            if inner.lstrip("0") != store.lstrip("0"):
                raise RuntimeError(f"inner StoreID {inner!r} does not match requested {store!r}")

            promos = build(site_id, root, today, shelf)
            kinds = {"fixed": 0, "percent": 0, "text": 0}
            for rules in promos.values():
                for rule in rules:
                    kinds["fixed" if "t" in rule else "percent" if "pc" in rule else "text"] += 1
            print(f"[{site_id}] {name}: {len(promos)} products with promos, rules {kinds}")
            shown = 0
            for gtin, rules in promos.items():
                for rule in rules:
                    if "u" in rule and shown < 4:
                        print("     sample:", gtin, "shelf", shelf[gtin], rule)
                        shown += 1

            payload = {
                "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "src": name,
                "today": today,
                "p": promos,
            }
            if not args.dry:
                target = OUT / f"{site_id}.json"
                temporary = target.with_name(target.name + ".tmp")
                temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
                temporary.replace(target)
                print(f"[{site_id}] wrote {target.stat().st_size} bytes")
            outcomes[site_id] = {"status": "updated", "src": name, "products": len(promos), "rules": kinds}
            updated += 1
        except Exception as exc:  # keep the previous file for this store
            message = repr(exc)
            print(f"[{site_id}] FAILED: {message} (previous promos file kept)")
            outcomes[site_id] = {"status": "failed_previous_file_kept", "error": message}
            failed += 1

    status = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "today": today,
        "updated": updated,
        "failed": failed,
        "skipped": skipped,
        "total": len(STORES),
        "stores": outcomes,
    }
    print(f"Promos updated for {updated}/{len(STORES)} stores; failed={failed}, skipped={skipped}")
    if not args.dry:
        target = OUT / "status.json"
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(json.dumps(status, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(target)
    write_step_summary(status)


if __name__ == "__main__":
    main()
