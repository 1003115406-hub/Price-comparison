"""Builds data/prices.db from the raw files listed in data/sources.json.
Run from anywhere:  python python/build_db.py
For each source the newest file matching its glob is loaded (missing files are skipped)."""
import glob, json, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

def latest(s):
    """Newest file by the timestamp in its name; same timestamp -> the fuller file."""
    files = sorted(glob.glob(str(ROOT / s["glob"])), key=lambda f: (
        re.findall(r"-(\d{8})-?(\d{4})", pathlib.Path(f).name)[:1], pathlib.Path(f).stat().st_size))
    return files[-1] if files else None

def main():
    import os
    sources = json.loads((ROOT / "data" / "sources.json").read_text(encoding="utf-8"))
    db = ROOT / "data" / "prices.db"
    tmp_db = db.with_suffix(".db.tmp")
    tmp_db.unlink(missing_ok=True)
    loaded = 0
    try:
        for s in sources:
            f = latest(s)
            if not f:
                print("SKIP (no file yet):", s["glob"]); continue
            subprocess.run([sys.executable, str(ROOT / "python" / "load_portal_file.py"), f,
                            "--chain", s["chain"], "--store-id", s["store_id"], "--name", s["name"],
                            "--address", s["address"], "--city", s["city"], "--db", str(tmp_db)] + (["--keep-names"] if s.get("keep_names") else []) + (["--allow-store-mismatch"] if s.get("allow_store_mismatch") else []), check=True)
            loaded += 1
        if loaded == 0:
            raise RuntimeError("No source files loaded; refusing to replace prices.db")
        os.replace(tmp_db, db)
    except Exception:
        tmp_db.unlink(missing_ok=True)
        raise

if __name__ == "__main__":
    main()
