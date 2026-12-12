"""Downloads the latest PriceFull file of every source in data/sources.json that has a "fetch" type.

fetch types:  citymarket | shufersal  (portal downloaders)   manual  (you upload the file to data/raw/<chain>/<store>/)
Usage:  python python/fetch_all.py [--only chain/store_id ...] [--pause 2]
A failed download does not stop the others. Exit code 1 if at least one download failed.
"""
import argparse, json, pathlib, subprocess, sys, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = {"citymarket": "citymarket_fetch.py", "shufersal": "shufersal_fetch.py"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=[], help="limit to chain/store_id, e.g. shufersal/334")
    ap.add_argument("--pause", type=float, default=2.0, help="seconds between portal requests")
    a = ap.parse_args()

    sources = json.loads((ROOT / "data" / "sources.json").read_text(encoding="utf-8"))
    todo = [s for s in sources if SCRIPTS.get(s.get("fetch", "manual"))
            and (not a.only or f'{s["chain"]}/{s["store_id"]}' in a.only)]
    failed = []
    for i, s in enumerate(todo):
        tag = f'{s["chain"]}/{s["store_id"]}'
        print(f"::group::fetch {tag} ({i + 1}/{len(todo)})", flush=True)
        try:
            r = subprocess.run([sys.executable, str(ROOT / "python" / SCRIPTS[s["fetch"]]), "--store", s["store_id"]],
                               timeout=300)
            ok = r.returncode == 0
        except subprocess.TimeoutExpired:
            ok = False
        print("::endgroup::", flush=True)
        if not ok:
            failed.append(tag)
            print(f"::warning::download failed for {tag}", flush=True)
        if i < len(todo) - 1:
            time.sleep(a.pause)
    print(f"fetched {len(todo) - len(failed)}/{len(todo)} stores", "| FAILED: " + ", ".join(failed) if failed else "")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
