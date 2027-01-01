"""Schema, entitlement and history tests on a throwaway Postgres. Skipped when
Postgres server binaries are not installed."""
import glob
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from sc import biotech
from sc.store import Store, StoreError

HERE = Path(__file__).parents[1]
DB = HERE / 'demo/db.sh'
U = {k: f'00000000-0000-4000-8000-00000000000{i}' for i, k in enumerate(('paid', 'expired', 'free', 'admin'), 1)}
API = {'sc_event_changes': 'public.sc_event_changes()', 'sc_macro_series': "public.sc_macro_series(array['t'])", 'sc_report_issue': "public.sc_report_issue('e','long enough reason')",
       'sc_review_queue': 'public.sc_review_queue()', 'sc_review_decide': "public.sc_review_decide(1,'reject','because')"}
ENV, DIR = {}, None


def setUpModule():
    global DIR
    if not (glob.glob('/usr/lib/postgresql/*/bin/initdb') or shutil.which('initdb')):
        raise unittest.SkipTest('no Postgres server')
    top = tempfile.mkdtemp(prefix='sc-test-'); os.chmod(top, 0o755); DIR = top + '/c'
    ENV.update(PGHOST=DIR, PGPORT='54377', PGUSER='sc_owner', PGDATABASE='postgres')
    subprocess.run([DB, 'start', DIR], check=True, env={**os.environ, 'SC_DEMO_PORT': '54377'}, stdout=subprocess.DEVNULL)


def tearDownModule():
    if DIR:
        subprocess.run([DB, 'stop', DIR], check=True); shutil.rmtree(Path(DIR).parent)


def q(sql, role='sc_owner', user=None):
    return Store(role, ENV).sql((f"select set_config('request.jwt.claim.sub','{user}',false) \\gset x\n" if user else '') + sql)


def as_(who, sql):
    return q(sql, 'anon' if who == 'anon' else 'authenticated', U.get(who))


def obs(value, pub=None, observed='2026-01-02', series='t'):
    r = dict(series=series, observed=observed, value=value, units='USD', url='https://example.org/x', payload={'v': value}, parser_version='p1', locator='row 1')
    return r | ({'published_at': pub} if pub else {})


def send(*rows, source='fix'):
    return Store(env=ENV).ingest(source, 'observation', list(rows), 'a' * 64)


EV = dict(url='https://example.org/8k', locator='Item 8.01', published_at='2026-01-05T12:00:00Z')


def candidate(key, a, b, event='evt1', **kw):
    p = dict(event_key=event, issuer_key='iss_a', asset_key='ast_a', indication_key='ind_a', application_key=None, cycle='1', event_type='pdufa', target_from=a, target_to=b, basis='company_guided') | kw
    return Store(env=ENV).call('submit_candidate', dict(kind='event', origin='llm', dedupe_key=key, payload=p, parser_version='p1'))


def decide(cid, action='approve', evidence=EV, who='admin'):
    e = "'" + json.dumps(evidence) + "'::jsonb" if evidence else 'null'
    return as_(who, f"select public.sc_review_decide({cid},'{action}','checked against source',{e});")


class Base(unittest.TestCase):
    def denied(self, pattern, fn, *a):
        with self.assertRaisesRegex(StoreError, pattern):
            fn(*a)


class Access(Base):
    def test_matrix(self):
        for fn, call in API.items():
            admin_only = 'review' in fn
            for who in ('anon', 'free', 'expired') + (('paid',) if admin_only else ()):
                with self.subTest(fn=fn, who=who):
                    self.denied('permission denied' if who == 'anon' else 'Administrator required' if admin_only else 'Subscription required', as_, who, f'select {call};')
        self.assertEqual(json.loads(as_('paid', 'select public.sc_event_changes(now());')), [])
        self.assertIn('candidates', as_('admin', 'select public.sc_review_queue();'))

    def test_unsigned_but_authenticated_role_is_refused(self):
        self.denied('Subscription required', q, 'select public.sc_event_changes();', 'authenticated')

    def test_private_schema_is_private(self):
        for who in ('anon', 'paid', 'admin'):
            self.denied('permission denied for schema', as_, who, 'select * from sc_lab.evidence;')

    def test_worker_can_only_call_its_functions(self):
        for sql in ('select * from sc_lab.evidence;', "insert into sc_lab.quarantine(source,reason,rows) values('x','x',1);", 'select sc_lab.access();', 'select * from public.profiles;', 'select * from public.pdufa_events;'):
            self.denied('permission denied', q, sql, 'sc_worker')

    def test_every_table_has_rls_and_no_public_grant(self):
        self.assertEqual(q("select count(*) from pg_class c join pg_namespace n on n.oid=relnamespace where nspname='sc_lab' and relkind='r' and not relrowsecurity;"), '0')
        self.assertEqual(q("select count(*) from information_schema.role_table_grants where table_schema='sc_lab' and grantee<>'sc_owner';"), '0')
        self.assertEqual(q("select count(*) from pg_proc p join pg_namespace n on n.oid=pronamespace where nspname='sc_lab' and has_function_privilege('anon',p.oid,'execute');"), '0')


