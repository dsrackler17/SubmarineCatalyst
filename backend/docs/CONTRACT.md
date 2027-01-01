# Shared event contract

`js/sc-contract.js`, version 1.0.0, loaded after `js/config.js` by every page that shows an event.
It replaces the kit's `normalize.mjs` and uses the site's plain script loading.

| Rule | Detail |
|---|---|
| Missing | `null`, shown as "Unavailable". Never 0, false, a default grade or a guess. |
| Zero and false | Kept and shown |
| Sorting, filters, averages | Unknowns sort last in both directions, leave numeric filters, and leave averages. Averages show how many values they use. |
| Dates | An exact day, or a window. "Q3 2026" never becomes a day. Vague words such as "mid" stay unknown. |
| PoA wording | "Heuristic" unless the row stores `poa_kind = 'calibrated'` |

## Probability scale

| Source | Scale |
|---|---|
| `pdufa_events`, `scanner_api`, `track_record`, `backtest` | percent, 0 to 100 |
| `sc_lab` (new) | fraction, 0 to 1 |
| anything else | refused |

`poa_fraction` is the stored meaning, `poa` the display percent, `poa_raw` the untouched input, `model_version` the stored version.
A value above 0 and up to 1 in a percent field is withheld (`unit_conflict`), because 0.85 may mean 0.85% or 85%.
The percent scale for the old sources is read from how pages printed them. Confirm it against the real database.

## Other withheld values

- Innovation score above 0 and up to 25: the pages used to guess a 0–25 scale and multiply by four. The stored scale is unresolved, so the score is withheld and the raw value kept.
- Runway when `runway_trustworthy` is false.
- Concentration scores when any of their inputs is missing.
- CRL recovery estimates, until a model passes every gate and is released (`sc_recovery_status`).
