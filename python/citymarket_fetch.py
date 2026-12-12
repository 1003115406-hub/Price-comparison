"""Temporary diagnostic: inspect the portal's client-side file listing logic."""
import urllib.request
BASE = "https://www.citymarket-shops.co.il"
def fetch(path):
    req = urllib.request.Request(BASE + path, headers={"User-Agent":"Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read().decode("utf-8", "replace")
        print("URL", r.geturl(), "HTTP", r.status, "BYTES", len(data))
        print(data[:16000])
def main():
    fetch("/js/StoreFiles.js")
if __name__ == "__main__":
    main()
