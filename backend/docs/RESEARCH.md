# Research status, 2027-01-01

**No model here is validated, and none is shown to subscribers.** Pages show descriptive history only.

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
| HMM, USD/CAD, 2023–2025 | 747 | −0.001 [−0.075, 0.080] | Failed; matches the kit |
| HMM, WTI, 2023–2025 | 746 | −0.001 [−0.092, 0.122] | Failed; matches the kit |

Variance baseline: trailing 20 observations, QLIKE loss. Three variance models were tried on each series, so one
apparent winner out of six is weak evidence.

Scenario intervals for USD/CAD held 54%, 85% and 96% of the time against targets of 50, 80 and 95. For WTI they
held only 44%, 71% and 83%, so they are too narrow. 48 test dates.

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
