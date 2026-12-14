"""Downloads the latest PriceFull (or PromoFull) file of ONE Netiv HaChesed branch from app.netiv-hesed.com."""
import argparse, pathlib, re, sys, urllib.error, urllib.parse, urllib.request

BASE_URL = "https://app.netiv-hesed.com"
UA = "Mozilla/5.0 (personal price-comparison project)"
ROOT = pathlib.Path(__file__).resolve().parent.parent


def fetch_latest(store: str, file_type: str = "PriceFull"):
    q = urllib.parse.urlencode({"StoreNumber": store.zfill(3), "FileType": file_type})
    html = urllib.request.urlopen(urllib.request.Request(f"{BASE_URL}/?{q}", headers={"User-Agent": UA}), timeout=30).read().decode("utf-8")
    links = re.findall(r'href="(/Prices/Download\?fileName=([^"]+))"', html)
    if not links:
        return None, None
    rel_url, name = max(links, key=lambda x: x[1])
    data = urllib.request.urlopen(urllib.request.Request(BASE_URL + rel_url, headers={"User-Agent": UA, "Referer": BASE_URL + "/"}), timeout=60).read()
    return name, data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--store", required=True)
    parser.add_argument("--type", default="PriceFull", choices=["PriceFull", "PromoFull"])
    args = parser.parse_args()
    try:
        name, data = fetch_latest(args.store, args.type)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"Network error fetching Netiv HaChesed {args.store}: {exc}")
        sys.exit(3)
    if not name or not data:
        print(f"No {args.type} file found for Netiv HaChesed branch {args.store}")
        sys.exit(2)
    out = ROOT / "data" / "raw" / "netiv-hachesed" / args.store
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_bytes(data)
    print("Saved:", out / name)


if __name__ == "__main__":
    main()
