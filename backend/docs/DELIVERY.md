# Delivery record, 2027-01-01

## Commands and results

| Command | Result |
|---|---|
| `backend/tests/run.sh /path/to/SC` | pass: 407 checks, plus the kit's own |
| – worker (`unittest tests.test_sources tests.test_intake tests.test_biotech tests.test_research tests.test_recovery`) | 86 pass |
| – database (`unittest tests.test_db`), throwaway Postgres 16 | 32 pass |
| – contract (`node --test contract.test.cjs market-data.test.mjs`) | 31 pass |
| – browser, tables as they are today | 128 pass |
| – browser, with `proposed/legacy_lockdown.sql` applied | 130 pass |
| – kit `test.py`, `test.mjs` | 4 pass, and "Normalization PASS" |
| `python3 -m sc.prepublish --history` | no key in the files; two old market-data keys in past commits |
| `python3 -m sc.jobs run openfda_crl --dry-run` | 471 letters read, 5 refused |
| `python3 -m sc.lookup` on the 50 old overrides | see VERIFICATION.md |
| Kit `01_stage.sql`, `test.sql` in a separate local database | pass |
| Kit `00_audit.sql` and `sql/compat_check.sql` on the fixture | ran, no error |
| `python3 -m sc.jobs run all --dry-run` | EIA, FRED, SEC reported disabled. The other public sources were read. BLS stopped at its daily limit. |
| `boc_fx`, `us_treasury`, `cftc_disaggregated` into a throwaway database | 14,958, 12,755 and 2,664 rows in, 0 rejected |
| `python3 -m sc.research.crl_recovery DIR`, then `--store` | 1 of 6 gates pass; 79 forecasts stored, 0 shown |
| `python3 -m sc.research.forward`, twice | one forecast stored, no duplicate |
| `python3 -m sc.research.macro_public` | four tests, no gain |
| `python3 -m sc.research.run /path/to/SC/data/sample` | ran; kit results reproduced |
| Hosting copy step, rehearsed with tar | `backend/` and config files absent from the output |

**Not run:** real Supabase schema, sign-in and functions; Stripe test mode; the GitHub Pages workflow; Cloudflare's reading of
`.assetsignore`; live EIA, FRED and SEC; a completed live BLS run; a private export; `market-data` with real keys. Local stand-ins replaced sign-in, checkout and `get-scanner-data`.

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
| CRL letters read, open cases, small groups, release gates | worker, database, contract |
| An approved date on old pages needs one exact match | database, contract, browser |
| GRCE intake, later updates, Form 483 rule | worker, database, browser |
| Every stored row is queued once; an edit removes its check | database |
| Market data: who may ask, what may be asked, key never returned | contract, browser |
| Markup in stored text shows as text | browser |
| No promised returns or personal advice in page text | contract |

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
A	backend/demo/market.mjs
A	backend/demo/seed.py
A	backend/demo/server.mjs
A	backend/demo/supabase-stub.js
A	backend/docs/CONTRACT.md
A	backend/docs/DATA_QUALITY.md
A	backend/docs/DELIVERY.md
A	backend/docs/HANDOFF.md
A	backend/docs/OPERATIONS.md
A	backend/docs/RESEARCH.md
A	backend/docs/SCHEMA.md
A	backend/docs/TRACE.md
A	backend/docs/VERIFICATION.md
A	backend/functions/market-data/handler.mjs
A	backend/functions/market-data/index.ts
R100	js/05_catalyst_detail_innovation_patch.js	backend/legacy/05_catalyst_detail_innovation_patch.js
R100	js/apply_sc_patches.js	backend/legacy/apply_sc_patches.js
R100	js/sc-data-fix.js	backend/legacy/sc-data-fix.js
A	backend/migrations/001_sc_lab_core.sql
A	backend/migrations/002_identity.sql
A	backend/migrations/003_operations.sql
A	backend/migrations/004_api.sql
A	backend/migrations/005_verification.sql
A	backend/migrations/006_recovery_model.sql
A	backend/proposed/legacy_lockdown.sql
A	backend/sc/__init__.py
A	backend/sc/adapters.py
A	backend/sc/audit.py
A	backend/sc/biotech.py
A	backend/sc/calendars.py
A	backend/sc/feeds.py
A	backend/sc/http.py
A	backend/sc/intake.py
A	backend/sc/jobs.py
A	backend/sc/lookup.py
A	backend/sc/prepublish.py
A	backend/sc/research/__init__.py
A	backend/sc/research/crl_data.py
A	backend/sc/research/crl_recovery.py
A	backend/sc/research/forward.py
A	backend/sc/research/macro_public.py
A	backend/sc/research/models.py
A	backend/sc/research/protocol.py
A	backend/sc/research/run.py
A	backend/sc/store.py
A	backend/seed/crl_intake.json
A	backend/seed/eia_release_schedule.json
A	backend/seed/indication_leads.json
A	backend/seed/legacy_overrides.json
A	backend/sql/compat_check.sql
A	backend/sql/disable.sql
A	backend/sql/enable.sql
A	backend/sql/fixture_schema.sql
A	backend/tests/__init__.py
A	backend/tests/browser.cjs
A	backend/tests/contract.test.cjs
A	backend/tests/market-data.test.mjs
A	backend/tests/run.sh
A	backend/tests/test_biotech.py
A	backend/tests/test_db.py
A	backend/tests/test_intake.py
A	backend/tests/test_recovery.py
A	backend/tests/test_research.py
A	backend/tests/test_sources.py
M	beginners-guide.html
M	behavior-patterns.html
M	buyout-scanner.html
M	calendar.html
M	catalyst-detail.html
A	changes.html
M	chart-timing-biotech-pdufa.html
A	commodity.html
M	compare.html
M	contact.html
M	crl-recovery.html
A	css/sc-new.css
A	currency.html
M	dashboard.html
M	fda-approval-rates-by-indication.html
M	fda-complete-response-letter.html
M	how-institutions-trade.html
M	index.html
A	indicator.html
M	insider-conviction.html
A	js/admin-review.js
A	js/changes.js
M	js/config.js
A	js/macro-data.js
A	js/macro.js
A	js/sc-contract.js
A	js/sc-flags.js
A	js/sc-market.js
A	js/sc-page.js
A	js/sc-verify.js
M	js/support-widget.js
A	macro.html
M	options.html
M	pipeline-concentration.html
M	scanner.html
M	sec-dilution-signals-biotech.html
M	signup.html
M	track-record.html
```
