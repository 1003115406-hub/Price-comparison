# Server Automation & Architecture

Daily price fetching runs on an Ubuntu server (Israeli IP) so Israeli retail portals that block foreign IPs or require local access succeed reliably.

## Directory Layout (on server)
- `~/services/price-comparison/repo/` — Git clone of this repository using SSH alias `github-price` (`~/.ssh/config` -> `~/.ssh/price_comparison_deploy`, GitHub Deploy Key with Read/Write access; works identically for both public and private repos).
- `~/services/price-comparison/run.sh` — Daily runner:
  1. Acquires a non-blocking lock (`/tmp/price-comparison-run.lock` via `flock -n`) so overlapping runs never collide.
  2. Pulls latest code (`git pull --rebase --autostash`).
  3. Runs `python3 python/smart_fetch.py --retries 3` (which skips any branch that already has a valid file for today, fetches only missing branches, and prunes old `PriceFull` files keeping the newest 3 per branch).
  4. Stages `git add -A data/raw`, commits, and pushes to `main` only when files were added or pruned.
- `~/services/price-comparison/logs/fetch.log` — Combined stdout/stderr log of all scheduled runs.

## Schedule (`cron`)
- `15 3 * * *` (03:15 UTC = 05:15 IST winter / 06:15 IDT summer) — primary daily fetch before 07:00 Israel time.
- `15 5 * * *` (05:15 UTC = 07:15 IST winter / 08:15 IDT summer) — backup fetch; skips branches already fetched today in 0 seconds and retries only missing ones.

## Smart Fetch, Retention & Quality Guards
- **Per-branch skip (`python/smart_fetch.py`)**: Checks `data/raw/<chain>/<store>/` for a non-empty (`> 1024` bytes) file matching today's `YYYYMMDD`. Existing branches are skipped immediately without hitting portals (pass `--force` to override).
- **Automatic retention (`--keep 3`)**: After fetching, `smart_fetch.py` keeps only the newest 3 `PriceFull` files per branch directory and deletes older ones so `data/raw/` stays lean as more branches are added (pass `--keep 0` to disable).
- **Data-quality gate (`python/export_static.py`)**: Blocks GitHub Pages publish if a store's valid item count drops sharply (e.g., if a portal publishes a file with empty `<ItemPrice/>` tags). To recover from a bad file, delete that single corrupt file from `data/raw/<chain>/<store>/` and push; `build_db.py` automatically falls back to the previous valid file.

## Fetcher Status & Known Portal Quirks (`python/smart_fetch.py`)
- **Working automatically from server (10/11 branches)**:
  - `citymarket_fetch.py` (`029`) — validates `Inner StoreID` and rejects candidates with `< 1000` or `< 25%` priced items (`ItemPrice > 0`), falling back to older valid candidates if needed.
  - `shufersal_fetch.py` (`334`, `15`, `22`, `300`)
  - `ramilevy_fetch.py` (`034`, `039`, and `freshmarket` `022`)
  - `carrefour_fetch.py` (`407`) — parses `const path` and `const files` from `https://prices.carrefour.co.il/` HTML; matches filename `-407-` (do not reject on inner XML `StoreID=117`).
  - `netivhachesed_fetch.py` (`042`) — fetches from `https://app.netiv-hesed.com/?StoreNumber=042&FileType=PriceFull` using `GET` (server returns `405` on `HEAD`).
- **Currently failing (1/11, `required=False`)**:
  - `matrixcatalog_fetch.py` (`mahsanei-hashuk-263`) — `laibcatalog.co.il/webapi/7290661400001/` returns `403 Forbidden` and `matrixcatalog.co.il` fails DNS; needs portal/API investigation if required later.

## GitHub Actions & Adding New Branches
- Pushing `data/raw/**` triggers `.github/workflows/citymarket.yml`. On `push` events, the workflow skips `smart_fetch.py` (`if: github.event_name != 'push'`) and runs `build_db.py`, `export_static.py`, tests, and GitHub Pages publish.
- A backup `schedule` trigger remains in `.github/workflows/citymarket.yml` (where `smart_fetch.py` also skips branches already pushed for today).
- **Adding new branches**: Add the branch to `data/sources.json`, `JOBS` in `python/smart_fetch.py` (with its `raw_subdir`), and the allowlist in `.github/workflows/citymarket.yml`, then commit to `main`. The server picks up changes automatically on its next `git pull --rebase`.
- **Private repo note**: SSH Deploy Key continues working unchanged if the repo is made private. If GitHub Pages is unavailable on a private free repo, serve `docs/` directly from the Ubuntu server.

## Quick Server Diagnostics
- View recent logs: `tail -n 60 ~/services/price-comparison/logs/fetch.log`
- Test runner manually: `~/services/price-comparison/run.sh`
- Test fetchers directly (skipping today's existing): `cd ~/services/price-comparison/repo && python3 python/smart_fetch.py --retries 2`
- Force re-fetch all branches: `cd ~/services/price-comparison/repo && python3 python/smart_fetch.py --force --retries 2`
