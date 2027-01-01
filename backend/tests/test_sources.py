"""Adapters, HTTP behaviour, release timing. Offline: every response is a small fixture."""
import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock
from urllib.error import URLError

from sc import adapters as ad, feeds, jobs
from sc.calendars import archived_schedule, petroleum_release
from sc.http import BudgetExceeded, Client, RetryLater, SourceError, redact, retry_after

NOW = datetime(2026, 7, 10, 12, tzinfo=timezone.utc)


def client(replies, host='h.example', **kw):
    log = dict(urls=[], sleeps=[])
    it = iter(replies)

    def transport(url, headers, timeout):
        log['urls'].append(url)
        r = next(it)
        if isinstance(r, Exception):
            raise r
        return r
    c = Client([host], transport=transport, sleep=log['sleeps'].append, rand=lambda: 1.0, now=lambda: NOW, **kw)
    return c, log


def boc(obs):
    return json.dumps({'seriesDetail': {k: {'label': v + '/CAD'} for k, v in ad.BankOfCanada.SERIES.items()}, 'observations': obs}).encode()


class Recorder:
    def __init__(self): self.rows, self.q, self.runs, self.cp = [], [], [], None
    def checkpoint(self, s): return self.cp
    def ingest(self, s, kind, rows, raw): self.rows += rows; return dict(new=len(rows), unchanged=0, rejected=0)
    def quarantine(self, *a): self.q.append(a)
    def run(self, r): self.runs.append(r)


class Http(unittest.TestCase):
    def test_backoff_then_success(self):
        c, log = client([URLError('x'), (503, {}, b''), (200, {}, b'ok')])
        self.assertEqual(c.get('https://h.example/a')[0], b'ok')
        self.assertEqual([s for s in log['sleeps'] if s != .25], [1.0, 2.0])

    def test_retry_after_seconds_and_date(self):
        self.assertEqual(retry_after('7', NOW), 7)
        self.assertEqual(retry_after('Fri, 10 Jul 2026 12:00:30 GMT', NOW), 30)
        self.assertIsNone(retry_after('soon', NOW))
        c, log = client([(429, {'Retry-After': '9'}, b''), (200, {}, b'')])
        c.get('https://h.example/a')
        self.assertIn(9, log['sleeps'])

    def test_long_retry_after_is_deferred(self):
        c, _ = client([(429, {'Retry-After': '3600'}, b'')])
        with self.assertRaises(RetryLater) as e:
            c.get('https://h.example/a')
        self.assertEqual(e.exception.at, NOW + timedelta(hours=1))

    def test_outage_budget_host_and_redaction(self):
        c, _ = client([TimeoutError()] * 5)
        with self.assertRaises(RetryLater):
            c.get('https://h.example/a')
        c, _ = client([(200, {}, b'')] * 3, budget=2)
        c.get('https://h.example/a'); c.get('https://h.example/a')
        with self.assertRaises(BudgetExceeded):
            c.get('https://h.example/a')
        for bad in ('http://h.example/a', 'https://evil.example/a'):
            with self.assertRaises(SourceError):
                c.get(bad)
        self.assertEqual(redact('https://x/?api_key=SECRET&a=1'), 'https://x/?api_key=REDACTED&a=1')

    def test_client_error_is_not_retried(self):
        c, _ = client([(403, {}, b'')])
        with self.assertRaises(SourceError):
            c.get('https://h.example/a', {'api_key': 'SECRET'})
        self.assertEqual(c.requests, 1)