class History(Base):
    def test_repeat_revert_zero_and_missing(self):
        for v, want in ((0, 'new'), (0, 'unchanged'), (None, 'new'), (None, 'unchanged'), (-37.63, 'new'), (0, 'new')):
            self.assertEqual(send(obs(v, series='rev'))[want], 1, v)
        self.assertEqual(q("select string_agg(coalesce(value::text,'missing'),',' order by known_at) from sc_lab.observation where series='rev';"), '0,missing,-37.63,0')

    def test_late_revision_leaves_old_snapshot_alone(self):
        send(obs(1, '2026-01-03T00:00:00Z', series='late')); at = q('select clock_timestamp();')
        snap = lambda t: q(f"select value from sc_lab.snapshot('{t}') where series='late';")
        send(obs(2, '2026-02-03T00:00:00Z', series='late'))
        send(obs(9, '2026-01-20T00:00:00Z', series='late'))  # an older vintage that arrives last
        self.assertEqual((snap(at), snap('2999-01-01')), ('1', '2'))
        self.assertEqual(q("select value from sc_lab.public_reconstruction('2026-01-25Z') where series='late';"), '9')

    def test_future_dated_rows_are_quarantined(self):
        self.assertEqual(send(obs(1, '2999-01-01T00:00:00Z', series='fut'))['rejected'], 1)
        self.assertEqual(q("select count(*) from sc_lab.observation where series='fut';"), '0')

    def test_bad_row_rolls_back_its_batch(self):
        with self.assertRaises(StoreError): send(obs(1, series='atom'), {**obs(2, series='atom', observed='2026-01-03'), 'url': 'http://insecure'})
        self.assertEqual(q("select count(*) from sc_lab.observation where series='atom';"), '0')

    def test_nothing_is_edited_even_by_the_owner(self):
        send(obs(1, series='fix1'))
        for t in ('evidence', 'observation', 'job_run'):
            Store(env=ENV).run(dict(source='s', started_at='2026-01-01Z', status='ok'))
            for sql in (f'delete from sc_lab.{t};', f'truncate sc_lab.{t} cascade;'):
                self.denied('Append a new revision', q, sql)
        self.denied('Append a new revision', q, 'update sc_lab.observation set value=5;')

    def test_records_revert(self):
        rec = lambda s: Store(env=ENV).ingest('reg', 'record', [dict(key='NCT1_%', url='https://example.org', payload={'s': s}, parser_version='p')], 'a' * 64)
        self.assertEqual([rec(s)['new'] for s in ('A', 'A', 'B', 'A')], [1, 0, 1, 1])


class Forecasts(Base):
    def issue(self, subject='s1', **kw):
        f = dict(subject=subject, target='approval', model_version='m1', input_cutoff='2026-01-01Z', horizon_end=(date.today() + timedelta(30)).isoformat(), record_kind='live', probability=0.8, inputs={}) | kw
        return Store(env=ENV).call('issue_forecast', f)

    def test_issue_time_is_stamped_and_frozen(self):
        i = self.issue(issued_at='2020-01-01Z', input_cutoff='2019-01-01Z')
        self.assertEqual(q(f"select issued_at>now()-interval '1 minute' from sc_lab.forecast where id={i};"), 't')
        self.denied('Append a new revision', q, 'update sc_lab.forecast set probability=0.9;')

    def test_scale_and_horizon(self):
        with self.assertRaisesRegex(StoreError, 'probability_check'): self.issue('s2', probability=80)
        with self.assertRaisesRegex(StoreError, 'check constraint'): self.issue('s2', horizon_end='2026-01-02Z')

    def test_no_live_forecast_after_outcome(self):
        h = (date.today() + timedelta(30)).isoformat(); self.issue('s3', horizon_end=h)
        Store(env=ENV).call('record_outcome', dict(subject='s3', target='approval', horizon_end=h, label='approved', evidence={**EV, 'source': 'fda', 'key': 'k', 'payload': {}, 'parser_version': 'p'}))
        with self.assertRaisesRegex(StoreError, 'Outcome already recorded'): self.issue('s3', horizon_end=h)
        self.issue('s3', horizon_end=h, record_kind='reconstructed')
        self.assertEqual(q("select string_agg(record_kind||probability,',' order by id) from sc_lab.forecast where subject='s3';"), 'live0.8,reconstructed0.8')


