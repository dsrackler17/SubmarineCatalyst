"""Official-source adapters. Each parses one page of a maintained API into rows.

A parser raises Drift when the shape is not the one it was written for: the whole
page is then quarantined. Single bad values are rejected one by one. A missing
value is stored as missing, never as zero."""
import csv
import io
import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

from .calendars import end_of_day
from .http import RetryLater, SourceError

VERSION = 'sc-adapters/1.0.0'


class Drift(Exception):
    def __init__(self, reason, sample=None):
        super().__init__(reason)
        self.sample = sample


@dataclass
class Page:
    raw: bytes
    rows: list
    rejects: list = field(default_factory=list)
    checkpoint: dict | None = None


def need(obj, *path):
    for p in path:
        if not isinstance(obj, dict) or p not in obj:
            raise Drift('missing field ' + '.'.join(map(str, path)), obj if len(str(obj)) < 2000 else None)
        obj = obj[p]
    return obj


def load(body):
    try:
        return json.loads(body)
    except ValueError:
        raise Drift('not JSON', body[:200].decode('utf8', 'replace')) from None


def num(x, missing=(None, '', '.')):
    """-> float or None for a declared missing marker. Raises ValueError otherwise."""
    if x in missing:
        return None
    if isinstance(x, bool) or not re.fullmatch(r'[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?', str(x).strip()):
        raise ValueError('not a number')
    v = float(x)
    if not math.isfinite(v):
        raise ValueError('not finite')
    return v


class Adapter:
    name = ''
    host = ''
    env = ()          # all must be set, else only this adapter is disabled
    budget = 100
    licence = {}
    kind = 'observation'

    def missing_env(self):
        return [k for k in self.env if not os.getenv(k)]

    def headers(self):
        return {}

    def obs(self, series, observed, value, units, url, payload, **extra):
        date.fromisoformat(observed)
        return dict(series=series, observed=observed, value=value, units=units, url=url, payload=payload,
                    parser_version=VERSION, **extra)

    def record(self, key, url, payload, **extra):
        return dict(key=key, url=url, payload=payload, parser_version=VERSION, **extra)


def each(items, build, limit=0.05):
    """Build rows one by one. More than 5% bad rows means the schema moved."""
    rows, bad = [], []
    for x in items:
        try:
            r = build(x)
            if r is not None:
                rows.append(r)
        except (KeyError, TypeError, ValueError) as e:
            bad.append({'row': x, 'why': f'{type(e).__name__}: {e}'})
    if bad and len(bad) > max(1, limit * len(items)):
        raise Drift(f'{len(bad)} of {len(items)} rows unreadable', bad[0])
    return rows, bad


class BankOfCanada(Adapter):
    name, host = 'boc_fx', 'www.bankofcanada.ca'
    SERIES = {'FXUSDCAD': 'USD', 'FXEURCAD': 'EUR', 'FXJPYCAD': 'JPY', 'FXGBPCAD': 'GBP', 'FXAUDCAD': 'AUD', 'FXCHFCAD': 'CHF'}
    licence = dict(terms='https://www.bankofcanada.ca/terms/', status='allowed with notice',
                   notice='Exchange rate data comes from the Bank of Canada and is available free of charge on the Bank of Canada website.')
    URL = 'https://www.bankofcanada.ca/valet/observations/' + ','.join(SERIES) + '/json'

    def pages(self, client, checkpoint=None, since=None):
        # Re-read ten days so that late corrections are seen.
        start = since or (date.fromisoformat(checkpoint['through']).toordinal() - 10 if checkpoint else None)
        start = date.fromordinal(start).isoformat() if isinstance(start, int) else (start or '2017-01-03')
        body, _ = client.get(self.URL, {'start_date': start})
        yield self.parse(body)

    def parse(self, body):
        j = load(body)
        for s, c in self.SERIES.items():
            label = need(j, 'seriesDetail', s, 'label')
            if label != c + '/CAD':
                raise Drift(f'{s} is now labelled {label}')
        items = [(o, s) for o in need(j, 'observations') for s in self.SERIES if s in o]

        def build(x):
            o, s = x
            v = num(o[s]['v'])
            if v is not None and v <= 0:
                raise ValueError('exchange rate must be positive')
            return self.obs('boc.' + s, o['d'], v, 'CAD per ' + self.SERIES[s], self.URL, {'d': o['d'], 'series': s, 'v': o[s]['v']},
                            locator=f'observations[d={o["d"]}].{s}', confidence_reason='Official daily average')
        rows, bad = each(items, build)
        return Page(body, rows, bad, {'through': max((r['observed'] for r in rows), default=None)} if rows else None)