class Parsers(unittest.TestCase):
    def test_boc_missing_stays_missing_and_zero_rate_is_rejected(self):
        good = [{'d': f'2026-06-{d:02}', 'FXUSDCAD': {'v': '1.36'}, 'FXEURCAD': {'v': '1.5'}, 'FXJPYCAD': {'v': '0.009'}} for d in range(1, 20)]
        p = ad.BankOfCanada().parse(boc(good + [{'d': '2026-06-20', 'FXUSDCAD': {'v': ''}, 'FXEURCAD': {'v': '0'}}]))
        self.assertEqual(len(p.rejects), 1)
        self.assertEqual([r['value'] for r in p.rows if r['observed'] == '2026-06-20'], [None])

    def test_inverted_pair_is_drift(self):
        j = json.loads(boc([])); j['seriesDetail']['FXUSDCAD']['label'] = 'CAD/USD'
        with self.assertRaises(ad.Drift):
            ad.BankOfCanada().parse(json.dumps(j).encode())

    def eia(self, s, rows):
        return ad.EIA().parse(json.dumps({'response': {'total': str(len(rows)), 'data': rows}}).encode(), s, 'https://api.eia.gov/v2/x')

    def test_negative_wti_is_valid_but_negative_stocks_are_not(self):
        row = lambda s, v, u: {'period': '2020-04-20', 'series': s, 'value': v, 'units': u}
        page, _ = self.eia('RWTC', [row('RWTC', '-36.98', '$/BBL'), row('RWTC', '0', '$/BBL'), row('RWTC', None, '$/BBL')])
        self.assertEqual([r['value'] for r in page.rows], [-36.98, 0.0, None])
        page, _ = self.eia('WCESTUS1', [row('WCESTUS1', '-1', 'MBBL')] + [row('WCESTUS1', '400000', 'MBBL')] * 20)
        self.assertEqual(len(page.rejects), 1)

    def test_unit_change_is_drift(self):
        with self.assertRaises(ad.Drift):
            self.eia('WCESTUS1', [{'period': '2026-01-02', 'series': 'WCESTUS1', 'value': '400', 'units': 'MMBBL'}])

    def test_fred_keeps_vintages_and_waits_for_day_only_release(self):
        o = lambda rt, v: {'realtime_start': rt, 'realtime_end': '9999-12-31', 'date': '2026-05-01', 'value': v}
        p, _ = ad.FRED().parse(json.dumps({'count': 3, 'observations': [o('2026-06-05', '100'), o('2026-07-03', '90'), o('2026-07-10', '95')]}).encode(), 'PAYEMS', NOW)
        self.assertEqual([(r['release'], r['value']) for r in p.rows], [('2026-06-05', 100.0), ('2026-07-03', 90.0)])
        self.assertEqual(p.rows[0]['published_at'], '2026-06-06T04:00:00+00:00')
        self.assertNotIn('api_key', json.dumps(p.rows))

    def test_sec_amendment_and_original_are_separate(self):
        cols = dict(accessionNumber=['0000000001-26-000002', '0000000001-26-000001'], filingDate=['2026-05-20', '2026-05-01'], reportDate=['2026-03-31'] * 2,
                    acceptanceDateTime=['2026-05-20T20:05:00.000Z', '2026-05-01T20:05:00.000Z'], form=['10-Q/A', '10-Q'], primaryDocument=['a.htm', 'b.htm'], items=['', ''])
        p = ad.SEC(['1']).parse_submissions(json.dumps({'filings': {'recent': cols}}).encode(), '0000000001', 'u')
        self.assertEqual([r['payload']['form'] for r in p.rows], ['10-Q/A', '10-Q'])
        self.assertEqual(len({r['key'] for r in p.rows}), 2)
        self.assertTrue(p.rows[0]['url'].startswith('https://www.sec.gov/Archives/edgar/data/1/000000000126000002/'))

    def test_registry_month_stays_a_month(self):
        s = {'protocolSection': {'identificationModule': {'nctId': 'NCT00000001'}, 'sponsorCollaboratorsModule': {'leadSponsor': {'name': 'X'}},
                                 'statusModule': {'overallStatus': 'RECRUITING', 'lastUpdatePostDateStruct': {'date': '2026-07-01'}, 'primaryCompletionDateStruct': {'date': '2026-10', 'type': 'ESTIMATED'}}}}
        r = ad.ClinicalTrials().parse(json.dumps({'studies': [s]}).encode(), NOW).rows[0]
        self.assertEqual(r['payload']['primary_completion'], {'date': '2026-10', 'type': 'ESTIMATED'})
        self.assertIn('never a regulatory', r['payload']['meaning'])

    def test_registry_pagination(self):
        c, log = client([(200, {}, b'{"studies":[],"nextPageToken":"T2"}'), (200, {}, b'{"studies":[]}')], host='clinicaltrials.gov')
        self.assertEqual(len(list(ad.ClinicalTrials(['NCT00000001']).pages(c))), 2)
        self.assertIn('pageToken=T2', log['urls'][1])

    def test_openfda_supplement_is_not_an_original(self):
        sub = lambda t, n: {'submission_type': t, 'submission_number': n, 'submission_status': 'AP', 'submission_status_date': '20260102'}
        p = ad.OpenFDA().parse(json.dumps({'results': [{'application_number': 'NDA000001', 'submissions': [sub('ORIG', '1'), sub('SUPPL', '1')]}]}).encode())
        self.assertEqual([r['payload']['kind'] for r in p.rows], ['original', 'supplement'])
        self.assertEqual(len({r['key'] for r in p.rows}), 2)
        self.assertNotIn('published_at', p.rows[0])


