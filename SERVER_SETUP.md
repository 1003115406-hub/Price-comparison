# Server Automation & Architecture

**Ubuntu = Work Engine · GitHub = Code, Versioning, `data/prices.db` + `docs/data` Storage & GitHub Pages**

Daily price fetching, SQLite database building, data validation, and static JSON export all run on the Ubuntu server (Israeli IP) so Israeli retail portals work reliably and GitHub Actions usage stays near zero.

## Directory Layout (on Ubuntu server)
- `~/services/price-comparison/repo/` — Git clone of this repository using SSH alias `github-price` (`~/.ssh/config` -> `~/.ssh/price_comparison_deploy`, GitHub Deploy Key with Read/Write access).
- `~/services/price-comparison/run.sh` — Daily runner:
  ```bash
  #!/usr/bin/env bash
  set -euo pipefail
  exec 9>/tmp/price-comparison-run.lock
  flock -n 9 || exit 0

  cd ~/services/price-comparison/repo
  git pull --rebase --autostash
  python3 python/ubuntu_pipeline.py --retries 3

  git add -A data/raw data/prices.db.gz docs/data
  if ! git diff --cached --quiet; then
    git commit -m "data: daily prices, db and pages export ($(date -u +%F))"
    git push origin main
  fi
  ```
- `~/services/price-comparison/logs/fetch.log` — Combined stdout/stderr log of all scheduled runs.

## What `python/ubuntu_pipeline.py` Does
1. **Fetch (`smart_fetch.py`)**: Skips branches already fetched today (`YYYYMMDD`), fetches only missing/updated portals, and prunes old `PriceFull` files keeping the newest 3 per branch.
2. **Fingerprint Check (`build_fingerprint.py`)**: Skips rebuilding if inputs haven't changed and both `data/prices.db` and `docs/data/stores.json` already exist (override with `--force`).
3. **Unit Tests**: Runs `python3 -m unittest discover -s tests -p 'test_*.py'`.
4. **Build & Verify SQLite (`build_db.py`)**: Builds `data/prices.db`, runs `VACUUM` + `PRAGMA integrity_check`, checks store/product/price counts against `data/sources.json`, and checks size against GitHub's 100 MB limit.
5. **Export Static Site Data (`export_static.py`)**: Generates `docs/data/stores.json`, `docs/data/prices/*.json`, `docs/data/ingredients.json`, `docs/data/categories.json`, and `docs/data/quality.json`.
6. **Promotions (`promos.py`)**: Updates public non-club promotions (non-fatal if a portal is temporarily unreachable).
7. **Full Validation**: Verifies every exported JSON row count matches `stores.json` and runs the Node test suite (`tests/*.js`) if `node` is installed.
8. **Fingerprint Stamp**: Writes `docs/data/build_fingerprint.txt` only after all checks pass.

## Schedule (`cron`)
- `15 3 * * *` (03:15 UTC = 05:15 IST winter / 06:15 IDT summer) — primary daily run.
- `15 5 * * *` (05:15 UTC = 07:15 IST winter / 08:15 IDT summer) — backup run (skips branches already fetched today in 0 seconds).

## GitHub Role
- Stores source code, version history, `data/prices.db`, and `docs/data/*.json`.
- Built-in GitHub Pages automatically publishes `docs/` whenever Ubuntu pushes updated `docs/data/`.
- `.github/workflows/refresh-prices.yml` is `workflow_dispatch`-only (manual emergency fallback; zero scheduled or push-triggered GitHub Actions builds).

## Quick Server Diagnostics
- View recent logs: `tail -n 60 ~/services/price-comparison/logs/fetch.log`
- Run full pipeline manually: `~/services/price-comparison/run.sh`
- Rebuild DB & JSON without re-fetching: `cd ~/services/price-comparison/repo && python3 python/ubuntu_pipeline.py --skip-fetch --force`