class EIA(Adapter):
    name, host, env = 'eia_petroleum', 'api.eia.gov', ('EIA_API_KEY',)
    licence = dict(terms='https://www.eia.gov/about/copyrights_reuse.php', status='public domain with attribution', notice='Source: U.S. Energy Information Administration.')
    # WTI may print below zero, so it has no lower bound. Stocks cannot be negative.
    SERIES = {'RWTC': ('petroleum/pri/spt', 'daily', 'USD per barrel', '$/BBL', None),
              'WCESTUS1': ('petroleum/stoc/wstk', 'weekly', 'thousand barrels', 'MBBL', 0),
              'WGTSTUS1': ('petroleum/stoc/wstk', 'weekly', 'thousand barrels', 'MBBL', 0),
              'WDISTUS1': ('petroleum/stoc/wstk', 'weekly', 'thousand barrels', 'MBBL', 0),
              'RNGWHHD': ('natural-gas/pri/fut', 'daily', 'USD per million Btu', '$/MMBTU', None),
              'NW2_EPG0_SWO_R48_BCF': ('natural-gas/stor/wkly', 'weekly', 'billion cubic feet', 'BCF', 0)}
    LENGTH = 5000

    def pages(self, client, checkpoint=None, since=None):
        done = dict(checkpoint or {})
        for s, (path, freq, *_r) in self.SERIES.items():
            start = since or (date.fromordinal(date.fromisoformat(done[s]).toordinal() - 45).isoformat() if s in done else '2010-01-01')
            url, offset = f'https://api.eia.gov/v2/{path}/data/', 0
            while True:
                body, _ = client.get(url, {'api_key': os.environ['EIA_API_KEY'], 'frequency': freq, 'data[0]': 'value', 'facets[series][]': s,
                                           'start': start, 'sort[0][column]': 'period', 'sort[0][direction]': 'asc', 'offset': offset, 'length': self.LENGTH})
                page, total = self.parse(body, s, url)
                if page.rows:
                    done[s] = max(r['observed'] for r in page.rows)
                page.checkpoint = dict(done)
                yield page
                offset += self.LENGTH
                if offset >= total:
                    break

    def parse(self, body, s, url):
        _path, _freq, units, code, low = self.SERIES[s]
        j = load(body)
        data, total = need(j, 'response', 'data'), int(need(j, 'response', 'total'))

        def build(x):
            if x['series'] != s:
                raise ValueError('wrong series')
            if str(x['units']).upper() != code:
                raise Drift(f'{s} units are now {x["units"]!r}, expected {code!r}', x)
            v = num(x['value'])
            if v is not None and low is not None and v < low:
                raise ValueError('below minimum')
            return self.obs('eia.' + s, x['period'], v, units, url, x, locator=f'response.data[period={x["period"]},series={s}]',
                            confidence_reason='Official series; release time not supplied by the API')
        rows, bad = each(data, build)
        return Page(body, rows, bad), total


