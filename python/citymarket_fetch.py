"""Downloads the latest valid full PriceFull file of ONE City Market branch.

Usage: python python/citymarket_fetch.py --store 067
Saves to data/raw/citymarket/<store>/<original file name>.
Exit codes: 0 ok | 1 inner <StoreID> mismatch or corrupt/empty prices | 2 no full PriceFull row found.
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
    for tr in re.findall(r"<tr\b.*?</tr>", page, re.S | re.I):
        match = re.search(r"""href=["']([^"']*downloadFile/[^"']+)["']""", tr, re.I)
        if not match:
            continue
        cells = [
            html.unescape(re.sub(r"<[^>]+>", " ", cell)).strip()
            for cell in re.findall(r"<t[dh]\b.*?</t[dh]>", tr, re.S | re.I)
        ]
        rows.append((match.group(1), cells))
    return rows


def file_name(cells):
    for cell in cells:
        match = re.search(r"PriceFull[\w.-]+", cell, re.I)
        if match:
            return match.group(0)
    return None


def stamp(name):
    digits = re.findall(r"\d+", name)
    return digits[-1] if len(digits[-1]) >= 12 else "".join(digits[-2:])


def count_priced(items):
    if items is None:
        return 0
    priced = 0
    for it in items:
        p = (it.findtext("ItemPrice") or "").strip()
        if not p:
            continue
        try:
            if float(p) > 0:
                priced += 1
        except ValueError:
            pass
    return priced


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
        print("The portal may list the branch in its selector without publishing a price file.")
        sys.exit(2)

    candidates.sort(key=lambda item: stamp(item[0]), reverse=True)
    print("Latest file:", candidates[0][0], "| candidates:", len(candidates))

    for name, href in candidates:
        time.sleep(1)
        data = get(BASE + href)
        raw = gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
        root = ET.fromstring(raw.decode("utf-8-sig"))
        inner_store = (root.findtext("StoreID") or root.findtext("StoreId") or "").strip()
        items = root.find("Items")
        item_count = len(items) if items is not None else 0
        priced_count = count_priced(items)
        print(f"Candidate {name}: Inner StoreID={inner_store} items={item_count} priced={priced_count}")

        if inner_store.lstrip("0") != args.store.lstrip("0"):
            print(f"SKIP {name}: inner StoreID {inner_store} != requested {args.store}")
            continue
        if priced_count < 1000 or (item_count > 0 and priced_count < item_count * 0.25):
            print(f"SKIP {name}: too few priced items ({priced_count}/{item_count})")
            continue

        output_dir = ROOT / "data" / "raw" / "citymarket" / args.store
        output_dir.mkdir(parents=True, exist_ok=True)
        filename = name if name.endswith((".gz", ".xml")) else name + ".gz"
        output_path = output_dir / filename
        output_path.write_bytes(data)
        print("Saved:", output_path)
        return

    print("STOP: no valid City Market PriceFull candidate passed validation; nothing saved.")
    sys.exit(1)


if __name__ == "__main__":
    main()
