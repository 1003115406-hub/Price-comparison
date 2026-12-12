"""Downloads one City Market branch's latest full PriceFull file."""
import argparse, gzip, html, pathlib, re, sys, time, urllib.request
import xml.etree.ElementTree as ET

BASE = "https://www.citymarket-shops.co.il"
UA = "Mozilla/5.0 (personal price-comparison project)"
ROOT = pathlib.Path(__file__).resolve().parent.parent

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        print("HTTP", r.status, "URL", r.geturl())
        return r.read()

def parse_rows(page):
    rows = []
    for tr in re.findall(r"<tr\\b.*?</tr>", page, re.S | re.I):
        m = re.search(r"""href=["']([^"']*downloadFile/[^"']+)["']""", tr, re.I)
        if m:
            cells = [html.unescape(re.sub(r"<[^>]+>", " ", c)).strip()
                     for c in re.findall(r"<t[dh]\\b.*?</t[dh]>", tr, re.S | re.I)]
            rows.append((m.group(1), cells))
    return rows

def file_name(cells):
    for c in cells:
        m = re.search(r"PriceFull[\\w.\\-]+", c, re.I)
        if m:
            return m.group(0)
    return None

def stamp(name):
    g = re.findall(r"\\d+", name)
    return g[-1] if len(g[-1]) >= 12 else "".join(g[-2:])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True)
    a = ap.parse_args()
    url = f"{BASE}/?p=1&s={a.store}&f=1&t=1"
    page = get(url).decode("utf-8", "replace")
    rows = parse_rows(page)
    cands = [(file_name(c), h) for h, c in rows if file_name(c)]
    if not cands:
        print("No PriceFull row found. Rows seen:", len(rows))
        print("HTML length:", len(page), "downloadFile occurrences:", len(re.findall(r"downloadFile", page, re.I)))
        opts = re.findall(r'<option[^>]*value=["\']([^"\']*)["\'][^>]*>(.*?)</option>', page, re.S | re.I)
        print("HERZL OPTIONS:", [(v, re.sub(r"<[^>]+>", "", t).strip()) for v,t in opts if "הרצל" in html.unescape(t) or v.lstrip("0") == a.store.lstrip("0")])
        print("TABLE/RESULT TEXT:", re.findall(r"<h[1-4][^>]*>.*?</h[1-4]>", page, re.S | re.I))
        sys.exit(2)
    name, href = max(cands, key=lambda x: stamp(x[0]))
    print("latest:", name, "of", len(cands), "candidates")
    time.sleep(1)
    data = get(BASE + href)
    raw = gzip.decompress(data) if data[:2] == b"\\x1f\\x8b" else data
    root = ET.fromstring(raw.decode("utf-8-sig"))
    inner = (root.findtext("StoreID") or root.findtext("StoreId") or "").strip()
    n = len(root.find("Items")) if root.find("Items") is not None else 0
    print(f"inner StoreID={inner} items={n}")
    if inner.lstrip("0") != a.store.lstrip("0"):
        print(f"STOP: inner StoreID {inner} != requested {a.store}; nothing saved.")
        sys.exit(1)
    out = ROOT / "data" / "raw" / "citymarket" / a.store
    out.mkdir(parents=True, exist_ok=True)
    fname = name if name.endswith((".gz", ".xml")) else name + ".gz"
    (out / fname).write_bytes(data)
    print("saved", out / fname)

if __name__ == "__main__":
    main()
