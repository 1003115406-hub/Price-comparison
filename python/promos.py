"""Downloads the latest PromoFull of each automatically-downloaded branch, keeps only simple public
(non-club, non-coupon) promotions that are active today, and writes docs/data/promos/<chain>-<store_id>.json.

Usage: python python/promos.py [--dry] [--force] [--workers 6]
Run AFTER python/export_static.py (it reads docs/data/prices/<id>.json for shelf prices).
Skips stores already updated today (unless --force is passed) and runs remaining stores concurrently.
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
import concurrent.futures
import datetime
import gzip
import html
import io
import json
import os
import pathlib
import re
import sys
import threading
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import carrefour_fetch as cf  # noqa: E402
import matrixcatalog_fetch as mc  # noqa: E402
import netivhachesed_fetch as nh  # noqa: E402
import ramilevy_fetch as rl  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data" / "promos"
PRICES = ROOT / "docs" / "data" / "prices"
SOURCES_PATH = ROOT / "data" / "sources.json"
UA = {"User-Agent": "Mozilla/5.0 (personal price-comparison project)"}
SHUFERSAL = "https://prices.shufersal.co.il"

CHAIN_PORTAL = {
    "shufersal": "shufersal",
    "rami-levy": "rami",
    "freshmarket": "freshmarket",
    "osher-ad": "osher-ad",
    "carrefour": "carrefour",
    "netiv-hachesed": "netiv-hachesed",
    "mahsanei-hashuk": "matrixcatalog",
}
DISABLED_STORES = set()

FALLBACK_STORES = {
    "shufersal-334": ("shufersal", "334"),
    "shufersal-15": ("shufersal", "15"),
    "rami-levy-034": ("rami", "034"),
    "rami-levy-039": ("rami", "039"),
    "freshmarket-022": ("freshmarket", "022"),
    "shufersal-22": ("shufersal", "22"),
    "shufersal-300": ("shufersal", "300"),
    "netiv-hachesed-042": ("netiv-hachesed", "042"),
}
MAX_ITEMS_PER_PROMO = 250           # bigger than this is a store/brand-wide promo, not a product promo
MAX_RULES_PER_GTIN = 4
COUPON_TEXT = re.compile(r"קופון|שובר|הנחת\s*קופון", re.I)
AUDIENCE_ONLY = re.compile(r"תו זהב|מועדון|חברי|גמלא|סטודנט|עובדי|חייל|קשיש|תושב", re.I)  # benefits for a specific audience, not for everyone
BASKET_CONDITION = re.compile(r"(קני(?:ה|יה)|קניה)\s*מעל|מעל\s*\d+\s*(?:ש\"?ח|₪)|בקנית\s*מעל|מינימום\s*קניה", re.I)


def load_stores(include_disabled=False):
    if not SOURCES_PATH.is_file():
        return dict(FALLBACK_STORES)
    sources = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    stores = {}
    for s in sources:
        chain = s["chain"]
        sid = str(s["store_id"])
        site_id = f"{chain}-{sid}"
        if site_id in DISABLED_STORES:
            if include_disabled and chain == "mahsanei-hashuk":
                stores[site_id] = ("matrixcatalog", sid)
            continue
        portal = CHAIN_PORTAL.get(chain)
        if portal:
            stores[site_id] = (portal, sid)
    return stores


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
_cerberus_lock = threading.Lock()
_shufersal_sem = threading.Semaphore(6)


def cerberus_listing(user):
    with _cerberus_lock:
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
    names = [n for n in cerberus_listing(user) if n.lower().startswith("promofull") and re.search(r"-0*%s-\d{8}" % short, n)]
    if not names:
        raise RuntimeError("no PromoFull listed")
    name = max(names, key=lambda n: rl.stamp(n, short))
    return name, rl.request(rl.BASE + "/file/d/" + urllib.parse.quote(name))


def fetch_rami(store):
    return fetch_cerberus(rl.USER, store)


def fetch_freshmarket(store):
    return fetch_cerberus("freshmarket", store)


def fetch_osherad(store):
    return fetch_cerberus("osherad", store)


def fetch_shufersal(store):
    with _shufersal_sem:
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


def fetch_carrefour(store):
    name, data = cf.fetch_latest(store, file_type="PromoFull")
    if not name or not data:
        raise RuntimeError("no PromoFull listed")
    return name, data


def fetch_matrixcatalog(store):
    name, data = mc.fetch_latest(store, chain_id="7290661400001", chain_name="מחסני השוק", file_type="PromoFull")
    if not name or not data:
        raise RuntimeError("no PromoFull listed")
    return name, data


def fetch_local(chain_dir, store):
    folder = ROOT / "data" / "raw" / chain_dir / store
    if not folder.is_dir():
        return None, None
    cands = [p for p in folder.glob("[Pp]romo[Ff]ull*") if p.is_file()]
    if not cands:
        return None, None
    p = max(cands, key=lambda f: (re.sub(r"\D", "", f.name)[-14:], f.stat().st_mtime))
    return p.name, p.read_bytes()


def fetch_netiv(store):
    today_ymd = today_il().replace("-", "")
    name, data = fetch_local("netiv-hachesed", store)
    if name and today_ymd in name and data:
        return name, data
    try:
        r_name, r_data = nh.fetch_latest(store, file_type="PromoFull")
        if r_name and r_data:
            return r_name, r_data
    except Exception:
        if name and data:
            return name, data
        raise
    if name and data:
        return name, data
    raise RuntimeError("no PromoFull listed")


FETCH = {
    "rami": fetch_rami,
    "freshmarket": fetch_freshmarket,
    "osher-ad": fetch_osherad,
    "shufersal": fetch_shufersal,
    "carrefour": fetch_carrefour,
    "matrixcatalog": fetch_matrixcatalog,
    "netiv-hachesed": fetch_netiv,
}


# ------------------------------------------------------------------ parsing
def clean_promo_desc(s):
    s = " ".join(str(s or "").split())
    s = re.sub(r"(\d)(ב)(\d)", r"\1 \2-\3", s)
    s = re.sub(r"([א-ת])(\d)", r"\1 \2", s)
    s = re.sub(r"(\d)(?![ב]\d)([א-ת])", r"\1 \2", s)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*(?:ש[\"״׳']{1,2}ח|שח|ש)(?=\s|$|[-–,.])", r"\1 ₪", s)
    s = re.sub(r"(?:^|\s)ח[\"״׳']{1,2}ע(?=\s|$|[-–,.])", " ", s)
    s = re.sub(r"(?:^|\s)סדרת\s+\d{4,}(?=\s|$|[-–,.])", " ", s)
    s = re.sub(r"\s*[-–]\s*(?=$)", "", s)
    return " ".join(s.split())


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


def parse(root, today, include_conditional=False):
    """-> list of (gtin14, rule dict). Skips coupons, club-only, basket-threshold and day-limited promos by default."""
    out = []
    for p in root.iter("Promotion"):
        desc = clean_promo_desc(tx(p, "PromotionDescription"))
        start = (tx(p, "PromotionStartDate") or tx(p, "PromotionStartDateTime"))[:10]
        end = (tx(p, "PromotionEndDate") or tx(p, "PromotionEndDateTime"))[:10]
        if not desc or not (start <= today <= end):
            continue
        ar = p.find("AdditionalRestrictions")
        coupon = (ar.findtext("AdditionalIsCoupon") if ar is not None else None) or tx(p, "AdditionalIsCoupon")
        active = (ar.findtext("AdditionalIsActive") if ar is not None else None)
        if active is not None and active.strip() == "0":
            continue
        conds = []
        if coupon.strip() == "1" or COUPON_TEXT.search(desc):
            conds.append("קופון")
        if not club_ok(p):
            conds.append("חברי מועדון בלבד")
        elif AUDIENCE_ONLY.search(desc):
            conds.append("קהל יעד / מועדון")
        if tx(p, "PromotionDays"):
            conds.append("ימים/שעות מוגדרים")
        if conds and not include_conditional:
            continue
        groups = p.findall("./Groups/Group")
        entries = []   # (itemcode, minq, price, rate)
        if groups:
            min_amts = [dec(tx(g, "MinPurchaseAmount")) or Decimal(0) for g in groups]
            max_min_amt = max(min_amts) if min_amts else Decimal(0)
            if max_min_amt > 0:
                amt_str = str(int(max_min_amt)) if max_min_amt == max_min_amt.to_integral_value() else str(max_min_amt)
                conds.append(f"קנייה מעל ₪{amt_str}")
            elif BASKET_CONDITION.search(desc):
                conds.append("מותנה בסכום קנייה")
            single = len(groups) == 1
            for g in groups:
                for it in g.findall("./PromotionItems/PromotionItem"):
                    entries.append((tx(it, "ItemCode"), dec(tx(it, "MinQty")), dec(tx(it, "DiscountedPrice")), dec(tx(it, "DiscountRate")), single))
        else:
            if BASKET_CONDITION.search(desc):
                conds.append("מותנה בסכום קנייה")
            single = True
            minq, price, rate = dec(tx(p, "MinQty")), dec(tx(p, "DiscountedPrice")), dec(tx(p, "DiscountRate"))
            for it in p.findall("./PromotionItems/Item"):
                entries.append((tx(it, "ItemCode"), minq, price, rate, single))
        if not include_conditional and any("קנייה מעל" in c or c == "מותנה בסכום קנייה" for c in conds):
            continue
        if not entries or len(entries) > MAX_ITEMS_PER_PROMO:
            continue
        for code, minq, price, rate, single in entries:
            if not (code.isdigit() and 8 <= len(code) <= 14) or set(code) == {"0"}:
                continue
            fields = classify(desc, minq, price, rate) if single else {}
            if "קופון" in conds and not fields and not re.search(r"\d+(?:\.\d+)?\s*(?:%|₪|ש\"ח|שח|ב-?\d)", desc):
                continue
            rule = dict({"d": desc[:90], "e": end}, **fields)
            if conds:
                rule["c"] = conds
            out.append((code.zfill(14), rule))
    return out


# ------------------------------------------------------------------ build per store
def shelf_prices(site_id):
    f = PRICES / f"{site_id}.json"
    if not f.exists():
        return None
    rows = json.loads(f.read_text(encoding="utf-8"))["rows"]
    return {str(r[0]).zfill(14): r[3] for r in rows}


def build(site_id, root, today, shelf, include_conditional=False):
    best = {}
    for gtin, rule in parse(root, today, include_conditional=include_conditional):
        if gtin not in shelf:
            continue
        price = shelf[gtin]
        if "t" in rule:
            unit = round(rule["t"] / rule["q"])
            if unit >= price:          # not actually cheaper than the shelf price: ignore the numbers
                rule = {k: v for k, v in rule.items() if k in ("d", "e", "c")}
            else:
                rule["u"] = unit
        elif "pc" in rule:
            rule["u"] = round(price * (1 - rule["pc"] / 100))
        best.setdefault(gtin, {})[rule["d"]] = rule
    result = {}
    for gtin, rules in best.items():
        ordered = sorted(rules.values(), key=lambda r: (bool(r.get("c")), r.get("u", 10**9), r["d"]))
        result[gtin] = ordered[:MAX_RULES_PER_GTIN]
    return result


def is_updated_today(site_id, today):
    f = OUT / f"{site_id}.json"
    if not f.is_file():
        return False
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
        return data.get("today") == today and isinstance(data.get("p"), dict)
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="do not write files")
    ap.add_argument("--force", action="store_true", help="re-download promos even if already updated today")
    ap.add_argument("--workers", type=int, default=6, help="max concurrent promo fetches")
    ap.add_argument("--include-disabled", action="store_true", help="include disabled portals")
    ap.add_argument("--include-conditional", action="store_true", help="include coupon, club-only, basket-threshold and day-limited promos")
    args = ap.parse_args()
    today = today_il()
    OUT.mkdir(parents=True, exist_ok=True)
    stores = load_stores(include_disabled=args.include_disabled)

    print_lock = threading.Lock()
    to_fetch = []
    skipped_today = 0
    skipped_no_price = 0

    for site_id, (portal, store) in stores.items():
        shelf = shelf_prices(site_id)
        if shelf is None:
            print(f"[{site_id}] no price file, skipped")
            skipped_no_price += 1
            continue
        if not args.force and is_updated_today(site_id, today):
            skipped_today += 1
            continue
        to_fetch.append((site_id, portal, store, shelf))

    if skipped_today:
        print(f"Skipped {skipped_today} store(s) already updated today ({today}).")

    def process_store(item):
        site_id, portal, store, shelf = item
        lines = []
        try:
            name, data = FETCH[portal](store)
            root = to_root(data)
            inner = (root.findtext("StoreID") or root.findtext("StoreId") or "").strip()
            if inner.lstrip("0") != store.lstrip("0"):
                lines.append(f"[{site_id}] STOP: inner StoreID {inner} != {store}")
                with print_lock:
                    print("\n".join(lines), flush=True)
                return False
            promos = build(site_id, root, today, shelf, include_conditional=args.include_conditional)
            kinds = {"fixed": 0, "percent": 0, "text": 0}
            for rules in promos.values():
                for r in rules:
                    kinds["fixed" if "t" in r else "percent" if "pc" in r else "text"] += 1
            lines.append(f"[{site_id}] {name}: {len(promos)} products with promos, rules {kinds}")
            shown = 0
            for gtin, rules in promos.items():
                for r in rules:
                    if "u" in r and shown < 2:
                        lines.append(f"     sample: {gtin} shelf {shelf[gtin]} {r}")
                        shown += 1
            payload = {"generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                       "src": name, "today": today, "p": promos}
            if not args.dry:
                target = OUT / f"{site_id}.json"
                tmp = OUT / f".{site_id}.json.tmp"
                tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
                os.replace(tmp, target)
                lines.append(f"[{site_id}] wrote {target.stat().st_size} bytes")
            with print_lock:
                print("\n".join(lines), flush=True)
            return True
        except Exception as exc:  # keep the previous file for this store
            with print_lock:
                print(f"[{site_id}] FAILED: {exc!r} (previous promos file kept)", flush=True)
            return False

    ok = skipped_today
    if to_fetch:
        max_workers = max(1, min(args.workers, len(to_fetch)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
            for res in pool.map(process_store, to_fetch):
                if res:
                    ok += 1
    print(f"Promos updated/current for {ok}/{len(stores)} stores (fetched={ok - skipped_today}, skipped_today={skipped_today}, no_price={skipped_no_price})")


if __name__ == "__main__":
    main()
