"""Temporary diagnostic for the published file list of City Market branch 067."""
import argparse, html, re, sys, urllib.request
BASE = "https://www.citymarket-shops.co.il"
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True)
    a = ap.parse_args()
    url = f"{BASE}/?s={a.store}"
    req = urllib.request.Request(url, headers={"User-Agent":"Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        page = r.read().decode("utf-8", "replace")
        print("HTTP", r.status, "URL", r.geturl(), "HTML", len(page))
    print("DOWNLOAD LINKS", len(re.findall(r"downloadFile", page, re.I)))
    print("HEADINGS", re.findall(r"<h[1-4][^>]*>.*?</h[1-4]>", page, re.S | re.I))
    rows = re.findall(r"<tr\\b.*?</tr>", page, re.S | re.I)
    for tr in rows[:20]:
        cells = [html.unescape(re.sub(r"<[^>]+>", " ", c)).strip() for c in re.findall(r"<t[dh]\\b.*?</t[dh]>", tr, re.S | re.I)]
        print("ROW", cells)
        m = re.search(r"""href=["']([^"']*downloadFile/[^"']+)["']""", tr, re.I)
        if m: print("HREF", m.group(1))
    sys.exit(2)
if __name__ == "__main__":
    main()
