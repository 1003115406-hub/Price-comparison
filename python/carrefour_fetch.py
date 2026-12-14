"""Downloads the latest PriceFull (or PromoFull) file of ONE Carrefour branch from prices.carrefour.co.il."""
import argparse, json, pathlib, re, sys, urllib.error, urllib.request

PORTAL_URL = "https://prices.carrefour.co.il/"
UA = "Mozilla/5.0 (personal price-comparison project)"
ROOT = pathlib.Path(__file__).resolve().parent.parent


def fetch_latest(store: str, file_type: str = "PriceFull"):
    html = urllib.request.urlopen(urllib.request.Request(PORTAL_URL, headers={"User-Agent": UA}), timeout=30).read().decode("utf-8")
    m_path = re.search(r"const path\s*=\s*'([^']+)'", html)
    m_files = re.search(r"const files\s*=\s*(\[.*?\]);", html)
    if not m_path or not m_files:
        return None, None
    path = m_path.group(1)
    files = json.loads(m_files.group(1))
    store_tag = f"-{store.zfill(3)}-"
    hits = [f for f in files if f["name"].startswith(file_type) and store_tag in f["name"]]
    if not hits:
        return None, None
    name = max(hits, key=lambda f: f["name"])["name"]
    url = f"{PORTAL_URL}{path}/{name}"
    data = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Referer": PORTAL_URL}), timeout=60).read()
    return name, data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", required=True)
    parser.add_argument("--type", default="PriceFull", choices=["PriceFull", "PromoFull"])
    args = parser.parse_args()
    try:
        name, data = fetch_latest(args.store, args.type)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"Network error fetching Carrefour {args.store}: {exc}")
        sys.exit(3)
    if not name or not data:
        print(f"No {args.type} file found for Carrefour branch {args.store}")
        sys.exit(2)
    out = ROOT / "data" / "raw" / "carrefour" / args.store
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_bytes(data)
    print("Saved:", out / name)


if __name__ == "__main__":
    main()
