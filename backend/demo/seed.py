"""Fill the disposable demo database: the kit's public sample (read from its private
folder, never copied into the repository) and invented regulatory events.

  python -m demo.seed /path/to/SC        (from backend/, with PG* set by db.sh)"""
import csv
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sc.intake import candidate, check
from sc.store import Store

ADMIN = '00000000-0000-4000-8000-000000000004'
if not os.environ.get('PGHOST', '').startswith('/'):
    sys.exit('The demo seeds only a local socket database')
worker, owner, admin = Store(), Store('sc_owner'), Store('authenticated')


def series(kit, source, file, col, name, units, url):
    with open(Path(kit) / 'data/sample' / file, newline='') as h:
        rows = [dict(series=name, observed=r['date'], value=float(r[col]) if r[col] else None, units=units, url=url, payload={'d': r['date'], 'v': r[col]}, parser_version='demo-seed', locator='kit sample row')
                for r in csv.DictReader(h)]
    got = worker.ingest(source, 'observation', rows, '0' * 64)
    worker.run(dict(source=source, started_at=datetime.now(timezone.utc).isoformat(), status='ok', rows_in=len(rows), rows_new=got['new'], rows_unchanged=got['unchanged']))
    print(name, got)


def events():
    owner.sql("""insert into sc_lab.evidence(source,source_key,url,locator,digest,parser_version,payload,published_at) values('fixture','identity','https://example.org/fixture','sample',repeat('c',64),'demo-seed','{}','2026-01-01Z') on conflict do nothing;
    insert into sc_lab.issuer(issuer_key) values('iss_zzta'),('iss_zztc'),('iss_zzte') on conflict do nothing;
    insert into sc_lab.asset(asset_key) values('ast_alpha'),('ast_gamma'),('ast_epsilon') on conflict do nothing;
    insert into sc_lab.indication(indication_key,name) values('ind_a','Sample Indication A'),('ind_c','Sample Indication C'),('ind_e','Sample Indication E') on conflict do nothing;
    insert into sc_lab.issuer_alias select k,'ticker',a,'US','[2020-01-01,)',id from sc_lab.evidence,(values('iss_zzta','ZZTA'),('iss_zztc','ZZTC'),('iss_zzte','ZZTE')) v(k,a) where source='fixture' on conflict do nothing;
    insert into sc_lab.asset_alias(asset_key,kind,alias,evidence_id) select k,'code',a,id from sc_lab.evidence,(values('ast_alpha','Fixture Alpha (sample)'),('ast_gamma','Fixture Gamma (sample)'),('ast_epsilon','Fixture Epsilon (sample)')) v(k,a) where source='fixture' on conflict do nothing;""")
    d = lambda n: (date.today() + timedelta(n)).isoformat()
    y = date.today().year + 1
    ev = lambda n, loc, ago: dict(source='fixture', key=n, url=f'https://example.org/fixture/{n}', locator=loc, published_at=(datetime.now(timezone.utc) - timedelta(ago)).isoformat(), payload={'n': n}, parser_version='demo-seed', confidence_reason='Invented for the demo')
    x = lambda k, i, a, n, c, lo, hi, **kw: dict(event_key=k, issuer_key=i, asset_key=a, indication_key=n, application_key=None, cycle=c, event_type='pdufa', target_from=lo, target_to=hi, basis='company_guided', **kw)
    A, C, E = ('evt_alpha', 'iss_zzta', 'ast_alpha', 'ind_a', '1'), ('evt_gamma', 'iss_zztc', 'ast_gamma', 'ind_c', '2'), ('evt_epsilon', 'iss_zzte', 'ast_epsilon', 'ind_e', '1')
    plan = [('s1', x(*A, d(-70), d(-70)), ev('8k-1', 'Item 8.01, paragraph 2', 200), True), ('s2', x(*A, d(20), d(20), note='Review extended by three months.'), ev('8k-2', 'Item 8.01, paragraph 1', 90), True),
            ('s3', x(*E, f'{y}-07-01', f'{y}-09-30'), ev('pr-3', 'Paragraph 4', 30), True), ('s4', x(*C, d(5), d(5)), ev('8k-4', 'Item 8.01', 60), True),
            ('s5', x(*C, d(5), d(9), change_kind='disputed', note='Two company documents give different dates.'), ev('10q-5', 'Page 31', 12), True),
            ('s6', x(*C, d(9), d(9), change_kind='resolved', note='Company confirmed the later date.'), ev('8k-6', 'Item 8.01', 3), True),
            ('s7', x(*E, f'{y}-08-14', f'{y}-08-14'), ev('pr-7', 'Paragraph 2', 1), False), ('s8', x(*A, d(25), d(25)), None, False)]
    for key, p, e, ok in plan:
        c = worker.call('submit_candidate', dict(kind='event', origin='llm', dedupe_key='demo-' + key, payload=p, parser_version='demo-seed', quoted_text='Invented sample sentence naming the target action date.') | ({'evidence': e} if e else {}))
        if c and ok:
            admin.sql(f"select set_config('request.jwt.claim.sub','{ADMIN}',false);\nselect public.sc_review_decide({c},'approve','Sample approval');")


def intake():
    """The real GRCE record, through the real queue. The two documents the site owner
    named are approved by the demo administrator; the other two wait for review."""
    for r in json.load(open(Path(__file__).parents[1] / 'seed/crl_intake.json', encoding='utf-8'))['records']:
        check(r)
        c = worker.call('submit_candidate', candidate(r))
        if c and r['owner_confirmed']:
            admin.sql(f"select set_config('request.jwt.claim.sub','{ADMIN}',false);\nselect public.sc_review_decide({c},'approve','Demo approval of an owner-confirmed source');")
    worker.sql('select sc_lab.queue_existing_records();')


if __name__ == '__main__':
    if len(sys.argv) > 1:
        k = sys.argv[1]
        series(k, 'sample_eia', 'wti.csv', 'usd_per_barrel', 'eia.RWTC', 'USD per barrel', 'https://www.eia.gov/dnav/pet/hist/RWTCD.htm')
        series(k, 'sample_eia', 'inv.csv', 'thousand_barrels', 'eia.WCESTUS1', 'thousand barrels', 'https://www.eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=WCESTUS1&f=W')
        for c, u in (('FXUSDCAD', 'USD'), ('FXEURCAD', 'EUR'), ('FXJPYCAD', 'JPY')):
            series(k, 'sample_boc', 'fx2.csv', c, 'boc.' + c, 'CAD per ' + u, 'https://www.bankofcanada.ca/rates/exchange/daily-exchange-rates/')
    events()
    intake()