class Identity(Base):
    def test_ticker_reuse_partners_and_supplements(self):
        q("""insert into sc_lab.evidence(source,source_key,url,digest,parser_version,payload) values('i','i','https://example.org',repeat('b',64),'p','{}');
        insert into sc_lab.issuer(issuer_key) values('iss_old'),('iss_new'); insert into sc_lab.asset values('ast_z');
        insert into sc_lab.issuer_alias select 'iss_old','ticker','ZZTQ','US','[2015-01-01,2020-01-01)',id from sc_lab.evidence where source='i';
        insert into sc_lab.issuer_alias select 'iss_new','ticker','ZZTQ','US','[2021-06-01,)',id from sc_lab.evidence where source='i';
        insert into sc_lab.asset_right select 'ast_z',k,r,t,'[2020-01-01,)',id from sc_lab.evidence,(values('iss_old','owner','US'),('iss_new','licensee','EU'),('iss_new','royalty','US')) v(k,r,t) where source='i';
        insert into sc_lab.application select 'a0','ast_z','FDA','NDA000001','original',null,'iss_old',id from sc_lab.evidence where source='i';
        insert into sc_lab.application select 'a1','ast_z','FDA','NDA000001','supplement','S001','iss_old',id from sc_lab.evidence where source='i';
        insert into sc_lab.indication values('ind_z','Z');
        insert into sc_lab.review_cycle select 'a0','ind_z',n,c,null,id from sc_lab.evidence,(values(1,'original'),(2,'class_2')) v(n,c) where source='i';""")
        self.assertEqual(q("select concat_ws(',',sc_lab.issuer_for_ticker('ZZTQ','2018-01-01'),coalesce(sc_lab.issuer_for_ticker('ZZTQ','2020-06-01'),'none'),sc_lab.issuer_for_ticker(' zztq','2026-01-01'));"), 'iss_old,none,iss_new')
        self.denied('exclusion constraint', q, "insert into sc_lab.issuer_alias select 'iss_old','ticker','ZZTQ','US','[2025-01-01,)',id from sc_lab.evidence where source='i';")
        self.denied('unique|duplicate', q, "insert into sc_lab.application select 'a2','ast_z','FDA','NDA000001','original',null,null,id from sc_lab.evidence where source='i';")
        q("update sc_lab.issuer_alias set valid='[2021-06-01,2026-01-01)' where issuer_key='iss_new';")
        self.denied('Only an open end date', q, "update sc_lab.issuer_alias set alias='ZZTX';")


class Review(Base):
    def test_lifecycle(self):
        first = candidate('c1', '2026-08-14', '2026-08-14')
        self.assertEqual(candidate('c1', '2026-08-14', '2026-08-14'), '')   # the same import again
        seen = lambda: [r for r in json.loads(as_('paid', 'select public.sc_event_changes();')) if r['event_key'] == 'evt1']
        self.assertEqual(seen(), [])
        self.denied('Administrator required', lambda: decide(first, who='paid'))
        self.denied('Approval needs', lambda: decide(first, evidence=None))
        self.denied('Approval needs', lambda: decide(first, evidence={'url': EV['url']}))
        decide(first)
        self.denied('Already approved', lambda: decide(first, 'reject'))
        first_row = lambda: q("select md5(r::text) from sc_lab.event_revision r where event_key='evt1' order by known_at limit 1;")
        before = first_row()
        for key, a, b, kind in (('c2', '2026-11-14', '2026-11-14', None), ('c3', '2026-10-01', '2026-12-31', 'disputed'), ('c4', '2026-11-14', '2026-11-14', 'resolved'), ('c5', None, None, 'withdrawn')):
            decide(candidate(key, a, b, **({'change_kind': kind} if kind else {})))
        rows = seen()
        self.assertEqual([r['change_kind'] for r in rows], ['withdrawn', 'resolved', 'disputed', 'extended', 'new'])
        self.assertEqual((rows[3]['previous_to'], rows[3]['target_to'], rows[2]['precision_code'], rows[0]['target_from'], rows[0]['precision_code']), ('2026-08-14', '2026-11-14', 'window', None, 'unknown'))
        self.assertTrue(all(r['url'] and r['locator'] and r['published_at'] and r['retrieved_at'] for r in rows))
        self.assertEqual(before, first_row())
        as_('paid', "select public.sc_report_issue('evt1','the filing says something else');")
        self.assertNotIn(U['paid'], as_('admin', "select public.sc_review_queue('all');"))

    def test_rejected_candidate_is_kept_and_hidden(self):
        c = candidate('r1', '2026-08-01', '2026-08-01', event='evt2'); decide(c, 'reject', None)
        self.assertNotIn('evt2', as_('paid', 'select public.sc_event_changes();'))
        self.assertIn('evt2', as_('admin', "select public.sc_review_queue('reject');"))

    def test_registry_date_cannot_be_a_pdufa(self):
        self.denied('check constraint', lambda: decide(candidate('e1', '2026-08-01', '2026-08-31', event='evt3', basis='estimated')))

    def test_probability_cannot_be_corrected_in_place(self):
        for field, ok in (('poa', False), ('stn_score', False), ('indication', True)):
            c = Store(env=ENV).call('submit_candidate', dict(kind='field', origin='import', dedupe_key='f' + field, parser_version='p', payload=dict(entity='pdufa_events', entity_key='1', field=field, old_value=1, new_value=2)))
            if ok: self.assertIn('field_revision', decide(c))
            else: self.denied('field_check', lambda: decide(c))

    def test_llm_extraction_and_legacy_overrides_load_as_candidates(self):
        doc = 'The FDA assigned a PDUFA target action date of August 14, 2026 for the application.'
        x = biotech.extraction_candidate(doc, dict(event_key='evt4', issuer_key='iss_a', asset_key='ast_a', indication_key='ind_a', cycle='1', event_type='pdufa', target_text='August 14, 2026', quote='PDUFA target action date of August 14, 2026'), {**EV, 'source': 'sec', 'key': 'k4'}, 'm')
        self.assertIn('event_revision', decide(Store(env=ENV).call('submit_candidate', x), evidence=None))
        for c in biotech.legacy_candidates(json.loads((HERE / 'seed/legacy_overrides.json').read_text())):
            last = Store(env=ENV).call('submit_candidate', c)
        self.denied('Approval needs', lambda: decide(last, evidence=None))


