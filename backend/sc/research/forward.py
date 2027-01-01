"""Forward test of the one macro model that earned it: EWMA variance for USD/CAD.

  python -m sc.research.forward        once per business day, after the Bank of Canada publishes

Each run first adds results for forecasts whose next value has arrived, then stores one
new forecast. The forecast is saved before its outcome exists, so it cannot be tuned.
Nothing here is shown to subscribers."""
import json
import math
from datetime import date, datetime, timedelta, timezone

from ..adapters import BankOfCanada
from ..http import Client
from ..store import Store
from .models import ewma_variance, trailing_variance

TARGET, SUBJECT, VERSION = 'usdcad_next_squared_change', 'boc.FXUSDCAD', 'ewma-0.94/1'


def plan(points, waiting, now):
    """-> (outcomes, new forecast or None). points: [(day, rate)] in date order, no gaps filled."""
    pts = [(d, v) for d, v in points if v is not None]
    ch = [(a[0], b[0], math.log(b[1] / a[1])) for a, b in zip(pts, pts[1:])]
    after = {a: (b, x) for a, b, x in ch}
    done = []
    for f in waiting:
        last = f['inputs']['last_observed']
        # A value dated before the forecast was stored would not be a forward test.
        if last in after and after[last][0] >= f['issued_at'][:10]:
            done.append(dict(subject=f['subject'], target=f['target'], horizon_end=f['horizon_end'], label=after[last][0], value=after[last][1] ** 2,
                             evidence=dict(source='boc_fx', key=f'{SUBJECT}|{after[last][0]}', url=BankOfCanada.URL, locator=f'observations[d={after[last][0]}]', parser_version=VERSION, payload=dict(d=after[last][0], change=after[last][1]))))
    xs, last = [x for *_, x in ch], pts[-1][0]
    if len(xs) < 250 or (now.date() - date.fromisoformat(last)).days > 6 or any(f['inputs']['last_observed'] == last for f in waiting):
        return done, None
    # The filters predict before they update, so one extra step gives the next forecast.
    est, base = ewma_variance(xs + [0.0])[-1], trailing_variance(xs + [0.0])[-1]
    return done, dict(subject=SUBJECT, target=TARGET, model_version=VERSION, input_cutoff=now.isoformat(), issued_at=now.isoformat(), horizon_end=(now + timedelta(days=7)).isoformat(),
                      record_kind='live', estimate=est, inputs=dict(last_observed=last, baseline_trailing_20=base, observations=len(xs)))


def main():
    now, s = datetime.now(timezone.utc), Store()
    page = next(iter(BankOfCanada().pages(Client([BankOfCanada.host]))))
    points = sorted((r['observed'], r['value']) for r in page.rows if r['series'] == SUBJECT)
    done, new = plan(points, s.call('open_forecasts', TARGET), now)
    for o in done:
        s.call('record_outcome', o)
    if new:
        s.call('issue_forecast', new)
    print(json.dumps(dict(outcomes=len(done), issued=bool(new))))


if __name__ == '__main__':
    main()