class Calendar(unittest.TestCase):
    def test_holiday_weeks_shift(self):
        at = lambda y, m, d: petroleum_release(date(y, m, d))[0].strftime('%a %Y-%m-%d %H:%M')
        self.assertEqual(at(2026, 6, 5), 'Wed 2026-06-10 10:30')
        self.assertEqual(at(2026, 5, 22), 'Thu 2026-05-28 12:00')   # Memorial Day
        self.assertEqual(at(2024, 12, 27), 'Thu 2025-01-02 12:00')  # New Year's Day on Wednesday
        self.assertEqual(at(2026, 11, 20), 'Wed 2026-11-25 10:30')  # Thanksgiving is later in the week

    def test_rule_agrees_with_the_archived_official_schedule(self):
        o = archived_schedule(); self.assertEqual(len(o), 13)
        for w, t in o.items(): self.assertEqual(petroleum_release(w), (t, 'rule'))
        for w in (date(2026, 1, 2) + timedelta(7 * i) for i in range(104)):   # no delay that EIA does not list
            if w not in o: self.assertEqual(petroleum_release(w)[0].weekday(), 2, w)

    def test_official_schedule_wins(self):
        t = datetime(2026, 12, 28, 17, tzinfo=timezone.utc)
        self.assertEqual(petroleum_release(date(2026, 12, 18), {date(2026, 12, 18): t}), (t, 'official'))