class FRED(Adapter):
    name, host, env = 'fred_alfred', 'api.stlouisfed.org', ('FRED_API_KEY',)
    licence = dict(terms='https://fred.stlouisfed.org/docs/api/terms_of_use.html', status='allowed; check each series for third-party copyright',
                   notice='This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis.')
    SERIES = {'DGS2': 'percent', 'DGS10': 'percent', 'DFII10': 'percent', 'DFF': 'percent', 'CPIAUCSL': 'index 1982-84=100',
              'PAYEMS': 'thousand persons', 'UNRATE': 'percent', 'DTWEXBGS': 'index Jan 2006=100'}
    URL = 'https://api.stlouisfed.org/fred/series/observations'
    LIMIT = 100000

    def pages(self, client, checkpoint=None, since=None):
        done = dict(checkpoint or {})
        for s in self.SERIES:
            offset = 0
            while True:
                # All vintages since the last seen one, so that revisions are kept.
                body, _ = client.get(self.URL, {'api_key': os.environ['FRED_API_KEY'], 'file_type': 'json', 'series_id': s, 'observation_start': since or '2000-01-01',
                                                'realtime_start': done.get(s, '2000-01-01'), 'realtime_end': '9999-12-31', 'limit': self.LIMIT, 'offset': offset})
                page, count = self.parse(body, s, client.now())
                if page.rows:
                    done[s] = max(r['release'] for r in page.rows)
                page.checkpoint = dict(done)
                yield page
                offset += self.LIMIT
                if offset >= count:
                    break

    def parse(self, body, s, now):
        j = load(body)

        def build(x):
            v = num(x['value'])
            pub = end_of_day(date.fromisoformat(x['realtime_start']))
            if pub > now:
                return None  # known only by day: wait until that day is over
            return self.obs('fred.' + s, x['date'], v, self.SERIES[s], f'https://fred.stlouisfed.org/series/{s}', x, release=x['realtime_start'],
                            published_at=pub.isoformat(), locator=f'observations[date={x["date"]},realtime_start={x["realtime_start"]}]',
                            confidence_reason='ALFRED vintage; day-only release time taken as the end of that day, US Eastern')
        rows, bad = each(need(j, 'observations'), build)
        return Page(body, rows, bad), int(need(j, 'count'))


class SEC(Adapter):
    name, host, env, kind, budget = 'sec_edgar', 'data.sec.gov', ('SEC_USER_AGENT',), 'record', 200
    licence = dict(terms='https://www.sec.gov/privacy.htm#dissemination', status='public information; follow fair access', notice='Source: SEC EDGAR.')
    TAGS = ['CashAndCashEquivalentsAtCarryingValue', 'ShortTermInvestments', 'MarketableSecuritiesCurrent', 'NetCashProvidedByUsedInOperatingActivities']
    FORMS = {'8-K', '8-K/A', '10-Q', '10-Q/A', '10-K', '10-K/A', 'S-3', 'S-3ASR', '424B5', '6-K', '20-F'}

    def __init__(self, ciks=()):
        self.ciks = [str(c).zfill(10) for c in ciks]

    def headers(self):
        return {'User-Agent': os.environ['SEC_USER_AGENT']}

    def pages(self, client, checkpoint=None, since=None):
        # Carry on after the last finished issuer, so a long list is covered over several runs.
        last = (checkpoint or {}).get('last_cik')
        i = self.ciks.index(last) + 1 if last in self.ciks else 0
        for cik in self.ciks[i:] + self.ciks[:i]:
            url = f'https://data.sec.gov/submissions/CIK{cik}.json'
            body, _ = client.get(url, headers=self.headers())
            yield self.parse_submissions(body, cik, url, since)
            for f in load(body).get('filings', {}).get('files', []):
                if since and f.get('filingTo', '9999') < since:
                    continue
                u = 'https://data.sec.gov/submissions/' + f['name']
                b, _ = client.get(u, headers=self.headers())
                yield self.parse_submissions(b, cik, u, since)
            url = f'https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json'
            body, _ = client.get(url, headers=self.headers())
            page = self.parse_facts(body, cik, url, since)
            page.checkpoint = {'last_cik': cik}
            yield page

    def parse_submissions(self, body, cik, url, since=None):
        j = load(body)
        r = need(j, 'filings', 'recent') if 'filings' in j else j
        cols = ['accessionNumber', 'filingDate', 'reportDate', 'acceptanceDateTime', 'form', 'primaryDocument']
        for c in cols:
            need(r, c)
        if len({len(r[c]) for c in cols}) != 1:
            raise Drift('submission columns differ in length')
        items = [dict(zip(cols, v)) | {'items': (r.get('items') or [''] * len(r['form']))[i]} for i, v in enumerate(zip(*(r[c] for c in cols)))]

        def build(x):
            if x['form'] not in self.FORMS or (since and x['filingDate'] < since):
                return None
            if not re.fullmatch(r'\d{10}-\d{2}-\d{6}', x['accessionNumber']):
                raise ValueError('accession')
            pub = datetime.fromisoformat(x['acceptanceDateTime'].replace('Z', '+00:00'))
            return self.record(f'filing|{cik}|{x["accessionNumber"]}', 'https://www.sec.gov/Archives/edgar/data/%d/%s/%s' % (int(cik), x['accessionNumber'].replace('-', ''), x['primaryDocument']),
                               {'cik': cik, **x}, published_at=pub.isoformat(), locator='accession ' + x['accessionNumber'], confidence_reason='EDGAR acceptance time')
        return Page(body, *each(items, build))

    def parse_facts(self, body, cik, url, since=None):
        j = load(body)
        gaap = need(j, 'facts').get('us-gaap', {})
        items = [(t, u, x) for t in self.TAGS for u, xs in gaap.get(t, {}).get('units', {}).items() for x in xs]

        def build(x):
            t, u, f = x
            if since and f['filed'] < since:
                return None
            pay = {'cik': cik, 'tag': t, 'unit': u, **{k: f.get(k) for k in ('start', 'end', 'val', 'filed', 'accn', 'form', 'fy', 'fp')}}
            num(pay['val'])
            return self.record('|'.join(['fact', cik, t, u, str(pay['start']), pay['end'], pay['accn']]), url, pay, units=u,
                               published_at=end_of_day(date.fromisoformat(f['filed'])).isoformat(), locator=f'us-gaap.{t} accession {pay["accn"]}',
                               confidence_reason='XBRL fact as filed; day-only time taken as the end of that day')
        return Page(body, *each(items, build))


