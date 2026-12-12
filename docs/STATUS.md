# Project status — 12 December 2026

## Scope
The comparison is limited to exactly two branches in Petah Tikva:
- Carrefour City, Hafetz Haim, Herzl 28 — branch 407.
- City Market, Herzl 39 — portal selector value 067.

## Carrefour City — branch 407
The user selected branch 407 on Carrefour's website and explicitly confirmed that the uploaded price file should be treated as the file for that selected branch.

The uploaded file is a valid gzip PriceFull XML with 8,536 items. Its inner XML reports StoreID=117 and BikoretNo=3, while the uploaded official store registry lists branch 407 at Herzl 28, Petah Tikva (ZIP 4943519) with BikoretNo=6. Per the user's source-selection confirmation, the file is assigned to comparison branch 407 using an explicit override. This is a user-confirmed source mapping, not an internal XML identity match.

The importer supports this override: `--store-id 407` assigns the file to branch 407 and prints a warning when the inner StoreID differs. The raw file must be placed at `data/raw/carrefour/407/` for the GitHub Actions build to ingest it.

## City Market — branch 029 (Ein Ganim 65)
Herzl 39 (portal value 067) publishes no price files on citymarket-shops.co.il (0 rows, checked 12 Dec 2026 and the 6 prior days). Other Petah Tikva branches (052, 054, 055) also list no files. By user decision (12 Dec 2026) the comparison uses the only Petah Tikva City Market branch that publishes: Ein Ganim 65, portal value 029. The inner StoreID of its PriceFull file is 029 (verified; 31,607 items).

## Pages and data pipeline
The Pages frontend is `docs/index.html`. It loads `data/stores.json` and then only the price file of each selected store (`data/prices/<chain>-<store>.json`); ingredients are a separate file (`docs/data/ingredients.json`, the only data file kept in git).

Price data is not committed. The `refresh-and-publish-site` workflow downloads the price files, builds the SQLite database, exports one JSON file per store, and publishes the result straight to GitHub Pages (Settings -> Pages -> Source: GitHub Actions). Missing source files are skipped by the database builder; the build stops with a clear error if no store has usable price data, and then the previously published site stays online.

Stores are configured in `data/sources.json`; adding a store needs no code or workflow change (see `AGENTS.md`).

## Current limitations
- The Carrefour file is user-assigned to branch 407 despite its internal XML StoreID=117; the discrepancy is retained in project metadata.
- City Market Herzl 39 (067) publishes no files; the comparison uses Ein Ganim (029) instead.
- The site can display one available store while the other has no prices; a meaningful cross-store comparison requires both branches' price files.
