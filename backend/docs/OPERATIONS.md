# Operations

## Flags

`js/sc-flags.js`: `macro`, `changes`, `review`, `verification`. All are off. A flag hides a page; the database checks the subscription.
Sources are on when their keys are set. Licensed feeds also need a signed licence record (`sc/feeds.py`).

## Licences

Terms were summarized from the kit and public pages. Have someone confirm them before launch.

| Source | Status | Before display |
|---|---|---|
| Bank of Canada | Allowed with notice | Notice on signup before purchase, and on each page. Both are built. |
| EIA | Public domain, credit it | Credit line is built |
| FRED | Allowed with notice | Check each series for third-party copyright. Nothing displays FRED yet. |
| SEC EDGAR | Public; fair-access limits | Real contact in `SEC_USER_AGENT` |
| ClinicalTrials.gov | Allowed with credit and processing date | Show both where used |
| openFDA | Public domain, unvalidated | Say it is unvalidated |
| CFTC | US government data | Credit line is built |
| US Treasury yields | US government data | Credit line is built |
| BLS | Public domain, credit it | Credit line and "preliminary" note are built |
| Consensus, futures, equity history, issuer news | **No licence. Off.** | Contract and display rights |
| NOAA archive, USDA | Not acquired. Off. | Archive or key |
| Polygon, Finnhub (already on the site) | **Not reviewed** | Check display rights for paid users |

## Schedule

Not deployed. Use any server-side scheduler. Times are US Eastern.

| Job | When | Requests |
|---|---|---|
| `boc_fx` | Weekdays 17:10 | 1 |
| `eia_petroleum` | Weekdays 18:10, plus Wed and Thu 11:20 | 2 |
| `fred_alfred` | Weekdays 18:40 | 8 |
| `sec_edgar` | Hourly, 06:00 to 22:00 | about 2 to 4 per issuer, up to 200 a run; resumes where it stopped |
| `clinicaltrials` | Daily 05:20 | 1 per 100 studies |
| `openfda_drugsfda` | Daily 05:40 | 1 per 40 applications |
| `openfda_crl` | Daily 05:50 | 5 |
| `cftc_disaggregated` | Fri 16:10 and Mon 16:10 | 1 |
| `us_treasury` | Weekdays 18:20 | about 2 after the first run, 35 on it |
| `us_bls` | Weekdays 09:10 | 1 |
| `sc.research.forward` | Weekdays 18:50, after `boc_fx` | 0 |
| `sc.research.crl_recovery DIR --fetch`, then `--store` | Monthly | about 150 |

Weekly petroleum data normally arrives Wednesday 10:30. A holiday on Monday to Wednesday moves it to Thursday 12:00.
`seed/eia_release_schedule.json` holds the official list through January 2028. Refresh it each year.

Jobs are safe to repeat. They wait and retry with jitter, obey Retry-After, and keep the last good data. Exit code 1 means
a source failed. Alerts are JSON lines on stderr: **route them somewhere, nothing is sent today.** The review page shows
last success, rejected rows and next retry. Changed formats are quarantined, not loaded.

## Settings

| Variable | For |
|---|---|
| `PGHOST`, `PGUSER`, `PGPASSWORD`… | A login that is a member of `sc_worker` only |
| `SC_RAW_DIR` | Private folder for raw files. Refused if inside the repository. |
| `EIA_API_KEY`, `FRED_API_KEY`, `SEC_USER_AGENT` | Each enables one source |
| `OPENFDA_API_KEY` | Optional, higher limits |
| `SC_FEED_DIR` | Licence records for gated feeds |
| `POLYGON_API_KEY`, `FINNHUB_API_KEY`, `SITE_ORIGINS` | Secrets of the `market-data` function. `SITE_ORIGINS` is the site address, for example `https://submarinecatalyst.com`. |

Secrets belong in the scheduler's secret store. None goes in the repository, in page scripts or in a log.

## Providers and cost

The ten public sources have no fee. Costs are a small worker, raw file storage (one trial record was 0.2 MB;
identical files are stored once), and database space. Consensus, futures, delisted-equity and news data need quotes; no price is assumed here.

## Roll out

Do each step on a Supabase branch database first.

1. Replace the Polygon and Finnhub keys at the providers. Send a test email to support@submarinecatalyst.com and confirm it arrives.
2. Run `sql/compat_check.sql`. Stop if a column is missing or section 7 lists anything. Read sections 9 to 11 with care.
3. Back up. Apply 001 to 006. Create a login in `sc_worker`. Keep `sc_lab` out of the API's exposed schemas.
4. Deploy `backend/functions/market-data` as a Supabase edge function with the new keys as its secrets. Turn off its built-in
   token check if the project uses the new signing keys: the function checks the caller itself.
5. In the repository's Settings, Pages, set the source to "GitHub Actions". Otherwise a second deploy also publishes the branch; `_config.yml` limits what it includes.
   Deploy the site with all flags off. Check old pages, sign-in, and a Stripe test-mode purchase.
6. Apply `proposed/legacy_lockdown.sql`. Until then paid columns are only as private as the current policies.
   Do steps 5 and 6 on the same day: old pages lose data once it is applied.
7. Test signed-out, unpaid, expired, paid and admin accounts.
8. Turn on `review`. Run `sc.intake load seed/crl_intake.json`, `existing` and `overrides`. Approve the four GRCE records.
9. Turn on `verification`, then `changes` after real records are approved, then `macro`.
10. Dry-run each job, then run it. Repeat it and confirm 0 new rows.

Before the migrations, the CRL page shows no GRCE record and live prices are blank. Nothing else depends on them.

## Roll back

1. Set the flags to false and deploy.
2. Stop the scheduler.
3. Run `sql/disable.sql`. It closes the new functions and the worker and keeps every record. `sql/enable.sql` reverses it.
4. To undo the page repairs, revert the site commit. They do not depend on the migrations. Undo the lockdown first, with the note at the end of its file.

Never drop `sc_lab`. It holds the audit history.