class ClinicalTrials(Adapter):
    name, host, kind = 'clinicaltrials', 'clinicaltrials.gov', 'record'
    licence = dict(terms='https://clinicaltrials.gov/about-site/terms-conditions', status='allowed with attribution and processing date', notice='Source: ClinicalTrials.gov.')
    URL = 'https://clinicaltrials.gov/api/v2/studies'

    def __init__(self, ncts=(), sponsors=()):
        self.queries = ([{'filter.ids': '|'.join(ncts)}] if ncts else []) + [{'query.lead': s} for s in sponsors]

    def pages(self, client, checkpoint=None, since=None):
        for q in self.queries:
            token = None
            while True:
                body, _ = client.get(self.URL, {**q, 'pageSize': 100, **({'pageToken': token} if token else {})})
                yield self.parse(body, client.now())
                token = load(body).get('nextPageToken')
                if not token:
                    break

    def parse(self, body, now=None):
        def build(x):
            p = x['protocolSection']
            s, nct = p['statusModule'], p['identificationModule']['nctId']
            if not re.fullmatch(r'NCT\d{8}', nct):
                raise ValueError('NCT number')

            def d(k):  # keeps the registry's own precision: 2026-10 stays a month
                v = s.get(k) or {}
                return {'date': v.get('date'), 'type': v.get('type')}
            posted = date.fromisoformat(s['lastUpdatePostDateStruct']['date'])
            pub = end_of_day(posted)
            return self.record(nct, 'https://clinicaltrials.gov/study/' + nct, {
                'nct_id': nct, 'lead_sponsor': p['sponsorCollaboratorsModule']['leadSponsor']['name'], 'status': s['overallStatus'],
                'last_update_posted': posted.isoformat(), 'primary_completion': d('primaryCompletionDateStruct'), 'completion': d('completionDateStruct'),
                'meaning': 'trial completion, never a regulatory action date'},
                locator='protocolSection.statusModule', confidence_reason='Sponsor-reported registry entry',
                **({'published_at': pub.isoformat()} if now is None or pub <= now else {}))
        return Page(body, *each(need(load(body), 'studies'), build))


