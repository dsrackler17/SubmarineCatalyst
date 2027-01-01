"""Run the experiments that the bundled public data can support.

  python -m sc.research.run /path/to/SC/data/sample [--log trials.jsonl]

Development uses decisions through 2022. 2023-2025 has been seen once, by the
kit's own comparison; that result is reproduced and nothing is tuned on it. 2026
onward is reserved for forward tests and is refused here. All values are snapshot
history with assumed release times, so every result is a reconstruction."""
import argparse
import csv
import hashlib
import json
import math
import statistics as st
from datetime import date, datetime, timedelta
from pathlib import Path

from ..calendars import archived_schedule, petroleum_release
from . import models as m
from .protocol import Row, Spec, assert_future_blind, block_ci, compare, log_trial, qlike, squared, verdict, walk_forward

DEV_END, SEEN_END = '2023-01-01', '2026-01-01'


def load(folder):
    folder, out = Path(folder), {}
    manifest = json.loads((folder / 'manifest.json').read_text())
    for k in ('wti', 'inv', 'fx2', 'nda'):
        raw = (folder / f'{k}.csv').read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest[k]['sha256']:
            raise SystemExit(k + ' does not match its manifest hash')
        out[k] = list(csv.DictReader(raw.decode('utf8').splitlines()))
        if any(r.get('date', '') >= SEEN_END for r in out[k]):
            raise SystemExit('Reserved forward data must not be used here')
    return out


def changes(rows, col, log):
    v = [(r['date'], float(r[col])) for r in rows]
    # Dollar changes for WTI: its price has been negative, where logs do not exist.
    return [(d, math.log(b / a) if log else b - a) for (_, a), (d, b) in zip(v, v[1:])]


VOL = lambda asset, units: Spec(f'volatility.{asset}', '1', f'next-observation squared change, {asset}', '1 observation', units,
                                'all earlier observations; publication delay ignored', 'none', 'trailing 20 squared changes', 'QLIKE', 0.01, 500,
                                'mean loss not below the trailing-20 baseline')


def volatility(data, lo, hi, train_end):
    """Rows from lo up to hi, with parameters fixed on data before train_end."""
    out = []
    for asset, key, col, log, units in (('USDCAD', 'fx2', 'FXUSDCAD', True, 'log change squared'), ('WTI', 'wti', 'usd_per_barrel', False, 'USD squared')):
        ch = [c for c in changes(data[key], col, log) if c[0] < hi]
        xs, n = [x for _, x in ch], sum(d < train_end for d, _ in ch)
        rows = [Row(d, d + 'T00', d + 'T23', (), x) for d, x in ch if d >= lo]
        named = lambda vs: {d: v for (d, _), v in zip(ch, vs) if v is not None and d >= lo}
        base = named(m.trailing_variance(xs))
        for name, vs in (('hmm', m.hmm_variance(xs, n)), ('garch', m.garch_variance(xs, n)), ('ewma', m.ewma_variance(xs))):
            out.append({'model': name, 'asset': asset, **compare(VOL(asset, units), rows, named(vs), base, qlike, trials=3)})
    return out


SEASON = Spec('seasonal_stocks.wti', '1', 'WTI spot change over the five sessions after the weekly release', '5 sessions', 'USD per barrel',
              'stocks known at the scheduled release (holiday rule); price from the last session before it', 'weeks without five earlier seasons', 'zero change',
              'squared error', 0.1, 150, 'mean loss not below zero change')


def season_rows(data, end):
    weeks = [(date.fromisoformat(r['date']), float(r['thousand_barrels'])) for r in data['inv']]
    px = [(date.fromisoformat(r['date']), float(r['usd_per_barrel'])) for r in data['wti']]
    rows, official = [], archived_schedule()
    for i, (w, _) in enumerate(weeks):
        if w.weekday() != 4:
            continue
        rel, _how = petroleum_release(w, official)
        pct = m.seasonal_percentile(weeks, i)
        before = [j for j, (d, _) in enumerate(px) if d < rel.date()]
        if pct is None or not before or before[-1] + 5 >= len(px):
            continue
        j = before[-1]
        r = Row(w.isoformat(), rel.date().isoformat(), px[j + 5][0].isoformat() + 'T23', (pct, pct * pct), px[j + 5][1] - px[j][1])
        if r.known_at < end:
            rows.append(r)
    return rows


def seasonal(data):
    rows = season_rows(data, DEV_END)
    start = '2018-01-01'
    fc = lambda rs: walk_forward(rs, m.ridge(10.0), start, 13)
    test = [r for r in rows if r.cutoff >= start]
    res = {'model': 'seasonal percentile, ridge', **compare(SEASON, test, fc(rows), walk_forward(rows, m.zero, start), squared, block=5)}
    res['future_blind_forecasts_checked'] = assert_future_blind(rows, fc, '2020-06-30')
    low, rest = [r.y for r in test if r.x[0] <= .2], [r.y for r in test if r.x[0] > .2]
    res['descriptive'] = dict(low_stock_weeks=len(low), median_change_low=st.median(low) if low else None, other_weeks=len(rest), median_change_other=st.median(rest) if rest else None)
    return res


