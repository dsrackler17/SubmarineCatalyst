"""Source rules for catalyst and CRL records. No network, no database."""
import copy
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sc import intake, lookup
from sc.adapters import Drift, OpenFDALetters

NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)
FILE = json.loads((Path(__file__).parents[1] / 'seed/crl_intake.json').read_text(encoding='utf-8'))


def letter(**kw):
    return dict(letter_date='04/23/2026', file_name='CRL_NDA1_20260423_Redacted.pdf', letter_type='COMPLETE RESPONSE', approval_status='Unapproved', company_name='Sample, Inc.', application_number=['NDA 1'],
                company_rep='A Person', approver_name='Another Person', text='COMPLETE RESPONSE\nPRODUCT QUALITY\nx\nFACILITY INSPECTIONS\non the FDA Form 483 prior to') | kw


def page(*rows):
    return json.dumps(dict(meta=dict(last_updated='2026-12-18'), results=list(rows))).encode()


class Rules(unittest.TestCase):
    def test_the_shipped_records_pass(self):
        for r in FILE['records']:
            intake.check(r, NOW)
        self.assertEqual([r['payload'].get('fda_meeting') for r in FILE['records']], ['none_disclosed', 'held', None, None])
        self.assertEqual([r['owner_confirmed'] is not None for r in FILE['records']], [True, True, False, False])

    def test_bad_records_are_refused(self):
        def bad(pattern, change, i=0):
            r = copy.deepcopy(FILE['records'][i]); change(r)
            with self.assertRaisesRegex(ValueError, pattern):
                intake.check(r, NOW)
        bad('regulator', lambda r: r['evidence'].update(url='https://sec.gov.example.com/x'))
        bad('regulator', lambda r: r['evidence'].update(url='http://www.sec.gov/x'))
        bad('location', lambda r: r.update(quoted_text=''))
        bad('future', lambda r: r['evidence'].update(published_at='2028-01-01T00:00:00Z'))
        bad('silence is unknown', lambda r: r['payload'].update(form_483=False))
        bad('needs a quote that names it', lambda r: r['payload'].update(form_483=True))
        bad('quote does not', lambda r: r['payload'].update(summary='A Form 483 was issued.'))
        bad('unexpected', lambda r: r['payload'].update(poa=90))
        bad('unknown deficiency', lambda r: r['payload'].update(deficiencies=['bad luck']))

    def test_worklist_counts_and_leads(self):
        rows = [dict(ticker='A', drug='x', date='2026-01-01', source_url='https://www.fda.gov/y'), dict(ticker='A', drug='X ', date='2026-01-01'), dict(ticker='B', drug='z', date='', source='BioPharmCatalyst', cmo_audit_flag='true')]
        w = intake.worklist(rows, 'pdufa_events')
        self.assertEqual([(x['lead'], x['form_483_claim']) for x in w], [('primary source named', ''), ('source named, not primary', 'yes')])


class Letters(unittest.TestCase):
    def test_parse(self):
        p = OpenFDALetters().parse(page(letter(), letter(letter_date='2026'), letter(file_name='../x.pdf'), letter(text='CLINICAL\nx', file_name='b.pdf'), *(letter(file_name=f'{i}.pdf') for i in range(40))))
        self.assertEqual((len(p.rows), len(p.rejects)), (42, 2))
        a, b = (r['payload'] for r in p.rows[:2])
        self.assertEqual((a['names_form_483'], a['sections'], b['names_form_483'], b['sections']), (True, ['PRODUCT QUALITY', 'FACILITY INSPECTIONS'], False, ['CLINICAL']))
        self.assertNotIn('Person', json.dumps(p.rows))  # names of staff are not stored

    def test_drift(self):
        with self.assertRaises(Drift):
            OpenFDALetters().parse(b'{"results": []}')


class Lookup(unittest.TestCase):
    def find(self, record, **answers):
        x = lookup.Lookup(client=object()); x.get = lambda url, params: answers.get({lookup.LABEL: 'label', lookup.DRUGS: 'drugs', lookup.LETTERS: 'letters', lookup.TRIALS: 'trials'}[url], {})
        return x.run([record])[0]

    def test_indication(self):
        r = dict(kind='indication', drug='D', claim="Cushing's Syndrome"); label = lambda s: dict(results=[dict(set_id='s', indications_and_usage=[s])])
        self.assertEqual(self.find(r, label=label('D is indicated for endogenous Cushing syndrome.'))['result'], 'supported')
        self.assertEqual(self.find(r, label=label('D is indicated for ovarian cancer.'))['result'], 'differs')
        self.assertEqual(self.find(r)['result'], 'nothing found')

    def test_dates_must_match(self):
        r = dict(kind='crl', drug='D', company='Sample', date='2026-04-23', claim='CRL')
        self.assertEqual(self.find(r, letters=dict(results=[letter()]))['result'], 'supported')
        self.assertEqual(self.find({**r, 'date': '2026-04-24'}, letters=dict(results=[letter()]))['result'], 'date differs')


if __name__ == '__main__':
    unittest.main()
