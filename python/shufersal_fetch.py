"""Downloads the latest full PriceFull file of ONE Shufersal branch from the public price portal.

Usage: python python/shufersal_fetch.py --store 334
Saves to data/raw/shufersal/<store>/<original file name>.
Exit codes: 0 ok | 1 inner <StoreID> mismatch | 2 no full PriceFull row found for the branch.
"""
import argparse
import gzip
import html
import pathlib
import re
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

BASE = "https://prices.shufersal.co.il"
UA = "Mozilla/5.0 (personal price-comparison project)"
ROOT = pathlib.Path(__file__).resolve().parent.parent


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as response:
        print("HTTP", response.status)
        return response.read()


def stamp(name):
    m = re.search(r"-(\d{8})-(\d{6})", name)
    return (m[1] + m[2]) if m else ""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", required=True, help="Branch number in the portal, e.g. 334")
    args = parser.parse_args()
    store = args.store.lstrip("0")

    # catID=2 is the "PricesFull" category of the portal
    page = get(f"{BASE}/FileObject/UpdateCategory?catID=2&storeId={store}&sort=Time&sortdir=Desc").decode("utf-8", "replace")
    candidates = []
    for href in re.findall(r"""href=["']([^"']+)["']""", page):
        href = html.unescape(href)
        m = re.search(r"/(PriceFull[^/?]*?-0*%s-\d{8}-\d{6}\.gz)" % re.escape(store), href)
        if m:
            candidates.append((m[1], href))
    if not candidates:
        print("No full PriceFull file is currently listed for branch", args.store)
        sys.exit(2)

    name, href = max(candidates, key=lambda c: stamp(c[0]))
    print("Latest file:", name, "| candidates:", len(candidates))

    time.sleep(1)
    data = get(href)  # signed link, short-lived: download right away
    raw = gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
    root = ET.fromstring(raw.decode("utf-8-sig"))
    inner = (root.findtext("StoreID") or root.findtext("StoreId") or "").strip()
    items = root.find("Items")
    print(f"Inner StoreID={inner} items={len(items) if items is not None else 0}")
    if inner.lstrip("0") != store:
        print(f"STOP: inner StoreID {inner} != requested {args.store}; nothing saved.")
        sys.exit(1)

    out = ROOT / "data" / "raw" / "shufersal" / args.store
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_bytes(data)
    print("Saved:", out / name)


if __name__ == "__main__":
    main()
