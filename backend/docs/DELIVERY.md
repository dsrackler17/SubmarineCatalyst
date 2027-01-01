# Delivery record, 2027-01-01

## Commands and results

| Command | Result |
|---|---|
| `backend/tests/run.sh /path/to/SC` | pass, 200 checks |
| – worker (`unittest tests.test_sources tests.test_biotech tests.test_research`) | 59 pass |
| – database (`unittest tests.test_db`), throwaway Postgres 16 | 24 pass |
| – contract (`node --test backend/tests/contract.test.cjs`) | 17 pass |
| – browser (`node backend/tests/browser.cjs`), desktop and 390 px mobile | 96 pass |
| – kit `test.py`, `test.mjs` | 4 pass, and "Normalization PASS" |
| Kit `01_stage.sql`, `test.sql` in a separate local database | pass |
| Kit `00_audit.sql` and `sql/compat_check.sql` on the fixture | ran, no error |
| `python3 -m sc.jobs run all --dry-run` | 4 public sources read; EIA, FRED, SEC reported disabled |
| `python3 -m sc.research.run /path/to/SC/data/sample` | ran; kit results reproduced |
| Hosting copy step, rehearsed with tar | `backend/` and config files absent from the output |

**Not run:** real Supabase schema, sign-in and functions; Stripe test mode; the GitHub Pages workflow; Cloudflare's reading of
`.assetsignore`; live EIA, FRED and SEC; a private export. Local stand-ins replaced sign-in, checkout and `get-scanner-data`.

## Where the brief's cases are tested

| Case | Suite |
|---|---|
| Real zero, missing, invalid values | contract, database, browser |
| Conflicting dates, quarter-only guidance | worker, database, browser |
| Amended filings, supplements, resubmissions | worker, database |
| Ticker reuse, partners, territories | database |
| Holiday release weeks, FX direction, negative WTI | worker, contract, browser |
| Duplicate jobs, provider outage, budgets, schema drift | worker, database |
| Entitlement: signed out, unpaid, expired, paid, admin | database, browser |
| Late revisions; old snapshots and issued forecasts unchanged | database |
| Future data leaking into forecasts | worker |

## Files changed

```
A	.assetsignore
M	.github/workflows/static.yml
M	.gitignore
A	admin-review.html
A	backend/README.md
A	backend/demo/__init__.py
A	backend/demo/db.sh
A	backend/demo/demo.sh
A	backend/demo/seed.py
A	backend/demo/server.mjs
A	backend/demo/supabase-stub.js
A	backend/docs/CONTRACT.md
A	backend/docs/DATA_QUALITY.md
A	backend/docs/HANDOFF.md
A	backend/docs/OPERATIONS.md
A	backend/docs/RESEARCH.md
A	backend/docs/SCHEMA.md
A	backend/docs/TRACE.md
R100	js/05_catalyst_detail_innovation_patch.js	backend/legacy/05_catalyst_detail_innovation_patch.js
R100	js/apply_sc_patches.js	backend/legacy/apply_sc_patches.js
R100	js/sc-data-fix.js	backend/legacy/sc-data-fix.js
A	backend/migrations/001_sc_lab_core.sql
A	backend/migrations/002_identity.sql
A	backend/migrations/003_operations.sql
A	backend/migrations/004_api.sql
A	backend/proposed/legacy_lockdown.sql
A	backend/sc/__init__.py
A	backend/sc/adapters.py
A	backend/sc/audit.py
A	backend/sc/biotech.py
A	backend/sc/calendars.py
A	backend/sc/feeds.py
A	backend/sc/http.py
A	backend/sc/jobs.py
A	backend/sc/research/__init__.py
A	backend/sc/research/models.py
A	backend/sc/research/protocol.py
A	backend/sc/research/run.py
A	backend/sc/store.py
A	backend/seed/legacy_overrides.json
A	backend/sql/compat_check.sql
A	backend/sql/disable.sql
A	backend/sql/enable.sql
A	backend/sql/fixture_schema.sql
A	backend/tests/__init__.py
A	backend/tests/browser.cjs
A	backend/tests/contract.test.cjs
A	backend/tests/run.sh
A	backend/tests/test_biotech.py
A	backend/tests/test_db.py
A	backend/tests/test_research.py
A	backend/tests/test_sources.py
M	buyout-scanner.html
M	calendar.html
M	catalyst-detail.html
A	changes.html
A	commodity.html
M	compare.html
M	crl-recovery.html
A	css/sc-new.css
A	currency.html
M	dashboard.html
M	insider-conviction.html
A	js/admin-review.js
A	js/changes.js
A	js/macro-data.js
A	js/macro.js
A	js/sc-contract.js
A	js/sc-flags.js
A	js/sc-page.js
A	macro.html
M	options.html
M	pipeline-concentration.html
M	scanner.html
M	signup.html
M	track-record.html
A	backend/docs/DELIVERY.md
```
