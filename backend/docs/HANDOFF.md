# Handoff, 2027-01-01

## State

Page repairs, migrations, ten source adapters, source verification, a market-data function, review and change pages, macro pages, research code and a local demo
are built and tested locally. Nothing was deployed, migrated, bought, sent or published.

Tests: `backend/tests/run.sh /path/to/SC`. Counts are in DELIVERY.md. The browser suite runs twice: with open tables, and with the lockdown applied.

## Blocked here

| Check | Needs |
|---|---|
| Real schema, policies and server function source | Admin access to the site's Supabase project, or the output of `compat_check.sql` |
| Whether predictions changed after decisions | `score-events` source, `v_backtest_*` definitions, backups |
| Live Supabase sign-in and Stripe test mode | Test project and test keys. Only local stand-ins were tested. |
| EIA, FRED and SEC live runs | Two keys and a contact address |
| A US consumer prices, jobs and payrolls run | The shared address here had used its daily BLS limit. The parser was tested on a saved reply. |
| Copies of the three SEC exhibits | A contact address, or copies saved by hand |
| Support mailbox | A test email. The domain accepts mail; the mailbox itself is unconfirmed. |
| Live prices through `market-data` | New Polygon and Finnhub keys, and a deployment |
| Scheduler and alerts | Somewhere to run them |

## What visitors will notice

- Signed-in users who have not paid no longer see scores on the detail page or live prices on the calendar.
- Form 483 flags are hidden until a reviewer adds a source. Stored scores may already include them; only the scorer can undo that.
- Placeholders and scraped page text in place of a drug name now say "Drug not identified".
- Some values say "Unavailable" where a guess was shown. Some concentration and CRL scores disappear for that reason.
- The CRL page shows no 0–100 recovery score. It says "Insufficient data" until a tested model is released.
- Approved dates replace stored ones, with the old date beside them.
- "Takeout" estimates, invented PoA ranges, hidden tickers and per-company position sizes are gone. The general size guide and the options structures stay, as education.
- The detail page has stored score components and scenarios instead of convexity and price targets.
- The track record shows when each call was issued, and the backtest is labelled reconstructed.

## Next work

| # | Task | Done when |
|---|---|---|
| 1 | Roll out in the order in OPERATIONS.md | Step 7 passes for all five kinds of account |
| 2 | Fix the importer that writes page text into `drug` | `no_drug_name` in the coverage table is 0 |
| 3 | Review the queue | Every row is checked, disputed or rejected |
| 4 | Recompute scores that used an unsourced Form 483 or a wrong indication | New scores carry a model version |
| 5 | Audit a private export | `DATA_QUALITY.md` has real counts with denominators |
| 6 | Store `issued_at` with every new prediction | New `track_record` rows show "Before decision" |
| 7 | Build the watchlist and crosswalk from real issuers | Ticker changes and partners resolve for a past date |
| 8 | Record dated runway, repairs and FDA meetings for CRL companies | Enough letters have them to test their effect |
| 9 | Connect a language model to `extraction_candidate` | Invented quotes are refused; nothing is public before approval |
| 10 | Run the four new EIA series live | Units match with a real key |
| 11 | Check that FDA's list of letters is complete for 2024 to mid-2025 | The `list of letters` gate can be decided |
| 12 | Schedule the USD/CAD forward test and the monthly recovery test | Forecasts stored before outcomes; result reported either way |
| 13 | Check the stock moves quoted on public pages | Each has a price source and a time window |

## Decisions made

- The repository stays public for now; the owner will make it private. Push only after both provider keys are replaced. No merge yet.
- GRCE runway approved as management guidance. Form 483 wording approved because the FDA letter names it.
- No weight is set by hand for any deficiency type.
- Customer pages use the support address.
