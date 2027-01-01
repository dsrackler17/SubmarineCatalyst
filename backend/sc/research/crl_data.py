"""Build the CRL outcome cohort from two public FDA files.

Letters: https://open.fda.gov/transparency/crl  Approvals: https://open.fda.gov/apis/drug/drugsfda
Both are text from outside. Nothing in a letter is followed as an instruction."""
import re
from datetime import date

START = date(2024, 1, 1)
# Before 2024 the FDA file holds letters almost only for products approved later. Using
# them would select on the outcome, so they never enter a probability.
MONTHS = 'January February March April May June July August September October November December'.split()
DAY = r'(' + '|'.join(MONTHS) + r')\s+(\d{1,2}),?\s+(\d{4})'

HEADS = {
    'quality': r'PRODUCT QUALITY|CHEMISTRY,? MANUFACTURING|DRUG (?:PRODUCT|SUBSTANCE)|^CMC|BIOPHARMACEUTICS|^(?:QUALITY )?MICROBIOLOGY|DEVICE|PERFORMANCE TESTING|IMMUNOGENICITY',
    'facility': r'[FE]ACILIT(?:Y|IES)|MANUFACTURING SITE',
    'nonclinical': r'NON-?\s?CLINICAL|PHARMACOLOGY/TOXICOLOGY|TOXICOLOGY',
    'clinical': r'(?<!NON)(?<!NON-)(?<!NON )CLINICAL(?! OUTCOME)|STATISTICAL|BIOEQUIVALENCE|BIOSTATISTICS|EFFICACY',
    'human_factors': r'HUMAN FACTORS',
}
# These sections appear in nearly every letter and are not reasons for refusal by themselves.
ROUTINE = r'PRESCRIBING INFORMATION|CARTON AND|CONTAINER LABEL|PROPRIETARY NAME|SAFETY UPDATE|MEDICATION GUIDE|PATIENT LABELING|^LABELING|ADDITIONAL COMMENTS?|OTHER$|^OTHER IMPORTANT|RISK EVALUATION|SUBMISSION OF REMS|INSTRUCTIONS FOR USE|ADDITIONAL (?:NON-?)?APPROV'
# A request for another study in people, whatever its size.
TRIAL = re.compile(r'\b(?:conduct(?:ing)?|perform(?:ing)?|submit|provide|needs?|required|recommend|necessary)\b[^.]{0,200}?(?:(?:additional|new|another|second|multiregional|at least one)[^.]{0,80}?(?:trials?|stud(?:y|ies)|investigations?)|(?:bioequivalence|bioavailability|pharmacokinetics?(?: \(PK\))?|PK|BE|BA/BE|thorough QT|TQT) stud(?:y|ies)|a study that)'
                   r'|\b(?:additional|new|another|second)\b[^.]{0,80}?(?:trials?|stud(?:y|ies))\b[^.]{0,200}?\b(?:is|are|will be)\s+(?:necessary|needed|required)|\b(?:in|for) the new (?:BE|PK|bioequivalence) study', re.I | re.S)
# Reasons given in prose, for letters or sections without a heading.
PROSE = {
    'clinical': r'substantial\s+evidence\s+(?:of\s+effectiveness|consisting)|benefit[-/ ]+risk\s+(?:profile|assessment)|failed\s+to\s+demonstrate|effectiveness\s+of\s+\S+\s+has\s+not\s+been\s+established',
    'facility': r'inspection[^.]{0,200}(?:conveyed|deficienc|unresolved|objectionable|withhold)|satisfactory\s+resolution\s+of\s+(?:the|these)\s+(?:observations|deficiencies)|unable\s+to\s+(?:conduct|complete)[^.]{0,80}inspection|inspection[^.]{0,60}(?:is required|needed|could not)',
}
PRIOR = re.compile(r'constitut\w+\s+a\s+complete\s+response|complete\s+response\s+to\s+our|resubmission|(?:second|third)\s+(?:review\s+)?cycle', re.I)


def body(text):
    """The part between the decision sentence and the closing instructions."""
    m = re.search(r'cannot\s+approve\s+th|reasons?\s+for\s+this\s+action|recommendations\s+to\s+address', text, re.I)
    rest = text[m.end():] if m else text
    n = re.search(r'Within one year after the date of this letter|you are required to resubmit', rest, re.I)
    rest = rest[:n.start()] if n else rest
    # Comments the FDA marks as not affecting approval are not reasons.
    n = re.search(r'\n\s*ADDITIONAL COMMENTS?\b|not\s+approvability\s+issues', rest)
    return rest[:n.start()] if n else rest


def heading(line):
    """A short line in capitals, or in title case with nothing else on it."""
    line = re.sub(r'\(.*?\)', '', line)
    s = re.sub(r'\s+', ' ', re.sub(r'^[\W\d]+|[\W\d]+$', '', line)).strip()
    letters = re.sub(r'[^A-Za-z]', '', s)
    if not 5 <= len(s) <= 70 or not letters:
        return None
    capitals = sum(ch.isupper() for ch in letters) / len(letters) > .85
    titled = len(s) <= 45 and not line.rstrip().endswith(('.', ',', ';')) and all(w[0].isupper() or w in ('and', 'of') for w in re.findall(r'[A-Za-z]+', s))
    return s.upper() if capitals or titled else None


