"""Lists branches from a Cerberus price portal (url.publishedprices.co.il)
and marks which ones currently have a live PriceFull file.

Usage:
  python3 python/list_cerberus_stores.py --user RamiLevi --out /tmp/ramilevy_stores.json
  python3 python/list_cerberus_stores.py --user osherad
"""
import argparse
import gzip
import io
import json
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

import ramilevy_fetch as rf


def _tag(el):
    return el.tag.split("}")[-1].lower()


def _txt(el, key):
    key = key.lower()
    for child in el:
        if _tag(child) == key:
            return (child.text or "").strip()
    return ""


def _decode_xml(raw: bytes) -> bytes:
    if raw[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            return zf.read(zf.namelist()[0])
    if raw[:2] == b"\x1f\x8b":
        return gzip.decompress(raw)
    return raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--user", default="RamiLevi", help="Portal username (e.g. RamiLevi, osherad, freshmarket)")
    ap.add_argument("--out", default="", help="Optional path to write JSON output")
    ap.add_argument("--all", action="store_true", help="Print stores even without a live PriceFull file")
    args = ap.parse_args()

    page = rf.request(rf.BASE + "/login").decode("utf-8", "replace")
    rf.request(
        rf.BASE + "/login/user",
        {"username": args.user, "password": "", "Submit": "Sign in", "csrftoken": rf.csrf(page)},
    )
    page = rf.request(rf.BASE + "/file").decode("utf-8", "replace")
    form = {
        "sEcho": "1", "iColumns": "5", "sColumns": ",,,,", "iDisplayStart": "0", "iDisplayLength": "100000",
        "mDataProp_0": "fname", "mDataProp_1": "typeLabel", "mDataProp_2": "size", "mDataProp_3": "ftime",
        "mDataProp_4": "", "sSearch": "", "bRegex": "false", "iSortingCols": "0", "cd": "/", "csrftoken": rf.csrf(page),
    }
    listing = json.loads(
        rf.request(rf.BASE + "/file/json/dir", form, {"X-Requested-With": "XMLHttpRequest"}).decode("utf-8", "replace")
    )
    names = [e.get("fname") or e.get("name") for e in listing.get("aaData", []) if isinstance(e, dict)]
    pf_ids = set()
    for n in names:
        if n and n.lower().startswith("pricefull"):
            m = re.search(r"-(\d{1,4})-\d{8}", n)
            if m:
                pf_ids.add(m.group(1).lstrip("0") or "0")

    stores_files = sorted(n for n in names if n and n.lower().startswith("stores"))
    if not stores_files:
        print(f"No Stores* file listed for user {args.user}", file=sys.stderr)
        sys.exit(2)

    raw = _decode_xml(rf.request(rf.BASE + "/file/d/" + urllib.parse.quote(stores_files[-1])))
    root = ET.fromstring(raw)

    rows = []
    for el in root.iter():
        if _tag(el) == "store":
            sid = _txt(el, "StoreId")
            if not sid:
                continue
            sid_norm = sid.lstrip("0") or "0"
            rows.append({
                "store_id": sid.zfill(3),
                "name": _txt(el, "StoreName"),
                "city": _txt(el, "City"),
                "address": _txt(el, "Address"),
                "has_pricefull": sid_norm in pf_ids,
            })

    rows.sort(key=lambda r: int(r["store_id"]))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)

    shown = rows if args.all else [r for r in rows if r["has_pricefull"]]
    print(f"Stores file: {stores_files[-1]} | total={len(rows)} | live_pricefull={sum(r['has_pricefull'] for r in rows)}")
    for r in shown:
        flag = "LIVE" if r["has_pricefull"] else "NONE"
        print(f"{r['store_id']} | {flag} | {r['name']} | {r['city']} | {r['address']}")


if __name__ == "__main__":
    main()
