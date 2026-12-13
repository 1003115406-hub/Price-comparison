"""TEMPORARY: statistics on promo files."""
import gzip, html, io, json, re, sys, urllib.parse, urllib.request, zipfile, collections, datetime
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
    return ET.fromstring(data)

def tx(e, *names):
    for n in names:
        v = e.findtext(n)
        if v is not None and v.strip():
            return v.strip()
    return ""

def stats(label, root):
    print("=====", label)
    promos = list(root.iter("Promotion"))
    today = "2026-12-13"
    c = collections.Counter()
    samples = collections.defaultdict(list)
    for p in promos:
        start = (tx(p, "PromotionStartDate") or tx(p, "PromotionStartDateTime"))[:10]
        end = (tx(p, "PromotionEndDate") or tx(p, "PromotionEndDateTime"))[:10]
        active = start <= today <= end
        ar = p.find("AdditionalRestrictions")
        coupon = (ar.findtext("AdditionalIsCoupon") if ar is not None else None) or tx(p, "AdditionalIsCoupon")
        club = tx(p, "ClubID", "ClubId") or ",".join(x.text or "" for x in p.iter("ClubId"))
        groups = p.findall("./Groups/Group")
        key = ("active" if active else "inactive", "coupon" if coupon == "1" else "nocoupon",
               "groups%d" % min(len(groups), 3) if groups else "flat",
               "RT" + (tx(p, "RewardType") or (tx(groups[0].find("PromotionItems/PromotionItem") , "RewardType") if groups and groups[0].find("PromotionItems/PromotionItem") is not None else "")),
               "DT" + (tx(p, "DiscountType") or (tx(groups[0], "DiscountType") if groups else "")))
        c[key] += 1
        if active and coupon != "1" and len(samples[key]) < 3:
            if groups:
                g = groups[0]
                it = g.find("PromotionItems/PromotionItem")
                n_items = sum(len(gg.findall("PromotionItems/PromotionItem")) for gg in groups)
                info = dict(minpurchase=tx(g, "MinPurchaseAmount"), minqty=tx(it, "MinQty") if it is not None else "", price=tx(it, "DiscountedPrice") if it is not None else "", rate=tx(it, "DiscountRate") if it is not None else "", items=n_items)
            else:
                info = dict(minqty=tx(p, "MinQty"), price=tx(p, "DiscountedPrice"), rate=tx(p, "DiscountRate"), items=len(p.findall("./PromotionItems/Item")))
            samples[key].append((tx(p, "PromotionDescription"), start, end, "club=" + club, "days=" + tx(p, "PromotionDays"), info))
    print("total", len(promos))
    for k, v in c.most_common(14):
        print(v, k)
        for s in samples.get(k, [])[:3]:
            print("    ", s)

# Rami
page = rl.request(rl.BASE + "/login").decode("utf-8", "replace")
rl.request(rl.BASE + "/login/user", {"username": rl.USER, "password": rl.PASSWORD, "Submit": "Sign in", "csrftoken": rl.csrf(page)})
page = rl.request(rl.BASE + "/file").decode("utf-8", "replace")
form = {"sEcho": "1", "iColumns": "5", "sColumns": ",,,,", "iDisplayStart": "0", "iDisplayLength": "100000", "mDataProp_0": "fname", "mDataProp_1": "typeLabel", "mDataProp_2": "size", "mDataProp_3": "ftime", "mDataProp_4": "", "sSearch": "", "bRegex": "false", "iSortingCols": "0", "cd": "/", "csrftoken": rl.csrf(page)}
listing = json.loads(rl.request(rl.BASE + "/file/json/dir", form, {"X-Requested-With": "XMLHttpRequest"}).decode("utf-8", "replace"))
names = [(e.get("fname") or e.get("name")) for e in listing["aaData"]]
for store in ("034", "039"):
    full = [n for n in names if n.lower().startswith("promofull") and f"-{store}-" in n]
    latest = max(full, key=lambda n: rl.stamp(n, store.lstrip("0")))
    stats("rami " + store, to_xml(rl.request(rl.BASE + "/file/d/" + urllib.parse.quote(latest))))

# Shufersal
SB = "https://prices.shufersal.co.il"
for store in ("334", "15"):
    req = urllib.request.Request(f"{SB}/FileObject/UpdateCategory?catID=4&storeId={store}&sort=Time&sortdir=Desc", headers={"User-Agent": "Mozilla/5.0"})
    pg = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    links = [html.unescape(h) for h in re.findall(r"""href=["']([^"']+)["']""", pg) if re.search(r"PromoFull", h)]
    print("shufersal", store, "links", len(links))
    stats("shufersal " + store, to_xml(urllib.request.urlopen(urllib.request.Request(links[0], headers={"User-Agent": "Mozilla/5.0"}), timeout=90).read()))

# City market
page = cm.get(f"{cm.BASE}/?s=029&f=1&t=2").decode("utf-8", "replace")
rows = cm.parse_rows(page)
names = [(re.search(r"PromoFull[\w.\-]+", " ".join(c)), h) for h, c in rows]
names = [(m.group(0), h) for m, h in names if m]
n, h = max(names, key=lambda x: cm.stamp(x[0]))
stats("citymarket " + n, to_xml(cm.get(cm.BASE + h)))
