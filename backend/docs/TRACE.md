# Where the data comes from

Checked 2027-01-01. "Was" means commit `8e6c6b2`. "Now" means this branch.

## What could not be seen

The real database, its policies and the source of these server functions were not available: `get-scanner-data`,
`score-events`, `ai-research`, `create-portal-session`, `stripe-webhook`, `admin-api`. The connected Supabase
account holds only an unrelated project, which was not queried. Anything below about the server is inferred from
page code. Run `sql/compat_check.sql` (reads the catalogue only) to settle it.

## Path by page

| Page | Was | Now | Reads |
|---|---|---|---|
| calendar.html, paid | 1465 | 1275 | `get-scanner-data?view=scanner` |
| calendar.html | 1491, 1544, 1578, 1610 | 1303, 1319, 1347, 1375 | `pdufa_events`, `catalyst_events`, `biotech_universe`, `drug_assets` |
| dashboard.html | 1710 | 1359 | `get-scanner-data?view=scanner` |
| catalyst-detail.html | 2055, 2175 | 1463, 1481 | `pdufa_events`, then `get-scanner-data?ticker=` |
| scanner.html | 541, 588 | 483, 530 | `get-scanner-data` |
| compare.html | 349 | 356 | `get-scanner-data?view=scanner` |
| buyout-scanner.html | 191 | 193 | `get-scanner-data?view=scanner`, `biotech_universe` |
| track-record.html | 622, 780–782, 967 | 631, 797–799, 986 | `track_record`, `v_backtest_summary`, `v_backtest_calibration`, `v_backtest_public_rows` |
| index.html | 639, 663, 904, 1589, 1633 | same | `track_record`, `v_backtest_public_rows` |

Source → ingestion → database is unknown. `score-events` is named in page text as the scorer.

## Patch scripts

- **`js/sc-data-fix.js` was loaded by no page.** It had no effect on what visitors saw. Had it been loaded, it would have replaced indications and recalculated any PoA near 75, 77.5 or 78, and wrapped two render functions. A test shows both. Moved to `legacy/`.
- **`js/apply_sc_patches.js`** edits pages in place. On a copy, 4 of 13 patches applied and 9 anchors were missing. It stops partway and leaves a mixed state. Moved to `legacy/`.
- **`js/05_catalyst_detail_innovation_patch.js`** is notes, not a script. Moved to `legacy/`.

No record was judged wrong because its PoA is 75, 77.5 or 78. Those values pass through unchanged.

## What did change displayed values

The same event could show different numbers because pages recalculated them.

| Was | Effect |
|---|---|
| dashboard 455, 518; detail 625 | Sell-the-news score rebuilt from base 50 on one page and 80 on the other, plus a hand-written table |
| dashboard 505; detail 606 | Net edge calculated in the browser |
| dashboard 978; detail 591 | Innovation score rebuilt one way and defaulted to 40 in the other |
| dashboard 639; detail 573 | Indication replaced by drug name |
| dashboard 659 | Specific tickers hidden |
| dashboard 768, 1809, 1816 | Drug name looked up by ticker and date, which can name the wrong drug when two share a day |
| scanner 315–316 | PoA range invented as −10 and +8 |
| compare 223; buyout 199 | Missing PoA treated as 0; missing buyout score as 45 |
| detail 1849 | AI prompt told the model not to hedge and that facts were verified |

All were removed. The hand-written values are kept in `seed/legacy_overrides.json` as proposals that need evidence.

## Access

- Was: the detail page asked for every column for signed-in users who had not paid (2055), and hid them in the page. Now it asks for five public columns.
- The publishable key can still ask the database for paid columns directly. Whether the database refuses is unknown. `proposed/legacy_lockdown.sql` is ready for that.
- Paid status and the admin email list are checked in the browser (`js/config.js` 46–53). That only controls what is drawn.
- The market-data keys left the pages. Calls now go through `backend/functions/market-data`. The old keys must still be replaced: they are in past commits.

## Track record

- The 102-event backtest is a reconstruction. The page's own text said it was "rescored retroactively" and re-run when the logic changes. It is now labelled that way.
- `track_record`: no issue time was found in the page's query or in git. Displayed PoAs on the home page did not change in git between 2026-04-27 and 2026-10-01, but the first commit is later than some decisions. So git cannot show that those were issued beforehand.
- Whether the database recalculated any prediction after a decision is **unknown**. Check 5 and 6 of `compat_check.sql` address it.
- Rows without an issue time before the decision day say "Unverified". No row was changed or removed.
