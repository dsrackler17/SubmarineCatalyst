# Research status, 2027-01-01

**No model here is validated, and none is shown to subscribers.** Pages show descriptive history only.

## CRL recovery

**Result: insufficient data.** No recovery estimate is shown for any company or deficiency type. The old 0–100 score, whose
weights were set by judgment, is removed.

Reproduce: `python3 -m sc.research.crl_recovery DIR --fetch`, then `python3 -m sc.research.crl_recovery DIR`. DIR must be private and outside the repository.

| Part | Method |
|---|---|
| Question | Will the FDA approve this application within 12 months of the letter? |
| Letters | openFDA's published letters. Reasons are read from the section headings and text. |
| Outcome | First approval date in Drugs@FDA. The letter file's own approval field is out of date, so it is not used. |
| Model | Bayesian hierarchical survival model. Each deficiency group has its own rate, pulled toward the overall rate when it has few letters. |
| Open cases | Count only for the time observed. They are never counted as failures. |
| Tests | Each past forecast uses only what was known then. A second test leaves out whole companies. |
| Release | `GATES` in `crl_recovery.py`, set before the first fit. An administrator must also release it, and a later failed test withdraws it. |

471 letters, 123 usable, through Dec 29, 2026: 44 approved, 79 still open. Left out: 297 from before 2024, because the FDA published
those only for drugs it later approved; 30 repeat letters for the same application; 10 biologics without an outcome source;
5 approved the same day; 3 supplements; 3 that are not complete response letters.

| Months after the letter | Approved (open cases allowed for) |
|---:|---:|
| 6 | 5.9% |
| 12 | 22.3% |
| 18 | 36.7% |
| 24 | 40.6% |

