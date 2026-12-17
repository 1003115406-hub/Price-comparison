"""Smart Ubuntu worker pipeline for Price-comparison.

Runs the full heavy workload on the Ubuntu server:
1. Fetch latest raw XML/GZ price files concurrently from Israeli retail portals (smart_fetch.py)
2. Check build fingerprint + presence of data/prices.db(.gz) & docs/data/stores.json
3. Run Python unit tests (tests/test_*.py)
4. Build & compact data/prices.db (build_db.py + VACUUM + PRAGMA integrity_check)
5. Export static JSONs, ingredients, categories & quality report (export_static.py)
6. Update public promotions for all supported branches (promos.py, skipping already-updated today)
7. Validate exported JSONs & run Node UI/logic checks (if node is installed)
8. Save docs/data/build_fingerprint.txt only after all checks pass

GitHub then only stores code, data/prices.db.gz, docs/data/*.json, and serves GitHub Pages.
"""
import argparse
import datetime
import gzip
import json
import pathlib
import shutil
import sqlite3
import subprocess
import sys
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
PY = sys.executable
DB_PATH = ROOT / "data" / "prices.db"
DB_GZ_PATH = ROOT / "data" / "prices.db.gz"
SOURCES_PATH = ROOT / "data" / "sources.json"
STORES_JSON = ROOT / "docs" / "data" / "stores.json"
PROMOS_DIR = ROOT / "docs" / "data" / "promos"
FINGERPRINT_TXT = ROOT / "docs" / "data" / "build_fingerprint.txt"
DISABLED_STORES = set()


def run_step(name: str, cmd: list[str], check: bool = True) -> int:
    print(f"\n==> [{name}] {' '.join(cmd)}", flush=True)
    res = subprocess.run(cmd, cwd=str(ROOT))
    if check and res.returncode != 0:
        raise RuntimeError(f"Step '{name}' failed with exit code {res.returncode}")
    return res.returncode


def promos_up_to_date() -> bool:
    if not STORES_JSON.is_file():
        return False
    today = datetime.datetime.now(ZoneInfo("Asia/Jerusalem")).date().isoformat()
    stores = json.loads(STORES_JSON.read_text(encoding="utf-8")).get("stores", [])
    for s in stores:
        sid = s.get("id") or f"{s['chain']}-{s['store_id']}"
        if sid in DISABLED_STORES:
            continue
        pf = PROMOS_DIR / f"{sid}.json"
        if not pf.is_file():
            return False
        try:
            if json.loads(pf.read_text(encoding="utf-8")).get("today") != today:
                return False
        except Exception:
            return False
    return True


def verify_db() -> None:
    assert DB_PATH.exists(), f"{DB_PATH} was not created"
    conn = sqlite3.connect(DB_PATH)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        assert integrity == "ok", f"SQLite integrity_check failed: {integrity}"
        conn.execute("VACUUM")
        stores = conn.execute("SELECT chain, store_id FROM stores").fetchall()
        products = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        prices = conn.execute("SELECT COUNT(*) FROM prices").fetchone()[0]
    finally:
        conn.close()

    allowed = {
        (s["chain"], str(s["store_id"]))
        for s in json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    }
    actual = {(r[0], str(r[1])) for r in stores}
    assert actual, "No stores loaded into data/prices.db"
    assert actual <= allowed, f"Unexpected stores in DB: {actual - allowed}"
    assert products > 0 and prices > 0, "No usable products/prices loaded"

    size_mb = DB_PATH.stat().st_size / (1024 * 1024)
    with open(DB_PATH, "rb") as f_in, gzip.open(DB_GZ_PATH, "wb", compresslevel=6) as f_out:
        shutil.copyfileobj(f_in, f_out)
    gz_mb = DB_GZ_PATH.stat().st_size / (1024 * 1024)
    print(f"DB verified: {len(actual)} stores, {products:,} products, {prices:,} prices ({size_mb:.2f} MB raw, {gz_mb:.2f} MB gzipped)")
    if gz_mb > 95:
        raise RuntimeError(f"data/prices.db.gz is {gz_mb:.1f} MB, dangerously close to GitHub's 100 MB limit")


