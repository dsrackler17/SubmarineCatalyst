# Data quality report, 2027-01-01

**No production counts are here.** No private export or database access was provided. These counts are from test
files, to show the report works. For real numbers:

```bash
cd backend && python3 -m sc.audit /private/pdufa_events.csv --issuers /private/issuers.txt --markdown --label "pdufa_events, <date>"
```

Every count is shown as found / rows checked, by source and month. A count means "review this", not "this is wrong".
75, 77.5 and 78 are not flagged.

## Kit sample files (real public history)

| File | Rows | Dates | Duplicates | Missing | Longest gap | Note |
|---|---:|---|---:|---:|---:|---|
| WTI spot | 3,959 | 2010-01-04 to 2025-12-31 | 0 / 3,959 | 0 / 3,959 | 8 days | 1 negative price, 2020-04-20, valid |
| Crude stocks | 835 | 2010-01-01 to 2025-12-26 | 0 / 835 | 0 / 835 | 7 days | all week-ending dates are Fridays |
| Bank of Canada | 2,244 | 2017-01-03 to 2025-12-31 | 0 / 2,244 | 0 / 6,732 | 5 days | 2,195 / 2,244 dates match a WTI date |
| FDA submissions | 1,285 | | | | | 92 / 1,285 are originals; the rest are supplements |
| SEC facts | 640 | | | | | one issuer; runway correctly unavailable because cash flow is positive |

None carries a verified arrival time, so all of it is snapshot history.

## Live checks on 2027-01-01

| Source | Result |
|---|---|
| Bank of Canada | 7,479 rows stored, 0 rejected; a second run added 0 |
| ClinicalTrials.gov | 1 / 1 study read |
| openFDA | 29 / 29 submissions read, 2 applications |
| CFTC | 159 / 159 values read |
| EIA, FRED, SEC | not run: no credentials |

These went to a throwaway local database.

## Invented test rows

### pdufa_events fixture

| Check | fixture 2027-01 | fixture 2027-02 | fixture 2027-03 | unattributed 2027-07 | All |
|---|---:|---:|---:|---:|---:|
| date is window | 0 / 3 | 0 / 1 | 0 / 1 | 1 / 1 | 1 / 6 |
| incomplete identity | 0 / 3 | 1 / 1 | 0 / 1 | 0 / 1 | 1 / 6 |
| missing indication | 0 / 3 | 1 / 1 | 0 / 1 | 0 / 1 | 1 / 6 |
| missing net edge score | 0 / 3 | 1 / 1 | 0 / 1 | 0 / 1 | 1 / 6 |
| missing poa | 0 / 3 | 1 / 1 | 0 / 1 | 0 / 1 | 1 / 6 |
| missing runway months | 0 / 3 | 1 / 1 | 0 / 1 | 0 / 1 | 1 / 6 |
| missing runway trustworthy | 0 / 3 | 1 / 1 | 1 / 1 | 0 / 1 | 2 / 6 |
| missing stn score | 1 / 3 | 1 / 1 | 0 / 1 | 0 / 1 | 2 / 6 |
| orphan issuer | 1 / 3 | 1 / 1 | 1 / 1 | 1 / 1 | 4 / 6 |
| stale | 0 / 3 | 1 / 1 | 0 / 1 | 0 / 1 | 1 / 6 |
| unit conflict poa | 0 / 3 | 0 / 1 | 1 / 1 | 0 / 1 | 1 / 6 |
| zero net edge score | 1 / 3 | 0 / 1 | 0 / 1 | 0 / 1 | 1 / 6 |
| zero poa | 1 / 3 | 0 / 1 | 0 / 1 | 0 / 1 | 1 / 6 |
| zero stn score | 1 / 3 | 0 / 1 | 0 / 1 | 0 / 1 | 1 / 6 |

### catalyst_events fixture

| Check | clinicaltrials.gov 2027-03 | unattributed 2027-01 | All |
|---|---:|---:|---:|
| date is window | 1 / 1 | 0 / 1 | 1 / 2 |
| incomplete identity | 0 / 1 | 1 / 1 | 1 / 2 |
| missing indication | 0 / 1 | 1 / 1 | 1 / 2 |
| staleness unknown | 1 / 1 | 1 / 1 | 2 / 2 |

### Kit fixture.csv

| Check | unattributed 2025-01 | unattributed no date | All |
|---|---:|---:|---:|
| date missing or invalid | 0 / 2 | 1 / 1 | 1 / 3 |
| in possible duplicate group | 2 / 2 | 0 / 1 | 2 / 3 |
| missing net edge score | 1 / 2 | 0 / 1 | 1 / 3 |
| missing poa | 1 / 2 | 0 / 1 | 1 / 3 |
| missing runway months | 1 / 2 | 0 / 1 | 1 / 3 |
| missing runway trustworthy | 1 / 2 | 0 / 1 | 1 / 3 |
| unit conflict poa | 0 / 2 | 1 / 1 | 1 / 3 |
| zero net edge score | 1 / 2 | 0 / 1 | 1 / 3 |
