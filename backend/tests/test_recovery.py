"""CRL recovery: reading letters, open cases, pooling, and the tests a model must pass."""
import unittest
from datetime import date, datetime, timezone

import numpy as np

from sc.research import crl_data as cd, crl_recovery as cr, forward

OPEN = 'NDA 1\nDear X:\nWe have determined that we cannot approve this application in its present form. Our reasons follow.\n'
ROUTINE = '\nPRESCRIBING INFORMATION\nWe reserve comment.\nSAFETY UPDATE\nInclude data from all nonclinical and clinical studies.\n'


def letter(body, n='NDA 200001', day='03/01/2025', **kw):
    return dict(letter_date=day, letter_type='COMPLETE RESPONSE', application_number=[n], file_name=n + day, company_name=n, text=OPEN + body + ROUTINE, **kw)


def approved(*days):
    return dict(submissions=[dict(submission_type='ORIG', submission_number='1', submission_status='AP', submission_status_date=d) for d in days])


def sim(n=400, seed=5):
    """Letters with known rates: facility-only is approved three times as fast."""
    rng, rows = np.random.default_rng(seed), []
    for i in range(n):
        fac = i % 2 == 0
        t, c = rng.exponential(1 / (.06 if fac else .02)), rng.uniform(3, 30)
        flags = dict(quality=False, facility=fac, nonclinical=False, clinical=not fac, human_factors=False, new_trial=False, prior_crl=False, biologic=False)
        rows.append(dict(application=str(i), company=str(i), letter_date='2024-01-01', months=min(t, c), approved=bool(t < c), category='facility only' if fac else 'clinical, no manufacturing', **flags))
    return rows


class Letters(unittest.TestCase):
    def test_reasons_are_read_from_sections(self):
        c = cd.classify(letter('PRODUCT QUALITY\nx\nNONCLINICAL\ny\nFACILITY INSPECTIONS\nz')['text'])
        self.assertEqual([k for k in cd.HEADS if c[k]], ['quality', 'facility', 'nonclinical'])
        self.assertEqual(cd.category(c), 'manufacturing and nonclinical')

    def test_prose_without_a_heading_is_read(self):
        self.assertTrue(cd.classify(letter('There is a lack of substantial evidence of effectiveness. You should conduct at least one additional adequate trial.')['text'])['new_trial'])
        self.assertTrue(cd.classify(letter('Satisfactory resolution of the observations is required at the drug product manufacturing site.')['text'])['facility'])

    def test_requests_for_a_study_in_either_word_order(self):
        for s, x in (('A second adequate and well-controlled study is necessary.', True), ('You may do so by conducting a new PK study in humans.', True), ('The new study was reviewed.', False), ('You submitted a second study.', False)):
            self.assertEqual(cd.classify(letter('CLINICAL\nReason one. ' + s)['text'])['new_trial'], x, s)

    def test_routine_and_non_approval_comments_are_not_reasons(self):
        c = cd.classify(letter('FACILITY INSPECTIONS\nx\nADDITIONAL COMMENTS\nPRODUCT QUALITY\nnot a reason')['text'])
        self.assertEqual([k for k in cd.HEADS if c[k]], ['facility'])
        self.assertIsNone(cd.classify(letter('(b) (4)')['text']))

    def test_cohort_rules(self):
        q, through = 'PRODUCT QUALITY\nx', date(2026, 1, 1)
        ls = [letter(q), letter(q, day='06/01/2025'), letter(q, 'NDA 200002', '03/01/2019'), letter(q, 'NDA 200003'), letter(q, 'NDA 200004/S-002'), letter(q, 'BL 125001'), letter(q, 'NDA 200005')]
        rows, skip = cd.build(ls, {'NDA200003': approved('20250901'), 'NDA200005': approved('20250301')}, through)
        self.assertEqual([(r['application'], r['approved'], round(r['months'], 1)) for r in rows], [('NDA200001', False, 10.1), ('NDA200003', True, 6.0)])
        self.assertEqual(sum(skip.values()), 5); self.assertIn('before 2024: published only if later approved', skip)

    def test_resubmission_dates(self):
        t = 'We acknowledge your amendment dated October 16, 2024, which constituted a complete response to our September 30, 2024, action letter.'
        self.assertEqual(cd.resubmitted(t), (date(2024, 10, 16), date(2024, 9, 30))); self.assertTrue(cd.prior(t)); self.assertIsNone(cd.resubmitted('no dates'))


