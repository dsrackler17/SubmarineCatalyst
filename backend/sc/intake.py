"""Source verification for catalyst and CRL records.

  python3 -m sc.intake load seed/crl_intake.json [--dry-run]   queue sourced records
  python3 -m sc.intake existing                                queue every row the site already has
  python3 -m sc.intake overrides                               queue the 50 old page overrides, with leads
  python3 -m sc.intake export events.csv --entity pdufa_events the same, offline: a worklist and its coverage

Nothing here publishes. An administrator approves each record in the review screen."""
import argparse
import csv
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from .biotech import legacy_candidates
from .store import Store

VERSION = 'sc-intake/1.0.0'
PRIMARY = ('sec.gov', 'fda.gov', 'clinicaltrials.gov', 'nih.gov', 'federalregister.gov')
DEFICIENCIES = {'cmc', 'facility', 'nonclinical', 'clinical_efficacy', 'clinical_safety', 'labeling', 'human_factors', 'other'}
CRL = {'crl_key', 'ticker', 'company_name', 'drug', 'indication', 'crl_date', 'deficiencies', 'clinical_data_requested', 'fda_meeting', 'resubmission', 'runway_through', 'form_483', 'summary', 'note', 'application_number'}


def primary(url):
    u = urlsplit(url or '')
    return u.scheme == 'https' and any(u.hostname == h or (u.hostname or '').endswith('.' + h) for h in PRIMARY)


def names_483(text):
    return bool(re.search(r'form\s+(fda\s+)?483', text or '', re.I))


def check(r, now=None):
    """Raise ValueError unless the record may enter the queue."""
    now, e, p = now or datetime.now(timezone.utc), r.get('evidence') or {}, r.get('payload') or {}
    if not primary(e.get('url')):
        raise ValueError('evidence must be a regulator, registry or SEC page')
    if len((e.get('locator') or '').strip()) < 3 or len((r.get('quoted_text') or '').strip()) < 20:
        raise ValueError('evidence needs a location and an exact quote')
    if not e.get('published_at') or datetime.fromisoformat(e['published_at'].replace('Z', '+00:00')) > now:
        raise ValueError('publication time is missing or in the future')
    if r.get('kind') != 'crl':
        raise ValueError('only crl records are loaded from a file')
    if set(p) - CRL:
        raise ValueError('unexpected fields: ' + ', '.join(sorted(set(p) - CRL)))
    if not p.get('crl_key') or not p.get('note') or ('ticker' in p and not p.get('summary')):
        raise ValueError('crl_key and note are required, and a summary for a new record')
    if set(p.get('deficiencies', [])) - DEFICIENCIES:
        raise ValueError('unknown deficiency type')
    if 'crl_date' in p and date.fromisoformat(p['crl_date']) > now.date():
        raise ValueError('CRL date is in the future')
    if 'application_number' in p and not re.fullmatch(r'(NDA|BLA)\d{6}', p['application_number']):
        raise ValueError('application number must look like NDA123456')
    if p.get('form_483') is not None and not (p['form_483'] is True and names_483(r['quoted_text'])):
        raise ValueError('a Form 483 claim needs a quote that names it; silence is unknown, not false')
    if names_483(p.get('summary', '') + p['note']) and not names_483(r['quoted_text']):
        raise ValueError('the text mentions a Form 483 that the quote does not')


def candidate(r):
    e = r['evidence']
    return dict(kind='crl', origin='import', dedupe_key=r['dedupe_key'], payload=r['payload'], quoted_text=r['quoted_text'], parser_version=VERSION,
                evidence={**e, 'parser_version': VERSION, 'units': None, 'payload': {'quote': r['quoted_text']}})


NOT_A_DRUG = re.compile(r"""needs update|pending resolution|name pending|drug pending|drug not identified|exhibit [0-9]|\.html?\b|pdufa date|^(drug|placeholder|tbd|unknown|pending|null|newsroom|contact us|investors?|press releases?|news releases?|forward-looking statements?)$|^ex-[0-9]|^§""", re.I)


def drug_named(s):
    """Scraped page text and placeholders are not drug names."""
    return bool((s or '').strip()) and not NOT_A_DRUG.search(s.strip())


def record_key(row):
    """Same text as sc_lab.record_key and SC_CONTRACT.recordKey."""
    pick = lambda *k: next((row[x] for x in k if row.get(x) not in (None, '')), '')
    parts = (pick('ticker'), pick('drug', 'drug_name', 'event_description', 'title'), pick('indication'), pick('date', 'event_date', 'crl_date'))
    return '|'.join(re.sub(r'\s+', ' ', str(x).strip()) for x in parts).lower()


def worklist(rows, entity):
    """One line per distinct record: what must be checked, and where to start looking."""
    out = {}
    for r in rows:
        k = record_key(r)
        src = next((r[c] for c in ('source_url', 'source') if r.get(c)), '')
        out.setdefault(k, dict(entity=entity, record_key=k, ticker=r.get('ticker', ''), claim_date=r.get('date') or r.get('event_date') or r.get('crl_date') or '', stated_source=src,
                               problem='' if entity == 'catalyst_events' or drug_named(r.get('drug')) else 'no drug name, so nothing can be checked',
                               lead='primary source named' if primary(src) else 'source named, not primary' if src else 'no source',
                               form_483_claim='yes' if str(r.get('cmo_audit_flag')).lower() in ('true', 't', '1') else ''))
    return list(out.values())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('load'); a.add_argument('file'); a.add_argument('--dry-run', action='store_true')
    sub.add_parser('existing')
    sub.add_parser('overrides')
    a = sub.add_parser('export'); a.add_argument('csv'); a.add_argument('--entity', required=True, choices=['pdufa_events', 'catalyst_events', 'crl_events'])
    o = ap.parse_args(argv)
    if o.cmd == 'load':
        records = json.load(open(o.file, encoding='utf-8'))['records']
        for r in records:
            check(r)
        new = 0 if o.dry_run else sum(Store().call('submit_candidate', candidate(r)) not in (None, '') for r in records)
        print(json.dumps(dict(checked=len(records), queued=new, already_queued=0 if o.dry_run else len(records) - new, dry_run=o.dry_run)))
    elif o.cmd == 'overrides':
        read = lambda n: json.loads((Path(__file__).parents[1] / 'seed' / n).read_text(encoding='utf-8'))
        c = list(legacy_candidates(read('legacy_overrides.json'), read('indication_leads.json')['leads']))
        print(json.dumps(dict(records=len(c), queued=sum(Store().call('submit_candidate', x) not in (None, '') for x in c))))
    elif o.cmd == 'existing':
        print(Store().sql('select sc_lab.queue_existing_records();'))
    else:
        with open(o.csv, newline='', encoding='utf-8-sig') as h:
            rows = list(csv.DictReader(h))
        work = worklist(rows, o.entity)
        w = csv.DictWriter(sys.stdout, list(work[0]) if work else ['entity']); w.writeheader(); w.writerows(work)
        for lead in ('primary source named', 'source named, not primary', 'no source'):
            print(f'{sum(x["lead"] == lead for x in work)} / {len(work)} {lead}', file=sys.stderr)
        print(f'{sum(bool(x["problem"]) for x in work)} / {len(work)} without a drug name', file=sys.stderr)


if __name__ == '__main__':
    main()