class OpenFDA(Adapter):
    name, host, kind, budget = 'openfda_drugsfda', 'api.fda.gov', 'record', 400
    licence = dict(terms='https://open.fda.gov/terms/', status='public domain (CC0) unless noted; unvalidated', notice='Data from openFDA. Results are unvalidated.')
    URL = 'https://api.fda.gov/drug/drugsfda.json'

    def __init__(self, applications=()):
        if any(not re.fullmatch(r'(NDA|BLA|ANDA)\d{6}', a) for a in applications):
            raise ValueError('application numbers look like NDA012345')
        self.applications = list(applications)

    def pages(self, client, checkpoint=None, since=None):
        groups = [self.applications[i:i + 40] for i in range(0, len(self.applications), 40)]
        for g in groups:
            params = {'search': 'application_number:(' + ' OR '.join(g) + ')', 'limit': 100}
            if os.getenv('OPENFDA_API_KEY'):
                params['api_key'] = os.environ['OPENFDA_API_KEY']
            while params:
                body, head = client.get(self.URL, params)
                yield self.parse(body)
                m = re.search(r'<([^>]+)>;\s*rel="next"', head.get('link', ''))
                q = parse_qs(urlsplit(m.group(1)).query) if m else {}
                params = {**params, 'search_after': q['search_after'][0]} if 'search_after' in q else None

    def parse(self, body):
        items = [(a, s) for a in need(load(body), 'results') for s in a.get('submissions', [])]

        def build(x):
            a, s = x
            if s['submission_type'] not in ('ORIG', 'SUPPL'):
                raise ValueError('submission type')
            day = s.get('submission_status_date')
            iso = datetime.strptime(day, '%Y%m%d').date().isoformat() if day else None
            app = a['application_number']
            return self.record('|'.join([app, s['submission_type'], str(s['submission_number'])]), self.URL + '?search=application_number:' + app, {
                'application': app, 'sponsor': a.get('sponsor_name'), 'kind': 'original' if s['submission_type'] == 'ORIG' else 'supplement',
                'number': str(s['submission_number']), 'status': s.get('submission_status'), 'action_date': iso,
                'class': s.get('submission_class_code'), 'review_priority': s.get('review_priority')},
                locator=f'submissions[{s["submission_type"]}-{s["submission_number"]}]', confidence_reason='openFDA, unvalidated; no publication time supplied')
        return Page(body, *each(items, build))


class OpenFDALetters(Adapter):
    """Complete response letters published by the FDA. Not every letter is published,
    so a missing letter never means that no letter was sent."""
    name, host, kind, budget = 'openfda_crl', 'api.fda.gov', 'record', 20
    licence = OpenFDA.licence
    URL = 'https://api.fda.gov/transparency/crl.json'

    def pages(self, client, checkpoint=None, since=None):
        params = {'limit': 100}
        if os.getenv('OPENFDA_API_KEY'):
            params['api_key'] = os.environ['OPENFDA_API_KEY']
        while params:
            body, head = client.get(self.URL, params)
            yield self.parse(body, since)
            m = re.search(r'<([^>]+)>;\s*rel="next"', head.get('link', ''))
            q = parse_qs(urlsplit(m.group(1)).query) if m else {}
            params = {**params, 'search_after': q['search_after'][0]} if 'search_after' in q else None

    def parse(self, body, since=None):
        j = load(body)
        updated = need(j, 'meta', 'last_updated')

        def build(x):
            if not x.get('letter_type'):  # also tentative approvals and rescinded letters
                raise ValueError('letter type')
            day = datetime.strptime(x['letter_date'], '%m/%d/%Y').date().isoformat()
            if since and day < since:
                return None
            f, text = x['file_name'], x.get('text') or ''
            if not re.fullmatch(r'[\w ,.()-]+\.pdf', f):
                raise ValueError('file name')
            # The full text stays in the private raw file. Names of staff are not kept.
            return self.record('letter|' + f, self.URL + '?search=file_name:%22' + f.replace(' ', '%20') + '%22', {
                'file': f, 'type': x['letter_type'], 'applications': x['application_number'], 'company': x['company_name'], 'letter_date': day, 'status': x.get('approval_status'),
                'names_form_483': bool(re.search(r'form\s+(fda\s+)?483', text, re.I)),
                'sections': [s for s in ('PRODUCT QUALITY', 'NONCLINICAL', 'FACILITY INSPECTIONS', 'CLINICAL', 'STATISTICAL', 'HUMAN FACTORS') if re.search(rf'^\s*{s}\b', text, re.M)]},
                locator='letter dated ' + day, confidence_reason=f'FDA letter, text read by OCR; posted no later than {updated}')
        return Page(body, *each(need(j, 'results'), build))