def classify(text):
    """-> dict of flags, or None when no reason can be read (redacted or damaged scan)."""
    b, found, clinical, on = body(text), set(), [], set()
    for line in b.split('\n'):
        h = heading(line)
        if h and re.search(ROUTINE, h):
            on = set()
        elif h and (got := {k for k, rx in HEADS.items() if re.search(rx, h)}):
            on, found = got, found | got
        elif 'clinical' in on or 'human_factors' in on:
            clinical.append(line)
    start = re.split(r'\n\s*(?:PRESCRIBING INFORMATION|CARTON AND|PROPRIETARY NAME|SAFETY UPDATE)', b)[0]
    for k, rx in PROSE.items():
        if re.search(rx, start, re.I | re.S):
            found.add(k)
    if re.search(r'will\s+not\s+approve\s+[^.]{0,80}until[^.]{0,80}approval\s+action', start, re.I | re.S):
        return dict({k: False for k in HEADS}, new_trial=False, other_product=True)
    if not found:
        return None
    out = {k: k in found for k in HEADS}
    asked = '\n'.join(clinical) if clinical else start
    return dict(out, new_trial=(out['clinical'] or out['human_factors']) and bool(TRIAL.search(asked)), other_product=False)


def category(f):
    """One label per letter, for pooling."""
    if f['other_product']:
        return 'waits for another product'
    cmc = f['quality'] or f['facility']
    other = [n for n in ('nonclinical', 'clinical', 'human_factors') if f[n]]
    if not other:
        return 'facility only' if not f['quality'] else 'quality only' if not f['facility'] else 'quality and facility'
    if f['clinical']:
        return ('manufacturing and clinical' if cmc else 'clinical, no manufacturing')
    return 'manufacturing and nonclinical' if cmc and f['nonclinical'] else 'nonclinical or human factors, other'


def day(s):
    m, d, y = s.split('/')
    return date(int(y), int(m), int(d))


def prior(text):
    """A letter that answers a resubmission says so in its opening."""
    m = re.search(r'cannot\s+approve\s+th', text, re.I)
    return bool(PRIOR.search(text[:m.start()] if m else text[:2500]))


def resubmitted(text):
    """(resubmission, earlier letter) when both dates are readable."""
    m = re.search(r'(?:dated|received)[^.]{0,80}?' + DAY + r'[^.]{0,120}?constitut\w+\s+a\s+complete\s+response\s+to\s+our\s+' + DAY, text, re.I | re.S)
    if not m:
        return None
    f = lambda a, b, c: date(int(c), [x.lower() for x in MONTHS].index(a.lower()) + 1, int(b))
    a, b = f(*m.groups()[:3]), f(*m.groups()[3:])
    return (a, b) if a > b else None


def number(x):
    m = re.match(r'\s*(NDA|BLA?)\s*0*(\d{5,6})', x or '')
    return (('BLA' if m[1].startswith('BL') else 'NDA') + m[2].zfill(6)) if m else None


def build(letters, approvals, through, start=START):
    """First letter per application since `start`. -> (rows, exclusions).

    approvals: {application: drugsfda result or None}. An application that is not listed has
    no approval on file, so it is unresolved at `through`, never counted as a failure."""
    out, skip, first = [], {}, {}

    def drop(why):
        skip[why] = skip.get(why, 0) + 1
    for r in sorted((r for r in letters if r.get('letter_date')), key=lambda r: day(r['letter_date'])):
        if day(r['letter_date']) < start:
            drop('before 2024: published only if later approved')
            continue
        if r.get('letter_type') != 'COMPLETE RESPONSE':
            drop('not a complete response letter')
            continue
        raw = (r.get('application_number') or [''])[0]
        k = number(raw)
        if not k:
            drop('no application number')
        elif re.search(r'/?\s*S-?\s*\d+', raw):
            drop('supplement to an approved product')
        elif re.match(r'BLA125', k):
            drop('biologic outside Drugs@FDA: no outcome source')
        elif k in first:
            drop('later letter for the same application')
            first[k]['later_letters'].append(r['letter_date'])
        else:
            first[k] = dict(r, k=k, later_letters=[])
    for k, r in first.items():
        d0, v = day(r['letter_date']), approvals.get(k)
        subs = (v or {}).get('submissions', [])
        acts = sorted((s['submission_status_date'], s['submission_status']) for s in subs if s.get('submission_type') == 'ORIG' and s.get('submission_status') in ('AP', 'TA') and s.get('submission_status_date'))
        dates = [(date(int(a[:4]), int(a[4:6]), int(a[6:])), t) for a, t in acts]
        if any(a <= d0 for a, _ in dates):
            drop('part of the application was approved on or before the letter date')
            continue
        f = classify(r.get('text') or '')
        if f is None:
            drop('reason not readable')
            continue
        hit = dates[0] if dates else None
        end = hit[0] if hit else through
        if (end - d0).days <= 0:
            drop('no follow-up')
            continue
        out.append(dict(application=k, company=r.get('company_name', ''), file=r['file_name'], letter_date=d0.isoformat(), months=(end - d0).days / 30.4375, approved=bool(hit), tentative=bool(hit and hit[1] == 'TA'),
                        biologic=k.startswith('BLA'), prior_crl=prior(r.get('text') or ''), later_letters=len(r['later_letters']), category=category(f), **f))
    return out, skip
