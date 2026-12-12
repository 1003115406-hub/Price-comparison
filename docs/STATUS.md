# Project status — 12 December 2026

## Scope
The comparison is limited to two branches in Petah Tikva:
- Carrefour City, Hafetz Haim, Herzl 28 — candidate branch ID 407.
- City Market, Herzl 39 — portal selector value 067.

## City Market — branch 067
The branch appears in the official City Market price-transparency portal's store selector as:
"כ.פ.ד בינ"ו אחזקות בע"מ, הרצל 39 פתח תקווה".

However, live requests from GitHub Actions to the portal returned HTTP 200 but the page content stated "לא נמצאו תוצאות" for all of:
- `/?s=067`
- `/?s=067&f=1&t=1`
- `/?s=067&f=0&t=1`

No `downloadFile` links or price rows were returned. Therefore, branch 067 is identifiable, but no price file was available from the portal during these checks. The workflow must fail closed and must not attempt to build a database for this branch until a real PriceFull file appears.

The portal's client-side script `/js/StoreFiles.js` confirms that the search filters are `s` (store), `d` (date), `t` (file type), and `f` (full/partial). The branch option alone is not evidence that a price file exists.

## Carrefour — branch 407
The portal's store list identified the Carrefour City Hafetz Haim branch at Herzl 28 as candidate ID 407. A previously uploaded PriceFull file named with branch 407 contained inner XML `<StoreID>117</StoreID>`, so its prices are not verified as belonging to this branch. Do not load them as verified Carrefour 407 prices until the source file is reconciled.

## Current limitations
- The public City Market portal currently exposes no price file for branch 067 in the tested listing.
- Carrefour's portal is blocked from the GitHub Actions cloud region; an Israeli network or manually supplied file is still needed.
- No legal review of the City Market portal's terms of use has been completed. Public availability of the price files is not itself legal advice.

## Next step
Recheck the exact City Market branch 067 for a full PriceFull file. In parallel, obtain and verify a genuine Carrefour 407 file from an Israeli network. Only then build the two-store SQLite database and validate PHP search results.