class CFTC(Adapter):
    name, host = 'cftc_disaggregated', 'publicreporting.cftc.gov'
    licence = dict(terms='https://www.cftc.gov/WebPolicy/index.htm', status='US government data', notice='Source: CFTC Commitments of Traders.')
    URL = 'https://publicreporting.cftc.gov/resource/72hh-3qpy.json'  # disaggregated, futures only
    CODES = {'067651': 'WTI-PHYSICAL'}
    FIELDS = ['open_interest_all', 'm_money_positions_long_all', 'm_money_positions_short_all']
    LIMIT = 1000

    def pages(self, client, checkpoint=None, since=None):
        start, offset = since or (checkpoint or {}).get('through', '2010-01-01'), 0
        while True:
            body, _ = client.get(self.URL, {'$where': f"cftc_contract_market_code='067651' AND report_date_as_yyyy_mm_dd>='{start}'",
                                            '$order': 'report_date_as_yyyy_mm_dd', '$limit': self.LIMIT, '$offset': offset})
            page = self.parse(body)
            yield page
            offset += self.LIMIT
            if len(load(body)) < self.LIMIT:
                break

    def parse(self, body):
        j = load(body)
        if not isinstance(j, list):
            raise Drift('expected a list')
        items = [(x, f) for x in j for f in self.FIELDS]

        def build(y):
            x, f = y
            if x['cftc_contract_market_code'] not in self.CODES or x['futonly_or_combined'] != 'FutOnly':
                raise ValueError('wrong contract or report')
            day, v = x['report_date_as_yyyy_mm_dd'][:10], num(x[f])
            if v is not None and v < 0:
                raise ValueError('negative position')
            return self.obs(f'cftc.futonly.{x["cftc_contract_market_code"]}.{f}', day, v, 'contracts', self.URL, {'date': day, 'field': f, 'value': x[f], 'id': x['id']},
                            locator='id ' + x['id'], confidence_reason='Positions as of Tuesday; usually released Friday 15:30 ET, time not supplied')
        rows, bad = each(items, build)
        return Page(body, rows, bad, {'through': max(r['observed'] for r in rows)} if rows else None)