FX = Spec('fx_oil.usdcad', '1', 'USD/CAD log change over the next five matched observations', '5 matched observations', 'log change',
          'changes ended by the cutoff; same-day publication assumed', 'dates not in both series; yields and broad USD absent (no FRED key)', 'zero change', 'squared error', 1e-6, 200,
          'mean loss not below zero change')


def fx_rows(data, end):
    w = {r['date']: float(r['usd_per_barrel']) for r in data['wti']}
    pts = [(r['date'], float(r['FXUSDCAD']), w[r['date']]) for r in data['fx2'] if r['date'] in w]
    return [Row(pts[i][0], pts[i][0] + 'T23', pts[i + 5][0] + 'T23', (pts[i][2] - pts[i - 5][2], math.log(pts[i][1] / pts[i - 5][1])), math.log(pts[i + 5][1] / pts[i][1]))
            for i in range(5, len(pts) - 5, 5) if pts[i + 5][0] < end]


def relationships(data):
    rows, start = fx_rows(data, DEV_END), '2019-01-01'
    test, out = [r for r in rows if r.cutoff >= start], []
    base = walk_forward(rows, m.zero, start)
    for name, fc in (('ridge', lambda rs: walk_forward(rs, m.ridge(10.0), start, 4)), ('kalman', lambda rs: m.kalman_path(rs, start))):
        out.append({'model': name, **compare(FX, test, fc(rows), base, squared, block=4, trials=2), 'future_blind_forecasts_checked': assert_future_blind(rows, fc, '2021-06-30T23')})
    preds = [{r.key: p for r in test if (p := f.get(r.key)) is not None} for f in (walk_forward(rows, m.ridge(10.0), start, 4), m.kalman_path(rows, start), base)]
    keys = [r for r in test if all(r.key in p for p in preds)]
    half = len(keys) // 2
    # Weights see only the first half, and only outcomes known by the second half's start.
    early = [r for r in keys[:half] if r.known_at <= keys[half].cutoff]
    w = m.simplex_weights([[p[r.key] for r in early] for p in preds], [r.y for r in early])
    late = keys[half:]
    ens = {r.key: sum(a * p[r.key] for a, p in zip(w, preds)) for r in late}
    equal = {r.key: st.fmean(p[r.key] for p in preds) for r in late}
    out.append({'model': 'ensemble, learned weights against equal', 'weights': w, **compare(FX, late, ens, equal, squared, block=4, trials=1)})
    levels = [float(r['FXUSDCAD']) for r in data['fx2'] if r['date'] < DEV_END]
    out.append({'check': 'USD/CAD price level, Dickey-Fuller t', 'value': m.dickey_fuller(levels), 'meaning': 'above -2.86: treat levels as nonstationary and use changes'})
    return out


def scenario_coverage(data):
    """How often past intervals held, at origins 20 observations apart."""
    w = {r['date']: float(r['usd_per_barrel']) for r in data['wti']}
    pts = [(r['date'], math.log(float(r['FXUSDCAD'])), w[r['date']]) for r in data['fx2'] if r['date'] in w and r['date'] < DEV_END]
    ch = [(b[1] - a[1], b[2] - a[2]) for a, b in zip(pts, pts[1:])]
    hits, n = {c: [0, 0] for c in (50, 80, 95)}, 0
    for t in range(500, len(ch) - 20, 20):
        s, n = m.scenarios(ch[:t], 20, draws=500, seed=t), n + 1
        for j in (0, 1):
            y = sum(c[j] for c in ch[t:t + 20])
            for c in hits:
                hits[c][j] += s[j][c][0] <= y <= s[j][c][1]
    return dict(model='block bootstrap', horizon='20 matched observations', n=n, assets=['USD/CAD log change', 'WTI USD change'], coverage={str(c): [round(h / n, 3) for h in v] for c, v in hits.items()},
                note='Small sample of origins; WTI tails in 2020 fall outside earlier history')


def main(argv=None):
    p = argparse.ArgumentParser(prog='sc.research.run')
    p.add_argument('sample')
    p.add_argument('--log')
    a = p.parse_args(argv)
    data = load(a.sample)
    report = dict(status='experimental; descriptive only; no result here supports a subscriber forecast', generated_from='SC kit sample, snapshot history',
                  development=dict(volatility=volatility(data, '2019-01-01', DEV_END, '2019-01-01'), seasonal=seasonal(data), relationships=relationships(data), scenarios=scenario_coverage(data)),
                  seen_holdout=dict(note='2023-2025, already used by the kit; reproduced, not tuned on', hmm=[r for r in volatility(data, '2023-01-01', SEEN_END, '2023-01-01') if r['model'] == 'hmm']),
                  not_run={'announcement surprise': 'no frozen consensus', 'positioning': 'adapter ready; no point-in-time release archive', 'futures curve': 'no licensed contract history',
                           'biotech approval': 'no export of locked pre-decision features with outcomes', 'biotech reaction': 'no licensed prices including delisted names'})
    text = json.dumps(report, indent=1)
    print(text)
    if a.log:
        for r in [*report['development']['volatility'], report['development']['seasonal'], *report['development']['relationships']]:
            log_trial(a.log, r)


if __name__ == '__main__':
    main()