class Macro(Base):
    def test_series_as_of(self):
        send(obs(-37.63, '2026-01-03T00:00:00Z', series='m')); at = q('select clock_timestamp();'); send(obs(5, '2026-01-04T00:00:00Z', series='m'))
        get = lambda extra='': json.loads(as_('paid', f"select public.sc_macro_series(array['m']{extra});"))['series']['m']
        self.assertEqual((get()['points'], get(f",null,'{at}'")['points']), ([['2026-01-02', 5]], [['2026-01-02', -37.63]]))


class Operations(Base):
    def run_file(self, name):
        subprocess.run(['psql', '-Xqv', 'ON_ERROR_STOP=1', '-f', HERE / name], check=True, env={**os.environ, **ENV}, stdout=subprocess.DEVNULL)

    def test_disable_keeps_history_and_enable_restores(self):
        send(obs(1, series='keep')); n = q('select count(*) from sc_lab.observation;')
        self.run_file('sql/disable.sql')
        try:
            self.denied('permission denied', as_, 'paid', 'select public.sc_event_changes();')
            self.denied('permission denied', lambda: send(obs(2, series='keep')))
            self.assertEqual(q('select count(*) from sc_lab.observation;'), n)
        finally:
            self.run_file('sql/enable.sql')
        as_('paid', 'select public.sc_event_changes();')

    def test_migrations_leave_existing_tables_alone(self):
        self.assertEqual(q("select count(*) from pg_trigger t join pg_class c on c.oid=tgrelid join pg_namespace n on n.oid=relnamespace where nspname='public' and not tgisinternal;"), '0')
        self.assertEqual(q("select count(*) from pg_proc p join pg_namespace n on n.oid=pronamespace where nspname='public' and proname like 'sc\\_%';"), '5')

    def test_proposed_lockdown_rehearsal(self):
        body = (HERE / 'proposed/legacy_lockdown.sql').read_text().split('-- Rollback:')[0].replace('begin;\nrevoke', 'revoke').rsplit('commit;', 1)[0]
        t = lambda who, sql: q(f"begin; {body} set local role {'anon' if who == 'anon' else 'authenticated'}; select set_config('request.jwt.claim.sub','{U.get(who, '')}',true) \\gset x\n{sql} rollback;")
        self.assertEqual(t('anon', 'select count(date) from public.pdufa_events;'), '6')
        self.denied('permission denied', lambda: t('free', 'select poa from public.pdufa_events;'))
        self.denied('Subscription required', lambda: t('expired', 'select * from public.sc_paid_events();'))
        self.assertEqual(t('paid', 'select count(*) from public.sc_paid_events();'), '6')


if __name__ == '__main__':
    unittest.main()
