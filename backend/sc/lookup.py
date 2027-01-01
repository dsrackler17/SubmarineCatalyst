"""Look for primary evidence for records that have none. Proposes only: each result
is a place for a reviewer to look, with the words that were found there.

  python3 -m sc.lookup records.json > proposals.json

Input: a list of {"kind": "indication"|"approval"|"crl", "drug", "claim", "date", "company"}.
Sources: openFDA labels, approvals and complete response letters; ClinicalTrials.gov."""
import json
import re
import sys
from datetime import datetime

from .http import Client, SourceError

LABEL, DRUGS, LETTERS = ('https://api.fda.gov/drug/label.json', 'https://api.fda.gov/drug/drugsfda.json', 'https://api.fda.gov/transparency/crl.json')
TRIALS = 'https://clinicaltrials.gov/api/v2/studies'
STOP = {'disease', 'syndrome', 'of', 'the', 'and', 'in', 'type', 'with', 'for', 'treatment', 'patients', 'adults', 'generalized', 'recurrent', 'seasonal', 'complicated'}
ALSO = {'adhd': 'attention deficit', 'nsclc': 'non-small cell lung', 'uti': 'urinary tract', 'rsv': 'respiratory syncytial', 'esrd': 'kidney disease', 'her2-': 'her2', 'er+': 'estrogen receptor', 'hr+': 'hormone receptor', 'ntrk+': 'ntrk', 'ros1+': 'ros1',
        'contraception': 'pregnancy', 'hyperphosphatemia': 'phosphorus'}


def words(claim):
    w = [x for x in re.findall(r"[a-z0-9+'-]+", claim.lower().replace("'s", '')) if x not in STOP and len(x) > 1]
    return [(x[:-2] if len(x) > 8 else x, ALSO.get(x, x)) for x in w]  # keratosis, keratoses


def overlap(claim, text):
    w, t = words(claim), text.lower()
    return sum(a in t or b in t for a, b in w) / len(w) if w else 0


def sentence(claim, text):
    parts = [s.strip() for s in re.split(r'(?<=[.;:])\s+|•', re.sub(r'\s+', ' ', text)) if len(s.strip()) > 15]
    best = max(parts, key=lambda s: overlap(claim, s), default='')
    return best[:300]


def safe(s):
    return re.sub(r'[^A-Za-z0-9 .-]', ' ', str(s or '')).strip()


class Lookup:
    def __init__(self, client=None):
        self.c = client or Client(['api.fda.gov', 'clinicaltrials.gov'], budget=600)

    def get(self, url, params):
        try:
            return json.loads(self.c.get(url, params)[0])
        except SourceError as e:
            if '404' in str(e):
                return {}          # openFDA answers 404 when nothing matches
            raise

    def indication(self, r):
        d, claim = safe(r['drug']), r['claim']
        got = self.get(LABEL, {'search': f'openfda.brand_name:"{d}" OR openfda.generic_name:"{d}" OR openfda.substance_name:"{d}"', 'limit': 10}).get('results', [])
        found = [(overlap(claim, ' '.join(x.get('indications_and_usage', []))), x) for x in got if x.get('indications_and_usage')]
        if found:
            score, x = max(found, key=lambda f: f[0])
            text = ' '.join(x['indications_and_usage'])
            return dict(result='supported' if score >= .6 else 'differs', where='FDA label, Indications and Usage', url='https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=' + x['set_id'], quote=sentence(claim, text))
        s = self.get(TRIALS, {'query.intr': d, 'pageSize': 20, 'fields': 'NCTId,Condition,OverallStatus'}).get('studies', [])
        tried = [(overlap(claim, ' '.join(c)), x['protocolSection']['identificationModule']['nctId'], c) for x in s for c in [x['protocolSection'].get('conditionsModule', {}).get('conditions', [])]]
        if tried:
            score, nct, cond = max(tried, key=lambda t: t[0])
            return dict(result='trial only' if score >= .5 else 'differs', where='ClinicalTrials.gov, Conditions', url='https://clinicaltrials.gov/study/' + nct, quote='; '.join(cond)[:300])
        return dict(result='nothing found')

    def approval(self, r):
        d = safe(r['drug'])
        for x in self.get(DRUGS, {'search': f'openfda.brand_name:"{d}" OR openfda.generic_name:"{d}" OR products.brand_name:"{d}" OR products.active_ingredients.name:"{d}"', 'limit': 20}).get('results', []):
            for s in x.get('submissions', []):
                if s['submission_type'] == 'ORIG' and s.get('submission_status') == 'AP':
                    day = datetime.strptime(s['submission_status_date'], '%Y%m%d').date().isoformat()
                    if r.get('date') and day[:4] != r['date'][:4]:
                        continue
                    return dict(result='supported' if day == r.get('date') else 'date differs', found_date=day, where=f'openFDA, {x["application_number"]} ORIG-{s["submission_number"]}', url=f'{DRUGS}?search=application_number:{x["application_number"]}', quote=f'{x.get("sponsor_name")}: approved {day}')
        return dict(result='nothing found')

    def crl(self, r):
        co = safe(r.get('company')).split(' ')[0]
        rows = self.get(LETTERS, {'search': f'company_name:"{co}"', 'limit': 50}).get('results', []) if co else []
        near = []
        for x in rows:
            day = datetime.strptime(x['letter_date'], '%m/%d/%Y').date().isoformat()
            near.append((day == r.get('date'), day, x))
        hit = next((n for n in near if n[0]), None) or (near[0] if near else None)
        if not hit:
            return dict(result='nothing found', note='The FDA does not publish every letter.')
        x = hit[2]
        return dict(result='supported' if hit[0] else 'date differs', found_date=hit[1], where=f'FDA letter, {", ".join(x["application_number"])}', url='https://download.open.fda.gov/crl/' + x['file_name'], quote=f'{x["letter_type"]}, {x["company_name"]}, {x["letter_date"]}', names_form_483=bool(re.search(r'form\s+(fda\s+)?483', x.get('text') or '', re.I)))

    def run(self, records):
        return [{**r, **getattr(self, {'indication': 'indication', 'approval': 'approval', 'crl': 'crl'}[r['kind']])(r)} for r in records]


if __name__ == '__main__':
    with open(sys.argv[1], encoding='utf-8') as h:
        out = Lookup().run(json.load(h))
    json.dump(out, sys.stdout, indent=1, ensure_ascii=False)
