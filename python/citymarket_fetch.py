"""Downloads the latest PriceFull file of ONE City Market branch from the public
price-transparency portal. Polite: exactly 2 requests (list page + one file).

Usage:  python citymarket_fetch.py --store 067
Saves to data/raw/citymarket/<store>/<original file name>.
Exit codes: 0 ok | 1 inner <StoreID> differs from --store (nothing saved) | 2 no PriceFull row found.
"""
import argparse, gzip, html, pathlib, re, sys, time, urllib.request
import xml.etree.ElementTree as ET

BASE = "https://www.citymarket-shops.co.il"
UA = "Mozilla/5.0 (personal price-comparison project)"
ROOT = pathlib.Path(__file__).resolve().parent.parent

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()

def parse_rows(page):
    """-> [(download_href, [cell texts])] for every table row that has a download link."""
    rows = []
    for tr in re.findall(r"<tr\b.*?</tr>", page, re.S):
        m = re.search(r'href="(/downloadFile/[^"]+)"', tr)
        if not m:
            continue
        cells = [html.unescape(re.sub(r"<[^>]+>", " ", c)).strip()
                 for c in re.findall(r"<t[dh]\b.*?</t[dh]>", tr, re.S)]
        rows.append((m.group(1), cells))
    return rows

def file_name(cells):
    for c in cells:
        m = re.search(r"PriceFull[\w.\-]+", c)
        if m:
            return m.group(0)
    return None

def stamp(name):
    g = re.findall(r"\d+", name)
    return g[-1] if len(g[-1]) >= 12 else "".join(g[-2:])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True, help="branch number as in the portal dropdown, e.g. 067")
    a = ap.parse_args()

    page = get(f"{BASE}/?p=1&s={a.store}&f=1&t=1").decode("utf-8", "replace")
    rows = parse_rows(page)
    cands = [(file_name(c), h) for h, c in rows if file_name(c)]
    if not cands:
        print("No PriceFull row found. Rows seen:", len(rows))
        for h, c in rows[:5]:
            print(" ", h, c)
        sys.exit(2)
    name, href = max(cands, key=lambda x: stamp(x[0]))
    print("latest:", name, "of", len(cands), "candidates")

    time.sleep(1)
    data = get(BASE + href)
    raw = gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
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