class Model(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = sim(); cls.fit = cr.posterior(cls.rows, chains=4, warm=300, keep=200)

    def test_recovers_known_rates_with_open_cases(self):
        self.assertLess(self.fit['rhat'], 1.1)
        for r, rate in ((self.rows[0], .06), (self.rows[1], .02)):
            p = cr.predict(self.fit, [r], 12)[:, 0]; lo, hi = np.quantile(p, (.01, .99))
            self.assertTrue(lo < 1 - np.exp(-12 * rate) < hi, (rate, lo, hi))

    def test_open_cases_are_not_failures(self):
        young = [dict(r, months=min(r['months'], 1.), approved=r['approved'] and r['months'] <= 1) for r in self.rows]
        share = sum(r['approved'] for r in young) / len(young)
        p = cr.predict(cr.posterior(young, chains=4, warm=300, keep=200), young[:2], 12).mean()
        self.assertGreater(p, 3 * share)

    def test_small_group_is_pulled_in_and_new_group_is_wider(self):
        odd = [dict(self.rows[1], application='x%d' % i, category='rare', months=1., approved=True) for i in range(2)]
        f = cr.posterior(self.rows + odd, chains=4, warm=300, keep=200)
        self.assertLess(cr.predict(f, odd[:1], 12).mean(), .8)
        width = lambda c: np.diff(np.quantile(cr.predict(f, [dict(self.rows[1], category=c)], 12), (.1, .9)))[0]
        self.assertGreater(width('never seen'), width('clinical, no manufacturing'))

    def test_past_forecasts_cannot_see_later_approvals(self):
        r = dict(self.rows[0], letter_date='2024-06-01', months=10., approved=True, tentative=False)
        a = cr.as_of([r, dict(r, letter_date='2025-06-01')], date(2024, 12, 1))
        self.assertEqual((len(a), a[0]['approved'], round(a[0]['months'])), (1, False, 6))

    def test_kaplan_meier(self):
        rows = [dict(months=m, approved=a) for m, a in ((2, True), (4, False), (8, True), (20, False))]
        self.assertEqual(cr.kaplan_meier(rows, (6, 12, 24)), {6: .25, 12: .625, 24: None})

    def test_gates_need_every_condition(self):
        good = dict(n=200, approved=80, gain=.02, gain_95=[.01, .03], mean_forecast=.4, observed=.41, median_width_80=.2)
        self.assertTrue(all(cr.gates(good, True, True).values()))
        self.assertFalse(all(cr.gates(good).values())); self.assertFalse(any(cr.gates(dict(n=0)).values()))
        for k, v in dict(n=90, approved=10, gain=.001, gain_95=[-.01, .03], mean_forecast=.6, median_width_80=.4).items():
            self.assertFalse(all(cr.gates({**good, k: v}, True, True).values()), k)

    def test_live_outcomes(self):
        f = lambda s: dict(subject=s, target=cr.TARGET, issued_at='2026-01-01T00:00:00+00:00', horizon_end='2027-01-01T00:00:00+00:00')
        ap = {'NDA1': approved('20260601'), 'NDA2': None, 'NDA3': approved('20250601')}
        self.assertEqual([(o['subject'], o['value']) for o in cr.outcomes([f('NDA1'), f('NDA2')], ap, date(2026, 7, 1))], [('NDA1', 1)])
        self.assertEqual([(o['subject'], o['value']) for o in cr.outcomes([f('NDA2'), f('NDA3')], ap, date(2027, 2, 1))], [('NDA2', 0), ('NDA3', 0)])


class Forward(unittest.TestCase):
    def test_forecast_first_outcome_later(self):
        from datetime import timedelta
        pts = [((date(2026, 1, 1) + timedelta(i)).isoformat(), 1.3 + .001 * (i % 7)) for i in range(300)]
        now = datetime(2026, 10, 27, 22, tzinfo=timezone.utc)
        done, f = forward.plan(pts, [], now)
        self.assertEqual((done, f['inputs']['last_observed']), ([], '2026-10-27')); self.assertGreater(f['estimate'], 0)
        self.assertEqual(forward.plan(pts, [f], now), ([], None))
        done, g = forward.plan(pts + [('2026-10-28', 1.31)], [f], now + timedelta(days=1))
        self.assertEqual((done[0]['label'], g['inputs']['last_observed']), ('2026-10-28', '2026-10-28'))
        late = dict(f, issued_at='2026-10-29T00:00:00+00:00')
        self.assertEqual(forward.plan(pts + [('2026-10-28', 1.31)], [late], now + timedelta(days=2))[0], [])
        self.assertIsNone(forward.plan(pts, [], now + timedelta(days=30))[1])


if __name__ == '__main__':
    unittest.main()