class FreeFeeds(unittest.TestCase):
    HEAD = b'Date,"2 Yr","10 Yr"\n'

    def test_treasury_missing_and_moved_columns(self):
        t = ad.Treasury(); k = 'daily_treasury_yield_curve'
        p = t.parse(self.HEAD + b'12/31/2026,4.98,5.21\n12/30/2026,N/A,5.06\n', k, 2026)
        self.assertEqual([(r['series'], r['observed'], r['value']) for r in p.rows][2:], [('ust.2y', '2026-12-30', None), ('ust.10y', '2026-12-30', 5.06)])
        for bad in (b'Date,"2 Year"\n12/31/2026,4.98\n', b'<html>busy</html>', self.HEAD):
            with self.assertRaises(ad.Drift): t.parse(bad, k, 2026)
        with self.assertRaises(ad.Drift): t.parse(self.HEAD + b'12/31/2026,498,521\n', k, 2026)

    def test_treasury_new_year_without_a_file(self):
        body = lambda c: b'Date,' + c + b'\n01/02/2026,4.1\n'
        def go(now, replies):
            log = iter(replies); c = Client(['home.treasury.gov'], transport=lambda *a: next(log), sleep=lambda s: None, now=lambda: now)
            s = Recorder(); s.cp = {'through': '2026-12-31'}; return jobs.run(ad.Treasury(), s, c)
        ok = [(200, {}, b'Date,"2 Yr","10 Yr"\n12/31/2026,4.98,5.21\n'), (200, {}, b'Date,"10 YR"\n12/31/2026,3.01\n'), (404, {}, b'')]
        self.assertEqual(go(datetime(2027, 1, 1, tzinfo=timezone.utc), ok)['status'], 'ok')
        with mock.patch('sys.stderr'): self.assertEqual(go(datetime(2027, 3, 1, tzinfo=timezone.utc), ok)['status'], 'failed')

    def bls(self, **kw):
        one = lambda s, v: dict(seriesID=s, data=[dict(year='2025', period='M10', value='-', footnotes=[{'code': 'X'}]), dict(year='2025', period='M11', value=v, footnotes=[{'code': 'P'}]), dict(year='2025', period='M13', value=v, footnotes=[{}])])
        return json.dumps(dict(status='REQUEST_SUCCEEDED', message=[], Results=dict(series=[one(s, '4.5') for s in ad.BLS.SERIES])) | kw).encode()

    def test_bls_gap_limit_and_wrong_series(self):
        p = ad.BLS().parse(self.bls())
        self.assertEqual([(r['observed'], r['value']) for r in p.rows[:2]], [('2025-10-01', None), ('2025-11-01', 4.5)]); self.assertEqual(len(p.rows), 6)
        self.assertIn('preliminary', p.rows[1]['confidence_reason'])
        with self.assertRaises(ad.RetryLater): ad.BLS().parse(self.bls(status='REQUEST_NOT_PROCESSED', message=['daily threshold reached']))
        for kw in (dict(status='REQUEST_FAILED'), dict(Results=dict(series=[]))):
            with self.assertRaises(ad.Drift): ad.BLS().parse(self.bls(**kw))

    def test_bls_sends_one_request(self):
        sent = []
        def tr(url, headers, timeout, data=None): sent.append((headers['Content-Type'], json.loads(data))); return 200, {}, self.bls()
        self.assertEqual(jobs.run(ad.BLS(), Recorder(), Client(['api.bls.gov'], transport=tr, now=lambda: NOW))['status'], 'ok')
        self.assertEqual((len(sent), sent[0][1]['seriesid'], sent[0][1]['startyear']), (1, list(ad.BLS.SERIES), '2017'))

    def test_position_report_time_is_late_not_early(self):
        from sc.research.macro_public import cot_release
        self.assertEqual(cot_release(date(2022, 6, 7)).strftime('%a %F %H:%M'), 'Fri 2022-06-10 15:30')
        self.assertGreater(cot_release(date(2022, 11, 22)).date(), date(2022, 11, 25))


