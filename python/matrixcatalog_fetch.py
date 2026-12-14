"""Downloads the latest full PriceFull (or PromoFull) file of ONE LaibCatalog / MatrixCatalog branch.

Portals: https://laibcatalog.co.il/ (formerly matrixcatalog.co.il).
Default chain: Mahsanei HaShuk (7290661400001).
Usage: python python/matrixcatalog_fetch.py --store 263
Saves to data/raw/<chain_dir>/<store>/<original file name>.
Exit codes: 0 ok | 1 inner <StoreID> mismatch | 2 no file found | 3 portal/network error.
"""
import argparse
import gzip
import html
import json
import http.cookiejar
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

PORTAL_BASES = [
    "https://laibcatalog.co.il",
    "http://matrixcatalog.co.il",
]
UA = "Mozilla/5.0 (personal price-comparison project)"
ROOT = pathlib.Path(__file__).resolve().parent.parent


def build_opener():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def fetch_page(opener, url, data=None, referer=None, origin=None):
    headers = {"User-Agent": UA}
    if referer:
        headers["Referer"] = referer
    if origin:
        headers["Origin"] = origin
    encoded = None
    if data is not None:
        encoded = urllib.parse.urlencode(data).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=encoded, headers=headers)
    with opener.open(req, timeout=60) as resp:
        return resp.read(), resp.geturl()


def _attr(tag_html, name):
    m = re.search(rf'\b{name}\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', tag_html, re.I)
    if not m:
        return ""
    return html.unescape(next(g for g in m.groups() if g is not None))


def extract_form(page):
    """Extracts inputs, selects, and submit buttons from an ASP.NET WebForms page."""
    fields = {}
    submits = {}
    for m in re.finditer(r"<input\b[^>]*>", page, re.I):
        tag = m.group(0)
        name = _attr(tag, "name")
        if not name:
            continue
        itype = _attr(tag, "type").lower() or "text"
        val = _attr(tag, "value")
        iid = _attr(tag, "id")
        if itype in ("submit", "button", "image"):
            submits[iid or name] = (name, val)
        elif itype in ("checkbox", "radio"):
            if re.search(r"\bchecked\b", tag, re.I):
                fields[name] = val or "on"
        else:
            fields[name] = val

    selects = {}
    for m in re.finditer(r"(<select\b[^>]*>)(.*?)</select>", page, re.I | re.S):
        open_tag, body = m.group(1), m.group(2)
        name = _attr(open_tag, "name")
        sid = _attr(open_tag, "id")
        onchange = _attr(open_tag, "onchange")
        options = []
        default_val = ""
        for om in re.finditer(r"<option\b([^>]*)>(.*?)</option>", body, re.I | re.S):
            oval = _attr(om.group(1), "value")
            otext = html.unescape(re.sub(r"<[^>]+>", " ", om.group(2))).strip()
            options.append((oval, otext))
            if re.search(r"\bselected\b", om.group(1), re.I):
                default_val = oval
        if not default_val and options:
            default_val = options[0][0]
        if name:
            fields[name] = default_val
        selects[sid or name] = {
            "name": name,
            "id": sid,
            "onchange": onchange,
            "options": options,
            "default": default_val,
        }
    return fields, selects, submits


def pick_option(options, needles):
    for needle in needles:
        n = needle.strip().lower()
        if not n:
            continue
        for val, text in options:
            if val.strip().lower() == n or n in val.strip().lower() or n in text.lower():
                return val
    return None


def find_select(selects, id_hint, name_hint):
    for key, info in selects.items():
        if id_hint.lower() in (info["id"] or "").lower() or name_hint.lower() in (info["name"] or "").lower():
            return info
    return None


def stamp(name):
    m = re.search(r"-(\d{12,14})(?:-\d+)?(?:\.xml)?(?:\.gz)?$", name, re.I)
    if m:
        return m.group(1)
    digits = re.findall(r"\d+", name)
    return digits[-1] if digits else ""


def find_file_links(page, base_url, file_type, chain_id, store):
    short_store = store.lstrip("0") or "0"
    ftype_re = re.compile(re.escape(file_type), re.I)
    store_re = re.compile(rf"-0*{re.escape(short_store)}(?:-|\.)")
    candidates = []
    seen = set()

    for raw_href in re.findall(r"""href\s*=\s*["']([^"']+)["']""", page, re.I):
        href = html.unescape(raw_href).replace("\\", "/")
        filename = href.split("?")[0].rstrip("/").split("/")[-1]
        if not ftype_re.search(filename):
            continue
        if chain_id and chain_id not in filename:
            continue
        if not store_re.search(filename):
            continue
        abs_url = urllib.parse.urljoin(base_url, href)
        if abs_url not in seen:
            seen.add(abs_url)
            candidates.append((filename, abs_url))

    # Also match plain filenames in JSON/text listings (e.g. laibcatalog /webapi/<chain_id>/)
    raw_pat = rf"({re.escape(file_type)}[^\"'<>\s/\\]*{re.escape(chain_id)}[^\"'<>\s/\\]*\.(?:xml\.gz|gz|xml))"
    for filename in re.findall(raw_pat, page, re.I):
        if not store_re.search(filename):
            continue
        abs_url = f"https://laibcatalog.co.il/webapi/{chain_id}/{filename}"
        if abs_url not in seen:
            seen.add(abs_url)
            candidates.append((filename, abs_url))

    return candidates


