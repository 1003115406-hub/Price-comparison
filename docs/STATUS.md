# Project status — 12 December 2026

## Scope
The comparison is limited to exactly two branches in Petah Tikva:
- Carrefour City, Hafetz Haim, Herzl 28 — branch 407.
- City Market, Herzl 39 — portal selector value 067.

## Carrefour City — branch 407
The user selected branch 407 on Carrefour's website and explicitly confirmed that the uploaded price file should be treated as the file for that selected branch.

The uploaded file is a valid gzip PriceFull XML with 8,536 items. Its inner XML reports StoreID=117 and BikoretNo=3, while the uploaded official store registry lists branch 407 at Herzl 28, Petah Tikva (ZIP 4943519) with BikoretNo=6. Per the user's source-selection confirmation, the file is assigned to comparison branch 407 using an explicit override. This is a user-confirmed source mapping, not an internal XML identity match.

The importer supports this override: `--store-id 407` assigns the file to branch 407 and prints a warning when the inner StoreID differs. The raw file must be placed at `data/raw/carrefour/407/` for the GitHub Actions build to ingest it.

## City Market — branch 067
The target branch appears in the official City Market price-transparency portal's store selector as the Herzl 39, Petah Tikva branch.

Live requests from GitHub Actions returned HTTP 200 but no price rows or download links for branch 067. The workflow must not substitute another branch. If no file is available, this branch remains without prices.

## Pages and data pipeline
The Pages frontend is `docs/index.html` and reads `docs/data.json`. Updating the SQLite database alone does not update the website; the pipeline must export a fresh `docs/data.json` and commit it to the Pages source branch.

The build is configured to ingest only Carrefour 407 and City Market 067. Missing source files are skipped by the database builder; the build must stop with a clear error if neither target branch has usable price data. A successful refresh exports the static JSON and pushes it to `main`, which triggers the repository's Pages deployment.

## Current limitations
- The Carrefour file is user-assigned to branch 407 despite its internal XML StoreID=117; the discrepancy is retained in project metadata.
- City Market branch 067 has no downloadable full PriceFull file in the latest cloud check.
- The uploaded Carrefour file is available in this conversation but has not yet been committed to the repository's raw-data directory. Until it is added there, GitHub Actions cannot use it.
- The site can display one available store while the other has no prices; a meaningful cross-store comparison requires both branches' price files.
