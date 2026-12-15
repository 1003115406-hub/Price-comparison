"""Downloads the latest full PriceFull file of ONE Rami Levy branch from the public price portal
(url.publishedprices.co.il, a Cerberus web client).

Usage: python python/ramilevy_fetch.py --store 034
Saves to data/raw/ramilevy/<store>/<original file name>.
Exit codes: 0 ok | 1 inner <StoreID> mismatch | 2 no full PriceFull file found | 3 login/portal failure

The portal's public login is the username below with an empty password (this is the login the
chains publish for the price-transparency law, not a secret). Override with env RAMILEVY_USER / RAMILEVY_PASS.
"""
import argparse
import gzip
import http.cookiejar
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

BASE = "https://url.publishedprices.co.il"
UA = "Mozilla/5.0 (personal price-comparison project)"
USER = os.environ.get("RAMILEVY_USER", "RamiLevi")
PASSWORD = os.environ.get("RAMILEVY_PASS", "")
ROOT = pathlib.Path(__file__).resolve().parent.parent

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def request(url, data=None, headers=None):
    hdr = {"User-Agent": UA}
    hdr.update(headers or {})
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, headers=hdr)
    with opener.open(req, timeout=90) as resp:
        print("HTTP", resp.status, resp.geturl())
        return resp.read()


def csrf(page):
    for tag in re.findall(r"<(?:meta|input)[^>]*csrftoken[^>]*>", page, re.I):
        m = re.search(r"""(?:content|value)=["']([^"']*)["']""", tag)
        if m:
            return m.group(1)
    return ""


def stamp(name, store):
    tail = re.split(r"-0*%s-" % re.escape(store), name, maxsplit=1)[-1]
    return re.sub(r"\D", "", tail)[:12]


def fail(code, msg):
    print(msg)
    sys.exit(code)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", required=True, help="Branch number in the portal, e.g. 034")
    parser.add_argument("--user", default=USER, help="Portal username (default: RamiLevi)")
    parser.add_argument("--chain-dir", default="ramilevy", help="Subdirectory under data/raw/ (default: ramilevy)")
    args = parser.parse_args()
    store = args.store.lstrip("0")

    try:
        page = request(BASE + "/login").decode("utf-8", "replace")
        token = csrf(page)
        request(BASE + "/login/user", {"username": args.user, "password": PASSWORD if args.user == USER else "", "Submit": "Sign in", "csrftoken": token})
        page = request(BASE + "/file").decode("utf-8", "replace")
        token = csrf(page)
        form = {
            "sEcho": "1", "iColumns": "5", "sColumns": ",,,,", "iDisplayStart": "0", "iDisplayLength": "100000",
            "mDataProp_0": "fname", "mDataProp_1": "typeLabel", "mDataProp_2": "size", "mDataProp_3": "ftime",
            "mDataProp_4": "", "sSearch": "", "bRegex": "false", "iSortingCols": "0", "cd": "/", "csrftoken": token,
        }
        raw = request(BASE + "/file/json/dir", form, {"X-Requested-With": "XMLHttpRequest"}).decode("utf-8", "replace")
        listing = json.loads(raw)
    except (urllib.error.URLError, ValueError) as exc:
        fail(3, f"Portal login/listing failed: {exc!r}")

    names = []
    for entry in listing.get("aaData", []):
        name = entry.get("fname") or entry.get("name") if isinstance(entry, dict) else str(entry)
        if name:
            names.append(name)
    print("Files listed:", len(names))
    if not names:
        fail(3, "Portal returned no files (login probably failed). First 300 chars: " + raw[:300])

    candidates = [n for n in names if n.lower().startswith("pricefull") and re.search(r"-0*%s-\d{8}" % re.escape(store), n)]
    if not candidates:
        fail(2, f"No full PriceFull file is currently listed for branch {args.store}")
    name = max(candidates, key=lambda n: stamp(n, store))
    print("Latest file:", name, "| candidates:", len(candidates))

    time.sleep(1)
    data = request(BASE + "/file/d/" + urllib.parse.quote(name))
    xml_bytes = data
    if xml_bytes[:4] == b"PK\x03\x04":  # some portal downloads (e.g. 039) are ZIP archives named .gz
        import io
        import zipfile
        with zipfile.ZipFile(io.BytesIO(xml_bytes)) as z:
            members = [n for n in z.namelist() if not n.endswith("/")]
            xml_bytes = z.read(members[0])
    if xml_bytes[:2] == b"\x1f\x8b":
        xml_bytes = gzip.decompress(xml_bytes)
    root = ET.fromstring(xml_bytes)  # bytes: honors the encoding declared in the XML header
    inner = (root.findtext("StoreID") or root.findtext("StoreId") or "").strip()
    items = root.find("Items")
    print(f"Inner StoreID={inner} items={len(items) if items is not None else 0}")
    if inner.lstrip("0") != store:
        fail(1, f"STOP: inner StoreID {inner} != requested {args.store}; nothing saved.")

    out = ROOT / "data" / "raw" / args.chain_dir / args.store
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_bytes(data)
    print("Saved:", out / name)


if __name__ == "__main__":
    main()