def _try_webforms(opener, portal_url, base_origin, store, chain_id, chain_name, file_type):
    raw, final_url = fetch_page(opener, portal_url)
    page = raw.decode("utf-8", "replace")
    cands = find_file_links(page, final_url, file_type, chain_id, store)
    if cands:
        return cands, final_url

    fields, selects, submits = extract_form(page)
    if not fields and not selects:
        return [], final_url

    def _do_postback(target):
        postback = dict(fields)
        postback["__EVENTTARGET"] = target
        postback["__EVENTARGUMENT"] = ""
        r_raw, r_url = fetch_page(opener, final_url, data=postback, referer=final_url, origin=base_origin)
        return r_raw.decode("utf-8", "replace"), r_url

    chain_sel = find_select(selects, "chain", "chain")
    if chain_sel:
        chosen_chain = pick_option(chain_sel["options"], [chain_id, chain_name])
        if chosen_chain is not None:
            fields[chain_sel["name"]] = chosen_chain
            if "__doPostBack" in chain_sel.get("onchange", ""):
                page, final_url = _do_postback(chain_sel["name"])
                fields, selects, submits = extract_form(page)
                chain_sel = find_select(selects, "chain", "chain")
                if chain_sel:
                    fields[chain_sel["name"]] = chosen_chain

    sub_sel = find_select(selects, "subChain", "subChain")
    if sub_sel and sub_sel.get("default"):
        fields[sub_sel["name"]] = sub_sel["default"]

    branch_sel = find_select(selects, "branch", "branch")
    if branch_sel:
        short = store.lstrip("0") or "0"
        chosen_branch = pick_option(branch_sel["options"], [store.zfill(3), short, store])
        if chosen_branch is not None:
            fields[branch_sel["name"]] = chosen_branch
            if "__doPostBack" in branch_sel.get("onchange", ""):
                page, final_url = _do_postback(branch_sel["name"])
                fields, selects, submits = extract_form(page)
                branch_sel = find_select(selects, "branch", "branch")
                if branch_sel:
                    fields[branch_sel["name"]] = chosen_branch

    ftype_sel = find_select(selects, "fileType", "fileType")
    if ftype_sel:
        ftype_needles = (
            [file_type, "pricefull", "מחירים מלא"]
            if file_type.lower() == "pricefull"
            else [file_type, "promofull", "מבצעים מלא"]
        )
        chosen_ftype = pick_option(ftype_sel["options"], ftype_needles)
        if chosen_ftype is not None:
            fields[ftype_sel["name"]] = chosen_ftype

    # IMPORTANT: Pick MainContent_btnSearch (not header ctl00$btnSearchList!)
    search_btn = None
    for key, (bname, bval) in submits.items():
        if "maincontent" in key.lower() or "maincontent" in bname.lower():
            if "search" in key.lower() or "search" in bname.lower():
                search_btn = (bname, bval)
                break
    if not search_btn:
        for key, (bname, bval) in submits.items():
            if key.lower().endswith("btnsearch") or bname.lower().endswith("$btnsearch"):
                search_btn = (bname, bval)
                break
    if not search_btn and submits:
        search_btn = next(iter(submits.values()))

    post_data = dict(fields)
    if search_btn:
        post_data[search_btn[0]] = search_btn[1] or "חפש"

    res_raw, res_url = fetch_page(opener, final_url, data=post_data, referer=final_url, origin=base_origin)
    results_page = res_raw.decode("utf-8", "replace")
    links = find_file_links(results_page, res_url, file_type, chain_id, store)
    if not links:
        # Also match onclick/JS download calls or filenames anywhere in result HTML
        short_store = store.lstrip("0") or "0"
        store_re = re.compile(rf"-0*{re.escape(short_store)}(?:-|\.)")
        raw_pat = rf'''({re.escape(file_type)}[^"'<>\s/\\]*\.(?:xml\.gz|gz|xml))'''
        for fname in re.findall(raw_pat, results_page, re.I):
            if store_re.search(fname):
                links.append((fname, f"https://laibcatalog.co.il/webapi/{chain_id}/{fname}"))
    return links, res_url