| Deficiency group | Letters | Approved so far |
|---|---:|---:|
| Facility only | 30 | 15 |
| Product quality and facility | 24 | 9 |
| Manufacturing and clinical | 24 | 6 |
| Clinical, no manufacturing | 21 | 5 |
| Product quality only | 10 | 5 |
| Manufacturing and nonclinical (GRCE's group) | 8 | 2 |
| Other | 5 | 2 |
| Waits for another product | 1 | 0 |

"Approved so far" is not a success rate, because many letters are recent. No single factor, including a request for new clinical
data or an earlier letter, had an effect distinguishable from zero.

| Gate | Result |
|---|---|
| Enough past forecasts to judge (at least 100, with 30 of each outcome) | Fail: 35, with 12 |
| More accurate than the overall rate | Fail: Brier 0.257 against 0.262; gain 0.006 [−0.007, 0.022] |
| Forecasts match what happened | Fail: 16% forecast, 34% observed |
| Ranges narrow enough to be useful | Pass |
| List of letters checked as complete | Fail: not verified for 2024 to mid-2025 |
| Live forecasts tested | Fail: none has reached 12 months |

Leaving out whole companies gave a gain of 0.002 [−0.013, 0.017] on 95 letters.

Asked for, but not measurable yet:

- **Cash runway, manufacturing repairs, FDA meeting outcomes:** 0 of 123 letters have a dated value. Entering them through the review queue builds this history.
- **Time to resubmission:** known only where a second letter mentions it: median 8.4 months, 93 cases. All of those were refused again, so it does not describe successful ones.
- **Time to approval:** median 11.1 months among the 44 approved. Slower approvals are still open, so the true figure is longer.

Limits: about 45 letters were read by hand while fixing the reader. A later random sample of 16 had the right reasons, but requests for a
new study were missed in 3. Two kinds were fixed and the model rerun with the same gates; the result did not change. One bioequivalence
request is still missed. Redacted text can hide reasons. Withdrawn applications look the same as waiting ones.

## Market models

Reproduce: `cd backend && python3 -m sc.research.run /path/to/SC/data/sample`

Development data ends in 2022. 2023–2025 was already used by the kit, so it is reproduced and not tuned on. Data
from 2026 on is refused, to keep it for forward tests. Release times are assumed, so every result is a reconstruction.

## Results on identical rows

Gain is baseline loss minus model loss. Above zero favours the model. Brackets are 95% block-bootstrap intervals.

| Model and target | Rows | Gain | Verdict |
|---|---:|---|---|
| EWMA, USD/CAD variance | 998 | +0.051 [0.025, 0.079] | Worth a forward test. Not validated. |
| HMM, USD/CAD variance | 998 | +0.011 [−0.070, 0.090] | Inconclusive |
| GARCH, USD/CAD variance | 998 | +0.009 [−0.070, 0.087] | Inconclusive |
| EWMA, WTI variance | 1,004 | −0.095 [−0.223, 0.030] | Failed |
| GARCH, WTI variance | 1,004 | −0.131 [−0.348, 0.049] | Failed |
| HMM, WTI variance | 1,004 | −1.478 [−4.303, 0.032] | Failed |
| Seasonal stocks, WTI 5-session change | 260 | −0.503 [−0.978, −0.067] | Failed, worse than no change |
| Ridge, oil to USD/CAD | 194 | −3.2e-6 [−6.8e-6, 0.2e-6] | Too few rows; no sign of a gain |
| Kalman, oil to USD/CAD | 194 | −6.6e-6 [−16.3e-6, 0.4e-6] | Too few rows; no sign of a gain |
| Learned weights against equal weights | 97 | +1.5e-6 [−0.8e-6, 4.2e-6] | Too few rows |
| Ridge with US 2-year yield and oil, USD/CAD | 194 | −8.0e-6 [−18.0e-6, 0.02e-6] | Too few rows; no sign of a gain |
| Same, EUR/USD | 194 | −4.0e-6 [−11.4e-6, 3.2e-6] | Too few rows; no sign of a gain |
| Same, USD/JPY | 194 | −3.4e-6 [−9.6e-6, 2.2e-6] | Too few rows; no sign of a gain |
| Managed-money positions, WTI | 364 | −0.151 [−0.298, −0.024] | Failed |
| HMM, USD/CAD, 2023–2025 | 747 | −0.001 [−0.075, 0.080] | Failed; matches the kit |
| HMM, WTI, 2023–2025 | 746 | −0.001 [−0.092, 0.122] | Failed; matches the kit |

Variance baseline: trailing 20 observations, QLIKE loss. Three variance models were tried on each series, so one
apparent winner out of six is weak evidence.

Scenario intervals for USD/CAD held 54%, 85% and 96% of the time against targets of 50, 80 and 95. For WTI they
held only 44%, 71% and 83%, so they are too narrow. 48 test dates.

The yield and position rows come from `python3 -m sc.research.macro_public`, which reads public sources.

`python3 -m sc.research.forward` runs the one forward test: an EWMA USD/CAD forecast each business day, stored before its outcome.
It has run only in throwaway databases. The test starts when it is scheduled against a lasting one.

## Modules

| Module | State |
|---|---|
| Approval by cycle | Code for shrunk base rates, Brier, log loss and reliability. Needs locked features with outcomes. |
| Biotech reaction | Code for abnormal returns; halts stay missing. Needs licensed prices with delisted names. |
| Seasonal stocks, relationships, volatility, regimes, scenarios, ensemble | Run on the sample, results above |
| Macro surprise | Code, needs 20 past errors and a frozen consensus. Otherwise unavailable, never zero. |
| Positioning and futures curve | Code and adapters. Needs a release archive and licensed contract history. |

Each run records target, horizon, units, as-of rule, exclusions, baseline, row counts and failure rule (`Spec` in `protocol.py`).

## Guards

- A row is refused if its outcome was known by the forecast time.
- Training uses only outcomes already known, which removes overlapping labels.
- A leak test changes all later data and requires earlier forecasts to stay identical. A deliberately leaky model fails it.
- `issue_forecast` stores a live forecast before its outcome and stamps the time. The best possible verdict is "candidate for a forward test".
