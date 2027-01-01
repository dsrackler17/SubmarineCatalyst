# Handoff, 2027-01-01

## State

Page repairs, migrations, seven source adapters, review and change pages, macro pages, research code and a local demo
are built and tested locally. Nothing was deployed, migrated, bought, sent or published.

Tests: `backend/tests/run.sh /path/to/SC`. Expect worker 59, database 24, contract 17, browser 96, and the kit's own tests.

## Blocked here

| Check | Needs |
|---|---|
| Real schema, policies and server function source | Read access to the site's Supabase project, or the output of `compat_check.sql` |
| Real data quality counts | A private export |
| Whether predictions changed after decisions | `score-events` source, `v_backtest_*` definitions, backups |
| Live Supabase sign-in and Stripe test mode | Test project and test keys. Only local stand-ins were tested. |
| EIA, FRED and SEC live runs | Two keys and a contact address |
| Scheduler and alerts | Somewhere to run them |

## What visitors will notice

- Signed-in users who have not paid no longer see scores on the detail page.
- Some values now say "Unavailable" where a guess was shown. Some concentration and CRL scores disappear for that reason.
- "Takeout" estimates, invented PoA ranges, hidden tickers and per-company position sizes are gone.
- The detail page has stored score components and scenarios instead of convexity and price targets.
- The track record shows when each call was issued, and the backtest is labelled reconstructed.

## Next work

| # | Task | Done when |
|---|---|---|
| 1 | Replace the two exposed market-data keys and proxy the calls | Old keys fail; no key in `js/` |
| 2 | Run `compat_check.sql` and adapt | No missing columns; section 7 empty; probability scale confirmed |
| 3 | Audit a private export | `DATA_QUALITY.md` has real counts with denominators |
| 4 | Apply migrations on a branch database | `tests/test_db.py` checks pass there with real sign-in tokens |
| 5 | Lock down paid columns | An unpaid token cannot read `poa` from `pdufa_events` |
| 6 | Source the legacy overrides | Each of 50 indications approved or rejected with a link and location |
| 7 | Store `issued_at` with every new prediction | New `track_record` rows show "Before decision" |
| 8 | Build the watchlist and crosswalk from real issuers | Ticker changes and partners resolve for a past date |
| 9 | Show approved revisions on the old pages | Same date on calendar, dashboard, detail and changes |
| 10 | Connect an extractor to `extraction_candidate` | Invented quotes are refused; nothing is public before approval |
| 11 | Add more EIA series (refinery use, imports, Cushing, products, gas storage) | Units and release times tested for each |
| 12 | Archive official release schedules | Holiday weeks use `official`, not `rule` |
| 13 | Forward-test EWMA for USD/CAD | Forecasts stored before outcomes; result reported either way |
| 14 | Escape database text on `crl-recovery.html` and `pipeline-concentration.html` with `SC_CONTRACT.esc` | A drug name containing `<b>` shows as text |

## Decisions for the owner

- The options page still describes trade structures, and the concentration page still has a general position-size guide. Both predate this work. Keep or remove them?
- One CRL event (GRCE) is typed into `crl-recovery.html` with no source. It now says "Unverified".