class Treasury(Adapter):
    """Par yields at the market close, published by the Treasury each business day."""
    name, host = 'us_treasury', 'home.treasury.gov'
    licence = dict(terms='https://home.treasury.gov/subfooter/site-policies-and-notices', status='US government data', notice='Source: U.S. Department of the Treasury.')
    SETS = {'daily_treasury_yield_curve': {'2 Yr': '2y', '10 Yr': '10y'}, 'daily_treasury_real_yield_curve': {'10 YR': 'real10y'}}
    FIRST = 2010

    def pages(self, client, checkpoint=None, since=None):
        year = int((since or (checkpoint or {}).get('through') or str(self.FIRST))[:4])
        through = (checkpoint or {}).get('through')
        for y in range(year, client.now().year + 1):
            for kind in self.SETS:
                url = f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all'
                new = y == client.now().year and client.now().timetuple().tm_yday <= 7
                try:
                    body, _ = client.get(url, {'type': kind, 'field_tdr_date_value': y, '_format': 'csv'})
                except SourceError as e:
                    if new and e.status == 404:
                        return  # a new year has no file until its first business day
                    raise
                page = self.parse(body, kind, y, empty_ok=new)
                through = max([r['observed'] for r in page.rows] + [through or ''])
                page.checkpoint = {'through': through} if kind == list(self.SETS)[-1] and page.rows else None
                yield page

    def parse(self, body, kind, year, empty_ok=False):
        rows = list(csv.DictReader(io.StringIO(body.decode('utf-8-sig'))))
        want = self.SETS[kind]
        if not rows:
            if empty_ok and b'<html' not in body[:500].lower():
                return Page(body, [])
            raise Drift('no rows', body[:200].decode('utf8', 'replace'))
        if 'Date' not in rows[0] or set(want) - set(rows[0]):
            raise Drift('columns are now ' + ', '.join(rows[0])[:300])
        page_url = f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type={kind}&field_tdr_date_value={year}'

        def build(x):
            r, col = x
            day = datetime.strptime(r['Date'], '%m/%d/%Y').date()
            v = num(r[col], (None, '', 'N/A'))
            if day.year != year or (v is not None and not -5 < v < 25):
                raise ValueError('outside the expected range')
            return self.obs('ust.' + want[col], day.isoformat(), v, 'percent', page_url, {'date': r['Date'], 'column': col, 'value': r[col]}, locator=f'{r["Date"]}, {col}',
                            confidence_reason='Official par yield at the close; time of publication not supplied')
        out, bad = each([(r, c) for r in rows for c in want], build)
        return Page(body, out, bad)


class BLS(Adapter):
    """Public version 1 of the API: no key, 25 requests a day per address, ten years a request."""
    name, host, budget = 'us_bls', 'api.bls.gov', 5
    licence = dict(terms='https://www.bls.gov/developers/termsOfService.htm', status='US government data with notice',
                   notice='BLS.gov cannot vouch for the data or analyses derived from these data after the data have been retrieved from BLS.gov.')
    SERIES = {'CUUR0000SA0': 'index 1982-84=100', 'LNS14000000': 'percent', 'CES0000000001': 'thousand persons'}

    def pages(self, client, checkpoint=None, since=None):
        last = client.now().year
        body, _ = client.get('https://api.bls.gov/publicAPI/v1/timeseries/data/', data=dict(seriesid=list(self.SERIES), startyear=str(last - 9), endyear=str(last)))
        yield self.parse(body, client.now())

    def parse(self, body, now=None):
        j = load(body)
        if need(j, 'status') != 'REQUEST_SUCCEEDED':
            if 'threshold' in str(j.get('message')):
                raise RetryLater('api.bls.gov: daily request limit reached', (now or datetime.now(timezone.utc)) + timedelta(hours=12))
            raise Drift('the source answered ' + str(j['status'])[:80], j.get('message'))
        got = need(j, 'Results', 'series')
        if sorted(x.get('seriesID') for x in got) != sorted(self.SERIES):
            raise Drift('other series were returned')

        def build(y):
            s, x = y
            if not re.fullmatch(r'M(0[1-9]|1[0-2])', x['period']):
                return None  # annual averages
            v = num(x['value'], (None, '', '-'))
            if v is not None and v <= 0:
                raise ValueError('must be positive')
            notes = [f for f in x.get('footnotes', []) if f]
            return self.obs('bls.' + s, f'{x["year"]}-{x["period"][1:]}-01', v, self.SERIES[s], f'https://data.bls.gov/timeseries/{s}', {'year': x['year'], 'period': x['period'], 'value': x['value'], 'footnotes': notes},
                            locator=f'{s} {x["year"]} {x["period"]}', confidence_reason='Official series; release time not supplied' + ('; preliminary' if any(f.get('code') == 'P' for f in notes) else ''))
        rows, bad = each([(g['seriesID'], x) for g in got for x in g['data']], build)
        return Page(body, rows, bad)


def registry(ciks=(), ncts=(), sponsors=(), applications=()):
    return {a.name: a for a in (BankOfCanada(), EIA(), FRED(), SEC(ciks), ClinicalTrials(ncts, sponsors), OpenFDA(applications), OpenFDALetters(), CFTC(), Treasury(), BLS())}