def _try_webapi(opener, chain_id, store, file_type):
    api_url = f"https://laibcatalog.co.il/webapi/api/getfiles?edi={urllib.parse.quote(chain_id)}"
    referer = "https://laibcatalog.co.il/mshuk/index.html"
    raw, _ = fetch_page(opener, api_url, referer=referer, origin="https://laibcatalog.co.il")
    items = json.loads(raw.decode("utf-8", "replace"))
    if not isinstance(items, list):
        return [], referer
    short_store = store.lstrip("0") or "0"
    ftype_low = file_type.lower()
    store_re = re.compile(rf"-0*{re.escape(short_store)}(?:-|\.)")
    cands = []
    for item in items:
        if not isinstance(item, dict):
            continue
        fname = (item.get("fileName") or "").strip()
        if not fname:
            continue
        # Match exact PriceFull / PromoFull (not Price/Promo partial files)
        if not fname.lower().startswith(ftype_low):
            continue
        branch_num = str(item.get("branchNumber") or "").strip().lstrip("0") or "0"
        if branch_num != short_store and not store_re.search(fname):
            continue
        dl_url = f"https://laibcatalog.co.il/webapi/{urllib.parse.quote(chain_id)}/{urllib.parse.quote(fname)}"
        cands.append((fname, dl_url))
    return cands, referer


def fetch_latest(store, chain_id="7290661400001", chain_name="מחסני השוק", file_type="PriceFull"):
    opener = build_opener()
    last_err = None

    # Primary: JSON API used by https://laibcatalog.co.il/mshuk/index.html
    try:
        candidates, referer_url = _try_webapi(opener, chain_id, store, file_type)
        if candidates:
            name, url = max(candidates, key=lambda c: stamp(c[0]))
            print(f"Latest file (laibcatalog webapi): {name} | candidates: {len(candidates)}")
            data, _ = fetch_page(opener, url, referer=referer_url)
            return name, data
        print(f"No matching {file_type} links in laibcatalog webapi for branch {store}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        print(f"laibcatalog webapi failed: {exc}")
        last_err = exc

    # Fallback: legacy ASP.NET WebForms portal
    endpoints = [
        ("https://laibcatalog.co.il/NBCompetitionRegulations.aspx", "https://laibcatalog.co.il"),
        ("https://laibcatalog.co.il/", "https://laibcatalog.co.il"),
    ]
    for portal_url, base_origin in endpoints:
        try:
            candidates, referer_url = _try_webforms(
                opener, portal_url, base_origin, store, chain_id, chain_name, file_type
            )
            if candidates:
                name, url = max(candidates, key=lambda c: stamp(c[0]))
                print(f"Latest file ({portal_url}): {name} | candidates: {len(candidates)}")
                time.sleep(1)
                data, _ = fetch_page(opener, url, referer=referer_url)
                return name, data
            print(f"No matching {file_type} links at {portal_url}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"Endpoint {portal_url} failed: {exc}")
            last_err = exc
    if last_err is not None:
        raise last_err
    return None, None


def verify_store_id(data, expected_store):
    raw = gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data
    root = ET.fromstring(raw.decode("utf-8-sig"))
    inner = (root.findtext("StoreID") or root.findtext("StoreId") or "").strip()
    items = root.find("Items")
    print(f"Inner StoreID={inner} items={len(items) if items is not None else 0}")
    return inner.lstrip("0") == expected_store.lstrip("0"), inner


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", required=True, help="Branch number in the portal, e.g. 263")
    parser.add_argument("--chain-id", default="7290661400001", help="13-digit ChainID (default: 7290661400001)")
    parser.add_argument("--chain-name", default="מחסני השוק", help="Fallback chain display name in dropdown")
    parser.add_argument("--chain-dir", default="mahsanei-hashuk", help="Subdirectory under data/raw/")
    parser.add_argument("--type", default="PriceFull", choices=["PriceFull", "PromoFull"], help="File type to fetch")
    args = parser.parse_args()

    try:
        name, data = fetch_latest(args.store, chain_id=args.chain_id, chain_name=args.chain_name, file_type=args.type)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"Portal/network error fetching {args.type} for branch {args.store}: {exc}")
        sys.exit(3)

    if not name or not data:
        print(f"No {args.type} file is currently listed for branch {args.store} (chain {args.chain_id})")
        sys.exit(2)

    if args.type == "PriceFull":
        ok, inner = verify_store_id(data, args.store)
        if not ok:
            print(f"STOP: inner StoreID {inner} != requested {args.store}; nothing saved.")
            sys.exit(1)

    out = ROOT / "data" / "raw" / args.chain_dir / args.store
    out.mkdir(parents=True, exist_ok=True)
    filename = name if name.endswith((".gz", ".xml")) else name + ".gz"
    (out / filename).write_bytes(data)
    print("Saved:", out / filename)


if __name__ == "__main__":
    main()
