"""Fingerprint of everything the static build reads (build_db.py + export_static.py + catalog + categories).

If the fingerprint equals the one stored by the previous successful build (docs/data/build_fingerprint.txt),
nothing the build depends on has changed, so the workflow skips build_db.py and export_static.py entirely.

Run:   python python/build_fingerprint.py [--force]
Output (GITHUB_OUTPUT when available): changed=true|false  and  fingerprint=<sha256>
The stored fingerprint is written by the workflow only after the whole job succeeded, so a failed
build is retried on the next run instead of being skipped.
"""
import argparse
import datetime
import hashlib
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_db  # noqa: E402  (reuses build_db.latest so the choice of "newest file" is identical)

ROOT = build_db.ROOT
STORED = ROOT / "docs" / "data" / "build_fingerprint.txt"

# Files outside python/ that change the build output (or the PHP check).
CONFIG_FILES = [
    "data/sources.json",              # which branches, names, addresses
    "data/store_geo.json",            # coordinates (export_static)
    "data/ingredients.src.json",      # ingredients (catalog.publish)
    "data/category_overrides.json",   # categories (categories.build)
    "schema.sql",                     # DB schema (load_portal_file)
    "php/search.php",                 # checked against the DB in CI
]


def _feed_file(h: "hashlib._Hash", label: str, path: pathlib.Path) -> None:
    h.update(label.encode("utf-8") + b"\0")
    if not path.is_file():
        h.update(b"<missing>\0")
        return
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    h.update(b"\0")


def compute() -> str:
    h = hashlib.sha256()

    for rel in CONFIG_FILES:
        _feed_file(h, rel, ROOT / rel)

    # All scripts (any code change may change the output). Names are part of the hash.
    for p in sorted((ROOT / "python").glob("*.py")):
        _feed_file(h, f"python/{p.name}", p)

    # The raw file build_db.py would load for every branch (content, not just name/size:
    # a portal can re-publish a corrected file under the same name).
    import json
    sources = json.loads((ROOT / "data" / "sources.json").read_text(encoding="utf-8"))
    for s in sources:
        f = build_db.latest(s)
        label = f"raw:{s['chain']}/{s['store_id']}"
        if f:
            _feed_file(h, f"{label}:{pathlib.Path(f).name}", pathlib.Path(f))
        else:
            h.update(f"{label}:<none>\0".encode("utf-8"))

    # quality.json ages ("price file is N days old") depend on today's date, so at most one
    # rebuild per UTC day is needed even if no file changed.
    h.update(datetime.datetime.now(datetime.timezone.utc).date().isoformat().encode("utf-8"))
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="always report changed=true")
    args = ap.parse_args()

    force = args.force or os.environ.get("FORCE_REBUILD", "").lower() in ("1", "true", "yes")
    current = compute()
    stored = STORED.read_text(encoding="utf-8").strip() if STORED.is_file() else ""
    changed = force or current != stored

    reason = "forced" if force else ("no stored fingerprint" if not stored else ("inputs changed" if changed else "inputs unchanged"))
    print(f"fingerprint: {current}")
    print(f"stored:      {stored or '-'}")
    print(f"changed={str(changed).lower()} ({reason})")

    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"changed={str(changed).lower()}\nfingerprint={current}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
