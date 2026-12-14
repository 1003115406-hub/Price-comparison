# Server Automation & Architecture

Daily price fetching runs on an Ubuntu server (Israeli IP) so Israeli retail portals that block foreign IPs or require local access succeed reliably.

## Directory Layout (on server)
- `~/services/price-comparison/repo/` — Git clone of this repository using SSH alias `github-price` (`~/.ssh/config` -> `~/.ssh/price_comparison_deploy`, GitHub Deploy Key with Read/Write access; works identically for both public and private repos).
- `~/services/price-comparison/run.sh` — Daily runner:
  1. Pulls latest code (`git pull --rebase --autostash`).
  2. Counts files matching today's `YYYYMMDD` in `data/raw/`; if `>= 10`, exits immediately without hitting any portal.
  3. Otherwise runs `python3 python/smart_fetch.py --retries 3`.
  4. Commits `data/raw/` and pushes to `main` only when new/changed files exist.
- `~/services/price-comparison/logs/fetch.log` — Combined stdout/stderr log of all scheduled runs.

## Schedule (`cron`)
- `15 3 * * *` (03:15 UTC = 05:15 IST winter / 06:15 IDT summer) — primary daily fetch before 07:00 Israel time.
- `15 5 * * *` (05:15 UTC = 07:15 IST winter / 08:15 IDT summer) — backup fetch; exits in 0 seconds if the primary run already fetched today's files.

## Fetcher Status & Known Portal Quirks (`python/smart_fetch.py`)
- **Working automatically from server (10/11 branches)**:
  - `citymarket_fetch.py` (`029`)
  - `shufersal_fetch.py` (`334`, `15`, `22`, `300`)
  - `ramilevy_fetch.py` (`034`, `039`, and `freshmarket` `022`)
  - `carrefour_fetch.py` (`407`) — parses `const path` and `const files` from `https://prices.carrefour.co.il/` HTML; matches filename `-407-` (do not reject on inner XML `StoreID=117`).
  - `netivhachesed_fetch.py` (`042`) — fetches from `https://app.netiv-hesed.com/?StoreNumber=042&FileType=PriceFull` using `GET` (server returns `405` on `HEAD`).
- **Currently failing (1/11, `required=False`)**:
  - `matrixcatalog_fetch.py` (`mahsanei-hashuk-263`) — `laibcatalog.co.il/webapi/7290661400001/` returns `403 Forbidden` and `matrixcatalog.co.il` fails DNS; needs portal/API investigation if required later.

## GitHub Actions & Future Changes
- Pushing `data/raw/**` triggers `.github/workflows/citymarket.yml`. On `push` events, the workflow skips `smart_fetch.py` (`if: github.event_name != 'push'`) and runs `build_db.py`, `export_static.py`, tests, and GitHub Pages publish.
- A backup `schedule` trigger remains in `.github/workflows/citymarket.yml`.
- **Making code improvements**: Always commit code changes to `main` in GitHub; the server picks them up automatically on its next run via `git pull --rebase`. Never keep untracked custom scripts on the server outside `repo/`.
- **Private repo note**: SSH Deploy Key continues working unchanged if the repo is made private. If GitHub Pages is unavailable on a private free repo, serve `docs/` directly from the Ubuntu server.

## Quick Server Diagnostics
- View recent logs: `tail -n 60 ~/services/price-comparison/logs/fetch.log`
- Test runner manually: `~/services/price-comparison/run.sh`
- Test fetchers directly: `cd ~/services/price-comparison/repo && python3 python/smart_fetch.py --retries 2`
