"""TEMPORARY probe: lists promo files on the three portals and prints a sample. Safe to delete."""
import gzip, html, io, json, re, sys, urllib.parse, urllib.request, zipfile
import xml.etree.ElementTree as ET
sys.path.insert(0, "python")
import ramilevy_fetch as rl
import citymarket_fetch as cm

def to_xml(data):
    if data[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            data = z.read([n for n in z.namelist() if not n.endswith("/")][0])
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return data

def describe(label, data):
    raw = to_xml(data)
    print(f"--- SAMPLE {label}: {len(raw)} bytes")
    print(raw[:1800].decode("utf-8", "replace"))
    try:
        root = ET.fromstring(raw)
        promos = [e for e in root.iter() if e.tag in ("Promotion", "Sale")]
        print("promo elements:", len(promos))
        if promos:
            print("first promo xml:\n", ET.tostring(promos[0], encoding="unicode")[:2500])
            tags = {}
            for p in promos[:500]:
                for c in p:
                    tags[c.tag] = tags.get(c.tag, 0) + 1
            print("child tags (first 500):", tags)
    except Exception as exc:
        print("parse failed:", repr(exc))

# ---------- Rami Levy ----------
print("=========== RAMI LEVY")
try:
    page = rl.request(rl.BASE + "/login").decode("utf-8", "replace")
    rl.request(rl.BASE + "/login/user", {"username": rl.USER, "password": rl.PASSWORD, "Submit": "Sign in", "csrftoken": rl.csrf(page)})
    page = rl.request(rl.BASE + "/file").decode("utf-8", "replace")
    form = {"sEcho": "1", "iColumns": "5", "sColumns": ",,,,", "iDisplayStart": "0", "iDisplayLength": "100000",
            "mDataProp_0": "fname", "mDataProp_1": "typeLabel", "mDataProp_2": "size", "mDataProp_3": "ftime",
            "mDataProp_4": "", "sSearch": "", "bRegex": "false", "iSortingCols": "0", "cd": "/", "csrftoken": rl.csrf(page)}
    listing = json.loads(rl.request(rl.BASE + "/file/json/dir", form, {"X-Requested-With": "XMLHttpRequest"}).decode("utf-8", "replace"))
    names = [(e.get("fname") or e.get("name")) if isinstance(e, dict) else str(e) for e in listing.get("aaData", [])]
    prefixes = {}
    for n in names:
        p = re.match(r"[A-Za-z]+", n)
        prefixes[p.group(0).lower() if p else "?"] = prefixes.get(p.group(0).lower() if p else "?", 0) + 1
    print("file prefixes:", prefixes)
    for store in ("034", "039"):
        promo = sorted([n for n in names if n.lower().startswith("promo") and f"-{store}-" in n])
        print(store, "promo files:", len(promo), promo[-4:])
        full = [n for n in promo if n.lower().startswith("promofull")]
        if full:
            latest = max(full, key=lambda n: rl.stamp(n, store.lstrip("0")))
            data = rl.request(rl.BASE + "/file/d/" + urllib.parse.quote(latest))
            describe("rami-levy " + store + " " + latest, data)
except Exception as exc:
    print("RAMI LEVY probe failed:", repr(exc))

# ---------- Shufersal ----------
print("=========== SHUFERSAL")
SB = "https://prices.shufersal.co.il"
for cat in range(0, 8):
    try:
        req = urllib.request.Request(f"{SB}/FileObject/UpdateCategory?catID={cat}&storeId=334&sort=Time&sortdir=Desc", headers={"User-Agent": "Mozilla/5.0"})
        page = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
        found = []
        for href in re.findall(r"""href=["']([^"']+)["']""", page):
            href = html.unescape(href)
            m = re.search(r"/([A-Za-z]+[^/?]*?\.(?:gz|xml))", href)
            if m:
                found.append((m.group(1), href))
        print("catID", cat, "files:", len(found), [f[0] for f in found[:2]])
        if found and re.match(r"(?i)promofull", found[0][0]):
            data = urllib.request.urlopen(urllib.request.Request(found[0][1], headers={"User-Agent": "Mozilla/5.0"}), timeout=90).read()
            describe("shufersal 334 " + found[0][0], data)
    except Exception as exc:
        print("catID", cat, "failed:", repr(exc))

# ---------- City Market ----------
print("=========== CITY MARKET")
for f in (0, 1):
    try:
        page = cm.get(f"{cm.BASE}/?s=029&f={f}&t=2").decode("utf-8", "replace")
        rows = cm.parse_rows(page)
        print("f=", f, "rows:", len(rows), [(r[1][:4]) for r in rows[:3]])
        names = [(re.search(r"Promo[\w.\-]+", " ".join(c), re.I), h) for h, c in rows]
        names = [(m.group(0), h) for m, h in names if m]
        print("promo names:", [n for n, _ in names[:3]])
        if names and f == 1 or (names and f == 0):
            n, h = names[0]
            describe("city-market 029 " + n, cm.get(cm.BASE + h))
    except Exception as exc:
        print("f=", f, "failed:", repr(exc))
