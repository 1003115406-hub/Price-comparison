"""Downloads the latest full PriceFull file of ONE City Market branch.

Usage: python python/citymarket_fetch.py --store 067
Saves to data/raw/citymarket/<store>/<original file name>.
Exit codes: 0 ok | 1 inner <StoreID> mismatch | 2 no full PriceFull row found.
The portal currently returns no file rows for branch 067; this script fails closed.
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

BASE = "https://www.citymarket-shops.co.il"
UA = "Mozilla/5.0 (personal price-comparison project)"
ROOT = pathlib.Path(__file__).resolve().parent.parent


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as response:
        print("HTTP", response.status, "URL", response.geturl())
        return response.read()


def parse_rows(page):
    rows = []
    for tr in re.findall(r"<tr\\b.*?</tr>", page, re.S | re.I):
        match = re.search(r"""href=["']([^"']*downloadFile/[^"']+)["']""", tr, re.I)
        if not match:
            continue
        cells = [
            html.unescape(re.sub(r"<[^>]+>", " ", cell)).strip()
            for cell in re.findall(r"<t[dh]\\b.*?</t[dh]>", tr, re.S | re.I)
        ]
        rows.append((match.group(1), cells))
    return rows


def file_name(cells):
    for cell in cells:
        match = re.search(r"PriceFull[\\w.\\-]+", cell, re.I)
        if match:
            return match.group(0)
    return None


def stamp(name):
    digits = re.findall(r"\\d+", name)
    return digits[-1] if len(digits[-1]) >= 12 else "".join(digits[-2:])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", required=True, help="Branch number from the portal, e.g. 067")
    args = parser.parse_args()

    url = f"{BASE}/?s={args.store}&f=1&t=1"
    page = get(url).decode("utf-8", "replace")
    rows = parse_rows(page)
    candidates = [(file_name(cells), href) for href, cells in rows if file_name(cells)]

    if not candidates:
        print(
            "No full PriceFull file is currently listed for branch",
            args.store,
            "| rows:", len(rows),
            "| download links:", len(re.findall(r"downloadFile", page, re.I)),
        )
        print("Portal may list the branch in its selector without publishing a price file.")
        sys.exit(2)

    name, href = max(candidates, key=lambda item: stamp(item[0]))
    print("Latest file:", name, "| candidates:", len(candidates))

    time.sleep(1)
    data = get(BASE + href)
    raw = gzip.decompress(data) if data[:2] == b"\\x1f\\x8b" else data
    root = ET.fromstring(raw.decode("utf-8-sig"))
    inner_store = (root.findtext("StoreID") or root.findtext("StoreId") or "").strip()
    items = root.find("Items")
    item_count = len(items) if items is not None else 0
    print(f"Inner StoreID={inner_store} items={item_count}")

    if inner_store.lstrip("0") != args.store.lstrip("0"):
        print(f"STOP: inner StoreID {inner_store} != requested {args.store}; nothing saved.")
        sys.exit(1)

    output_dir = ROOT / "data" / "raw" / "citymarket" / args.store
    output_dir.mkdir(parents=True, exist_ok=True)
    filename = name if name.endswith((".gz", ".xml")) else name + ".gz"
    output_path = output_dir / filename
    output_path.write_bytes(data)
    print("Saved:", output_path)


if __name__ == "__main__":
    main()
