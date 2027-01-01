"""Experiments on free official data that the kit sample lacked: yields and positioning.

  python -m sc.research.macro_public /path/to/SC/data/sample [--log trials.jsonl]

Same rules as run.py: decisions through 2022 only, 2023 onward is not read."""
import argparse
import json
import math
from datetime import date, datetime, time, timedelta
from pathlib import Path

from ..adapters import CFTC, BankOfCanada, Treasury
from ..calendars import ET, us_federal_holidays
from ..http import Client
from . import models as m
from .protocol import Row, Spec, assert_future_blind, compare, log_trial, squared, walk_forward
from .run import DEV_END, load

PAIRS = {'USD/CAD': ('FXUSDCAD', None), 'EUR/USD': ('FXEURCAD', 'FXUSDCAD'), 'USD/JPY': ('FXUSDCAD', 'FXJPYCAD')}


def cot_release(tuesday):
    """Friday 15:30 in New York, later when a federal holiday falls in the week.
    A rule, not an archive: shutdowns and outages are not in it, so a later time is used."""
    off = us_federal_holidays(tuesday.year) | us_federal_holidays(tuesday.year + 1)
    days = 3 + sum(tuesday + timedelta(i) in off for i in range(-1, 4))
    d = tuesday + timedelta(days)
    while d.weekday() > 4 or d in off:
        d += timedelta(1)
    return datetime.combine(d, time(15, 30), ET)


def fetch():
    def rows(a):
        return [r for p in a.pages(Client([a.host])) for r in p.rows if r['observed'] < DEV_END]
    out = {}
    for a in (BankOfCanada(), CFTC()):
        for r in rows(a):
            out.setdefault(r['series'], {})[r['observed']] = r['value']
    t, c = Treasury(), Client(['home.treasury.gov'])
    for y in range(2016, 2023):
        body, _ = c.get(f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all', {'type': 'daily_treasury_yield_curve', 'field_tdr_date_value': y, '_format': 'csv'})
        for r in t.parse(body, 'daily_treasury_yield_curve', y).rows:
            out.setdefault(r['series'], {})[r['observed']] = r['value']
    return out


def fx_rows(d, pair, oil):
    top, bottom = PAIRS[pair]
    a, b = d['boc.' + top], d['boc.' + bottom] if bottom else None
    pts = [(k, math.log(a[k] / (b[k] if b else 1)), d['ust.2y'][k], oil[k]) for k in sorted(a) if a[k] and (not b or b.get(k)) and d['ust.2y'].get(k) is not None and oil.get(k) is not None]
    return [Row(pts[i][0], pts[i][0] + 'T23', pts[i + 5][0] + 'T23', (pts[i][1] - pts[i - 5][1], pts[i][2] - pts[i - 5][2], pts[i][3] - pts[i - 5][3]), pts[i + 5][1] - pts[i][1]) for i in range(5, len(pts) - 5, 5)]


def fx(d, oil):
    out, start = [], '2019-01-01'
    for pair in PAIRS:
        spec = Spec('fx_yields_oil.' + pair, '2', pair + ' log change over the next five matched observations', '5 matched observations', 'log change', 'values dated on or before the cutoff; same-day publication assumed',
                    'dates missing in any series; only the US 2-year yield, because the foreign yields found are not licensed for reuse', 'zero change', 'squared error', 1e-6, 200, 'mean loss not below zero change')
        rows = fx_rows(d, pair, oil)
        test, fc = [r for r in rows if r.cutoff >= start], lambda rs: walk_forward(rs, m.ridge(10.0), start, 4)
        out.append({'model': 'ridge on own change, US 2-year yield and oil', 'pair': pair, **compare(spec, test, fc(rows), walk_forward(rows, m.zero, start), squared, block=4, trials=3), 'future_blind_forecasts_checked': assert_future_blind(rows, fc, '2021-06-30T23')})
    return out


def position_rows(d, px):
    k = 'cftc.futonly.067651.'
    L, S, O = (d[k + n] for n in ('m_money_positions_long_all', 'm_money_positions_short_all', 'open_interest_all'))
    days = sorted(O)
    net = [m.net_share(L.get(x), S.get(x), O.get(x)) for x in days]
    out = []
    for i, x in enumerate(days):
        pct, rel = m.rolling_percentile(net, i), cot_release(date.fromisoformat(x))
        # The first session after the report is the earliest honest starting price.
        j = next((j for j, (p, _) in enumerate(px) if p > rel.date().isoformat()), None)
        if pct is None or net[i - 1] is None or j is None or j < 6 or j + 5 >= len(px):
            continue
        r = Row(x, px[j][0] + 'T23', px[j + 5][0] + 'T23', (px[j][1] - px[j - 5][1], pct - .5, net[i] - net[i - 1]), px[j + 5][1] - px[j][1])
        if r.known_at < DEV_END:
            out.append(r)
    return out


def positioning(d, px):
    spec = Spec('positioning.wti', '1', 'WTI spot change over five sessions, starting the session after the report', '5 sessions', 'USD per barrel', 'positions known at the estimated release time', 'weeks without three years of earlier reports',
                'ridge on the last five-session price change', 'squared error', 0.1, 150, 'mean loss not below the price-only model')
    rows, start = position_rows(d, px), '2016-01-01'
    price = [Row(r.key, r.cutoff, r.known_at, r.x[:1], r.y) for r in rows]
    test, fc = [r for r in rows if r.cutoff >= start], lambda rs: walk_forward(rs, m.ridge(10.0), start, 13)
    return {'model': 'price and managed-money positioning, ridge', **compare(spec, test, fc(rows), walk_forward(price, m.ridge(10.0), start, 13), squared, block=5), 'future_blind_forecasts_checked': assert_future_blind(rows, fc, '2020-06-30T23')}


def main(argv=None):
    p = argparse.ArgumentParser(prog='sc.research.macro_public')
    p.add_argument('sample')
    p.add_argument('--log')
    a = p.parse_args(argv)
    px = [(r['date'], float(r['usd_per_barrel'])) for r in load(Path(a.sample))['wti'] if r['date'] < DEV_END]
    d = fetch()
    out = fx(d, dict(px)) + [positioning(d, px)]
    print(json.dumps(out, indent=1))
    for r in out if a.log else []:
        log_trial(a.log, r)


if __name__ == '__main__':
    main()