class Jobs(unittest.TestCase):
    def setUp(self):
        self.err = mock.patch('sys.stderr'); self.err.start(); self.addCleanup(self.err.stop)

    def test_missing_key_disables_only_that_source(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            s = Recorder()
            r = jobs.run(ad.EIA(), s)
            self.assertEqual((r['status'], r['requests']), ('disabled', 0))
            c, _ = client([(200, {}, boc([]))], host='www.bankofcanada.ca')
            self.assertEqual(jobs.run(ad.BankOfCanada(), s, c)['status'], 'ok')

    def test_outage_records_next_retry_and_stores_nothing(self):
        s = Recorder(); c, _ = client([URLError('down')] * 5, host='www.bankofcanada.ca')
        r = jobs.run(ad.BankOfCanada(), s, c)
        self.assertEqual((r['status'], s.rows), ('failed', []))
        self.assertEqual(r['next_retry_at'], (NOW + timedelta(minutes=30)).isoformat())

    def test_drift_is_quarantined(self):
        s = Recorder(); c, _ = client([(200, {}, b'{"renamed":1}')], host='www.bankofcanada.ca')
        self.assertEqual(jobs.run(ad.BankOfCanada(), s, c)['status'], 'failed')
        self.assertTrue(s.q[0][1].startswith('schema_drift'))

    def test_budget_keeps_checkpoint(self):
        rows = lambda n: json.dumps({'response': {'total': '9000', 'data': [{'period': f'2026-01-{i + 1:02}', 'series': 'RWTC', 'value': '1', 'units': '$/BBL'} for i in range(n)]}}).encode()
        with mock.patch.dict(os.environ, {'EIA_API_KEY': 'k'}):
            s = Recorder(); c, _ = client([(200, {}, rows(5))], host='api.eia.gov', budget=1)
            r = jobs.run(ad.EIA(), s, c)
        self.assertEqual((r['status'], r['checkpoint']), ('partial', {'RWTC': '2026-01-05'}))

    def test_sec_resumes_after_its_budget(self):
        empty = lambda: [(200, {}, json.dumps({'filings': {'recent': {k: [] for k in ('accessionNumber', 'filingDate', 'reportDate', 'acceptanceDateTime', 'form', 'primaryDocument')}}}).encode()), (200, {}, b'{"facts":{}}')]
        with mock.patch.dict(os.environ, {'SEC_USER_AGENT': 'Example contact@example.test'}):
            s = Recorder(); seen = []
            for _ in range(3):
                c, log = client(empty() * 2, host='data.sec.gov', budget=2)
                r = jobs.run(ad.SEC(['1', '2', '3']), s, c); s.cp = r['checkpoint']
                seen.append(log['urls'][0][-6:-5])
        self.assertEqual(seen, ['1', '2', '3'])

    def test_raw_folder_may_not_be_in_web_root(self):
        with mock.patch.dict(os.environ, {'SC_RAW_DIR': str(jobs.REPO / 'raw')}), self.assertRaises(SystemExit):
            jobs.raw_dir()


class Gated(unittest.TestCase):
    FIX = {
        'consensus': 'CPI,2026-06,0.2,percent,2026-07-09T12:00:00Z,2026-07-14T12:30:00Z',
        'futures_chain': 'CLQ26,2026-07-01,2026-07-21,-1.5,USD per barrel,2026-07-01T20:00:00Z',
        'noaa_forecast_archive': 'US,2026-01-10,30.5,2026-01-03T12:00:00Z',
        'usda_crop_condition': 'CORN,2026-06-28,70,2026-06-29T20:00:00Z',
        'equity_history': 'iss_x,2026-06-01,10.5,100,0,0,2026-06-01T21:00:00Z',
        'issuer_news': 'iss_x,2026-06-01T11:00:00Z,https://example.org/a,Headline'}

    def test_every_feed_parses_its_fixture_and_is_off(self):
        self.assertEqual(set(self.FIX), set(feeds.FEEDS))
        with tempfile.TemporaryDirectory() as d:
            for n, line in self.FIX.items():
                body = (','.join(feeds.FEEDS[n]['columns']) + '\n' + line + '\n').encode()
                self.assertEqual(len(feeds.parse(n, body).rows), 1, n)
                self.assertFalse(feeds.licence_ok(n, d)[0], n)
                with self.assertRaises(ad.Drift):
                    feeds.parse(n, b'wrong,header\n1,2\n')

    def test_expired_or_partial_licence_stays_off(self):
        base = dict(agreement='A-1', reviewed_by='x', reviewed_on='2026-01-01', expires_on='2999-01-01', display_permitted=True)
        with tempfile.TemporaryDirectory() as d:
            for change, want in (({}, True), ({'expires_on': '2020-01-01'}, False), ({'display_permitted': False}, False), ({'agreement': ''}, False)):
                with open(d + '/consensus.licence.json', 'w') as h:
                    json.dump({**base, **change}, h)
                self.assertEqual(feeds.licence_ok('consensus', d)[0], want, change)

    def test_consensus_after_release_is_rejected(self):
        body = ','.join(feeds.FEEDS['consensus']['columns']) + '\nCPI,2026-06,0.2,percent,2026-07-15T00:00:00Z,2026-07-14T12:30:00Z\n'
        self.assertEqual(len(feeds.parse('consensus', body.encode()).rejects), 1)


if __name__ == '__main__':
    unittest.main()
