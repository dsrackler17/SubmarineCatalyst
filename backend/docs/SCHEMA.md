# Schema changes

Five additive migrations. They create the private schema `sc_lab`, the role `sc_worker`, and eleven `public.sc_*`
functions. They need the `btree_gist` extension. No existing table, policy, trigger, plan or function is changed.

| File | Adds |
|---|---|
| 001 | `evidence`, `observation`, `event_revision`, `forecast`, `outcome`; `snapshot(at)`, `public_reconstruction(at)` |
| 002 | `issuer`, `asset`, `indication`, `issuer_alias`, `asset_alias`, `asset_right`, `application`, `review_cycle` |
| 003 | `candidate`, `review_action`, `dispute`, `field_revision`, `quarantine`, `job_run`, view `source_health`, worker functions |
| 004 | `sc_event_changes`, `sc_macro_series`, `sc_report_issue`, `sc_review_queue`, `sc_review_decide` |
| 005 | `crl_revision`, `record_verification`; `sc_my_access`, `sc_has_access`, `sc_crl_records`, `sc_record_status`, `sc_verification_coverage`, `sc_public_calendar` |

## Against the kit's `01_stage.sql`

- Evidence gains a location in the source, raw file hash, units, parser version and confidence reason.
- Event revisions gain basis and kind of change. A registry estimate can never be stored as a PDUFA date.
- Live forecasts get their issue time from the database, and are refused once an outcome exists.
- A late-arriving old vintage no longer displaces a newer one in `snapshot`.
- `truncate` is blocked as well as update and delete.

## Who can do what

| Caller | Access |
|---|---|
| Signed out | `sc_public_calendar` (names and dates only) and `sc_has_access` |
| Signed in, unpaid or expired | functions answer "Subscription required" |
| Paid | changes, macro series, report a problem, CRL records, source status |
| Admin (`profiles.is_admin`) | also the review queue, decisions and coverage |
| `sc_worker` | nine write functions; no table access |

Expiry uses `paid_until` or `access_expires_at` if the real table has one. Otherwise `is_paid` decides, as today.
Tickers, names and rights are dated, so a reused ticker points to the right issuer for the day. An original application and its supplements are separate, and each resubmission is its own review cycle.