def verify_pages_data() -> None:
    meta = json.loads(STORES_JSON.read_text(encoding="utf-8"))
    stores = meta.get("stores", [])
    assert stores, "Pages export has no stores"
    allowed_ids = {str(s["store_id"]) for s in json.loads(SOURCES_PATH.read_text(encoding="utf-8"))}
    ids = {str(s["store_id"]) for s in stores}
    assert ids <= allowed_ids, f"Unexpected store IDs in Pages data: {ids - allowed_ids}"

    total = 0
    for s in stores:
        p = ROOT / "docs" / "data" / s["file"]
        assert p.exists(), f"Missing exported price file: {p}"
        rows = json.loads(p.read_text(encoding="utf-8"))["rows"]
        assert rows, f"Empty exported price file: {s['file']}"
        assert len(rows) == s["item_count"], f"{s['file']}: {len(rows)} rows != item_count {s['item_count']}"
        total += len(rows)

    for req in ("ingredients.json", "categories.json"):
        assert (ROOT / "docs" / "data" / req).exists(), f"Missing docs/data/{req}"
    print(f"Pages data verified: {len(stores)} stores, {total:,} prices")


def run_node_tests(allow_skip: bool = False) -> None:
    node = shutil.which("node")
    if not node:
        if allow_skip:
            print("\n==> [node-tests] SKIPPED (--allow-skip-node)")
            return
        raise RuntimeError("node is not installed; refusing to silently skip UI/logic checks")
    checks = [
        [node, "tests/page_harness.js", "docs/index.html", "docs", "/tmp/page-harness.json"],
        [node, "tests/store_ui_check.js", "docs/index.html", "docs"],
        [node, "tests/store_picker_check.js", "docs/index.html", "docs"],
        [node, "tests/categories_check.js", "docs/index.html", "docs"],
        [node, "tests/promos_check.js", "docs/index.html", "docs"],
        [node, "tests/similar_check.js", "docs/index.html", "docs"],
    ]
    for cmd in checks:
        run_step(pathlib.Path(cmd[1]).name, cmd)


def main() -> int:
    ap = argparse.ArgumentParser(description="Smart Ubuntu pipeline: fetch -> DB -> validate -> export -> test")
    ap.add_argument("--skip-fetch", action="store_true", help="Skip smart_fetch.py and build from existing data/raw")
    ap.add_argument("--skip-promos", action="store_true", help="Skip promos.py")
    ap.add_argument("--force", action="store_true", help="Force full DB rebuild & export even if fingerprint matches")
    ap.add_argument("--retries", type=int, default=3, help="Retries for smart_fetch.py")
    ap.add_argument("--workers", type=int, default=6, help="Max concurrent portal downloads")
    args = ap.parse_args()

    if not args.skip_fetch:
        run_step("smart_fetch", [PY, "python/smart_fetch.py", "--retries", str(args.retries), "--workers", str(args.workers)])

    sys.path.insert(0, str(ROOT / "python"))
    import build_fingerprint  # noqa: E402

    current_fp = build_fingerprint.compute()
    stored_fp = FINGERPRINT_TXT.read_text(encoding="utf-8").strip() if FINGERPRINT_TXT.is_file() else ""
    needs_build = args.force or (current_fp != stored_fp) or (not DB_PATH.is_file()) or (not DB_GZ_PATH.is_file()) or (not STORES_JSON.is_file())

    if not needs_build:
        if not args.skip_promos and not promos_up_to_date():
            rc = run_step("promos", [PY, "python/promos.py", "--workers", str(args.workers)], check=False)
            if rc != 0:
                print("WARNING: promos.py exited non-zero; continuing", file=sys.stderr)
            verify_pages_data()
        else:
            print(f"\nNo input changes detected (fingerprint {current_fp[:12]}...) and DB + JSONs + promos exist. Skipping rebuild.")
        return 0

    run_step("unit-tests", [PY, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"])
    run_step("build_db", [PY, "python/build_db.py"])
    verify_db()
    run_step("export_static", [PY, "python/export_static.py"])
    if (ROOT / "python" / "build_seo.py").is_file():
        rc = run_step("build_seo", [PY, "python/build_seo.py"], check=False)
        if rc != 0:
            print("WARNING: build_seo.py exited non-zero; continuing", file=sys.stderr)

    if not args.skip_promos:
        rc = run_step("promos", [PY, "python/promos.py", "--workers", str(args.workers)], check=False)
        if rc != 0:
            print("WARNING: promos.py exited non-zero; continuing with price publish", file=sys.stderr)

    verify_pages_data()
    run_node_tests()

    FINGERPRINT_TXT.parent.mkdir(parents=True, exist_ok=True)
    FINGERPRINT_TXT.write_text(current_fp + "\n", encoding="utf-8")
    print(f"\nPipeline succeeded! Recorded fingerprint {current_fp[:12]}...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
