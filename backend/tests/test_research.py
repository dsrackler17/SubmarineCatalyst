"""Leakage tests and module checks on generated data. The kit sample is optional."""
import csv
import json
import math
import os
import random
import unittest
from datetime import date, timedelta
from pathlib import Path

from sc.research import models as m
from sc.research.protocol import Leak, Row, Spec, assert_future_blind, block_ci, brier, compare, log_loss, squared, verdict, walk_forward

SPEC = Spec('t', '1', 't', 'h', 'u', 'a', 'e', 'b', 'l', 0.0, 50, 'f')


def rows(n=120, lag=3, seed=1):
    r, d = random.Random(seed), date(2020, 1, 1)
    return [Row(str(i).zfill(4), (d + timedelta(i)).isoformat(), (d + timedelta(i + lag)).isoformat(), (r.gauss(0, 1), r.gauss(0, 1)), r.gauss(0, 1)) for i in range(n)]


class Protocol(unittest.TestCase):
    def test_outcome_before_forecast_is_refused(self):
        with self.assertRaises(ValueError):
            Row('k', '2026-01-02', '2026-01-02', (), 1.0)

    def test_overlapping_labels_are_purged(self):
        seen = []
        def fit(train):
            seen.append(max((t.known_at for t in train), default=''))
            return lambda x: 0.0
        rs = rows(lag=5); walk_forward(rs, fit, '2020-02-01')
        cut = [r.cutoff for r in rs if r.cutoff >= '2020-02-01']
        self.assertTrue(all(k <= c for k, c in zip(seen, cut)))

    def test_models_are_future_blind(self):
        rs = rows()
        self.assertGreater(assert_future_blind(rs, lambda r: walk_forward(r, m.ridge(1.0), '2020-02-15'), '2020-04-01'), 20)
        self.assertGreater(assert_future_blind(rs, lambda r: m.kalman_path(r, '2020-02-15'), '2020-04-01'), 20)

    def test_the_leak_test_catches_a_leak(self):
        def cheats(rs):  # scales with statistics from the whole file
            mu = sum(r.y for r in rs) / len(rs)
            return {r.key: mu for r in rs}
        with self.assertRaises(Leak):
            assert_future_blind(rows(), cheats, '2020-04-01')

    def test_comparison_uses_identical_rows(self):
        rs = rows(); model = {r.key: 0.0 for r in rs[10:]}; base = {r.key: 1.0 for r in rs[:100]}
        out = compare(SPEC, rs, model, base, squared)
        self.assertEqual((out['n'], out['n_offered']), (90, 120))

    def test_no_verdict_says_validated(self):
        self.assertIn('not validated', verdict(SPEC, 999, 5, 4)); self.assertIn('failed', verdict(SPEC, 999, -1, -2))
        self.assertIn('inconclusive', verdict(SPEC, 10, 5, 4)); self.assertIn('inconclusive', verdict(SPEC, 999, 1, -1))

    def test_clustered_interval_is_wider(self):
        d = [x for g in range(10) for x in [random.Random(g).gauss(0, 1)] * 20]
        a, b = block_ci(d, 1), block_ci(d, groups=[i // 20 for i in range(200)])
        self.assertGreater(b[1] - b[0], a[1] - a[0])


class Models(unittest.TestCase):
    def series(self, n=400):
        r = random.Random(3); return [r.gauss(0, 1 if (i // 50) % 2 else 3) for i in range(n)]

    def test_variance_forecasts_ignore_the_future(self):
        xs = self.series(); ys = xs[:350] + [x * 50 for x in xs[350:]]
        for f in (lambda z: m.hmm_variance(z, 300), lambda z: m.garch_variance(z, 300), m.ewma_variance, m.trailing_variance):
            self.assertEqual(f(xs)[:351], f(ys)[:351])
            self.assertTrue(all(v > 0 for v in f(xs)[300:]))

    def test_flat_series_is_refused(self):
        with self.assertRaises(ValueError): m.hmm_fit([0.0] * 300)

    def test_seasonal_needs_five_years(self):
        weeks = [(date(2018, 1, 5) + timedelta(7 * i), float(i)) for i in range(52 * 7)]
        self.assertIsNone(m.seasonal_percentile(weeks, 52 * 4))
        self.assertEqual(m.seasonal_percentile(weeks, 52 * 6), 1.0)

    def test_surprise_needs_consensus(self):
        e = [random.Random(i).gauss(0, 1) for i in range(30)]
        self.assertIsNone(m.surprise(1, None, e)); self.assertIsNone(m.surprise(1, 0, e[:5])); self.assertEqual(m.surprise(0, 0, e), 0)

    def test_roll_and_negative_price(self):
        d = date(2020, 4, 20); chain = [('K', date(2020, 4, 21), -37.63), ('M', date(2020, 5, 19), 20.43), ('N', date(2020, 6, 22), 26.28)]
        self.assertEqual(m.front_next(chain, d)['front'], 'M')
        self.assertAlmostEqual(m.front_next(chain, d, roll_days=0)['spread'], -58.06)
        self.assertIsNone(m.front_next(chain[:1], d))

    def test_positioning_missing(self):
        self.assertIsNone(m.net_share(1, None, 5)); self.assertEqual(m.net_share(5, 5, 10), 0)
        self.assertIsNone(m.rolling_percentile([0.1] * 10, 9))

    def test_halt_is_not_zero_return(self):
        self.assertIsNone(m.abnormal_return([10, None], [1, 1])); self.assertEqual(m.abnormal_return([10, 10], [1, 1]), 0)

    def test_shrinkage_and_scores(self):
        cases = [('NME', 1)] * 40 + [('505b2', 0)] * 2
        self.assertGreater(m.shrunk_rate(cases, '505b2'), .8); self.assertIsNone(m.shrunk_rate(cases[:10], 'NME'))
        self.assertEqual(brier(1, 1), 0); self.assertTrue(math.isfinite(log_loss(0, 1)))
        self.assertIsNone(m.reliability([(.95, 1)])[0]['observed'])

    def test_scenarios_repeat_with_a_seed_and_abstain(self):
        ch = [(a, a) for a in self.series(200)]
        self.assertEqual(m.scenarios(ch, 10, 200), m.scenarios(ch, 10, 200))
        s = m.scenarios(ch, 10, 200); self.assertEqual(s[0], s[1])
        self.assertIsNone(m.scenarios(ch, 10, 200, labels=[0] * 190 + [1] * 10, state=1))

    def test_ensemble_weights(self):
        y = self.series(200); w = m.simplex_weights([y, [0] * 200], y)
        self.assertGreater(w[0], .9); self.assertAlmostEqual(sum(w), 1); self.assertGreaterEqual(min(w), 0)


@unittest.skipUnless(os.getenv('SC_KIT'), 'set SC_KIT to the private kit folder')
class Kit(unittest.TestCase):
    def test_hmm_matches_the_kit(self):
        from sc.research.run import load, volatility
        kit = Path(os.environ['SC_KIT']); want = json.loads((kit / 'data/results.json').read_text())
        got = {r['asset']: r for r in volatility(load(kit / 'data/sample'), '2023-01-01', '2026-01-01', '2023-01-01') if r['model'] == 'hmm'}
        for a, k in (('USDCAD', 'fx2'), ('WTI', 'wti')):
            self.assertAlmostEqual(got[a]['model_loss'], want[k]['mean_qlike_hmm'], 10)
            self.assertAlmostEqual(got[a]['baseline_loss'], want[k]['mean_qlike_20d'], 10)


if __name__ == '__main__':
    unittest.main()
