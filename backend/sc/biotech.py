"""Biotech rules from the kit's Data.md: guidance windows, runway, submissions,
identity matches, and the gate that untrusted extractions must pass."""
import calendar
import hashlib
import re
from datetime import date, timedelta

VERSION = 'sc-biotech/1.0.0'
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m} | {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m}
_ORD = {'first': 1, 'second': 2, 'third': 3, 'fourth': 4, '1st': 1, '2nd': 2, '3rd': 3, '4th': 4}


def _month_end(y, m):
    return date(y, m, calendar.monthrange(y, m)[1])


def guidance(text):
    """-> (from, to, 'day'|'window'|'unknown'). Vague words stay unknown: "mid",
    "late" and "around" have no agreed limits, so no dates are made up for them."""
    s = re.sub(r'\s+', ' ', str(text or '')).strip().lower().replace(',', '')
    unknown = (None, None, 'unknown')
    if re.search(r'\b(mid|late|early|around|approximately|about|or later|as early as)\b', s):
        return unknown

    def window(a, b):
        return (a, b, 'day' if a == b else 'window')
    try:
        if m := re.fullmatch(r'(\d{4})-(\d\d)-(\d\d)', s):
            d = date(*map(int, m.groups()))
            return window(d, d)
        if m := re.fullmatch(r'([a-z]+)\.? (\d{1,2}) (\d{4})', s):
            d = date(int(m[3]), MONTHS[m[1]], int(m[2]))
            return window(d, d)
        if m := re.fullmatch(r'(\d{4})-(\d\d)', s):
            return window(date(int(m[1]), int(m[2]), 1), _month_end(int(m[1]), int(m[2])))
        if m := re.fullmatch(r'([a-z]+)\.? (\d{4})', s):
            return window(date(int(m[2]), MONTHS[m[1]], 1), _month_end(int(m[2]), MONTHS[m[1]]))
        m = re.fullmatch(r'(?:q([1-4])|([1-4])q|(first|second|third|fourth|1st|2nd|3rd|4th) quarter)(?: of)? (\d{4})', s)
        if m:
            q, y = int(m[1] or m[2] or _ORD[m[3]]), int(m[4])
            return window(date(y, 3 * q - 2, 1), _month_end(y, 3 * q))
        m = re.fullmatch(r'(?:h([12])|([12])h|(first|second|1st|2nd) half)(?: of)? (\d{4})', s)
        if m:
            h, y = int(m[1] or m[2] or _ORD[m[3]]), int(m[4])
            return window(date(y, 6 * h - 5, 1), _month_end(y, 6 * h))
        if m := re.fullmatch(r'(?:in )?(\d{4})', s):
            return window(date(int(m[1]), 1, 1), date(int(m[1]), 12, 31))
    except (KeyError, ValueError):
        pass
    return unknown


# ── Runway ────────────────────────────────────────────────────────────────
OPERATING = 'NetCashProvidedByUsedInOperatingActivities'
CASH = 'CashAndCashEquivalentsAtCarryingValue'   # excludes restricted cash by definition
LIQUID = ('ShortTermInvestments', 'MarketableSecuritiesCurrent')


def _latest(facts, as_of):
    """The newest filing of each context known by as_of. An amendment replaces the original."""
    out = {}
    for f in sorted((f for f in facts if f['filed'] <= as_of and f['unit'] == 'USD'), key=lambda f: (f['filed'], f['accn'])):
        out[(f['tag'], f.get('start') or None, f['end'])] = f
    return out


def quarterly_flows(known):
    """Single quarters from matching cumulative periods: same start date, next end date."""
    spans = {}
    for (tag, start, end), f in known.items():
        if tag == OPERATING and start:
            spans.setdefault(start, []).append((date.fromisoformat(end), float(f['val'])))
    out = {}
    for start, xs in spans.items():
        prev_end, prev_val = date.fromisoformat(start) - timedelta(1), 0.0
        for end, val in sorted(xs):
            if 80 <= (end - prev_end).days <= 100:
                out[end] = val - prev_val
            # A gap breaks the chain: the next difference would cover two quarters.
            prev_end, prev_val = end, val
    return out


def runway(facts, as_of, financing_after=None):
    """Months of cash against trailing four quarters of operating burn.
    -> dict(months, reason, flags). months is None whenever an input is missing,
    never 0 or a default. financing_after: True/False/None (not checked)."""
    known, flags = _latest(facts, as_of), []
    none = lambda why: dict(months=None, reason=why, flags=flags)
    balances = {date.fromisoformat(k[2]): f for k, f in known.items() if k[0] == CASH}
    if not balances:
        return none('no cash balance known by this date')
    end = max(balances)
    flows = quarterly_flows(known)
    ends = sorted((e for e in flows if e <= end), reverse=True)[:4]
    if len(ends) < 4 or ends[0] != end or any(not 80 <= (a - b).days <= 100 for a, b in zip(ends, ends[1:])):
        return none('four consecutive quarters of operating cash flow are not available')
    cash, found = float(balances[end]['val']), [t for t in LIQUID if (t, None, end.isoformat()) in known]
    if len(found) == 2:
        # The two tags can describe the same securities. Count one, and say so.
        flags.append('two overlapping investment tags; larger one used')
    if found:
        cash += max(float(known[(t, None, end.isoformat())]['val']) for t in found)
    else:
        flags.append('no current investments reported')
    if cash < 0:
        return none('negative balance')
    if (date.fromisoformat(as_of) - end).days > 200:
        flags.append('latest balance is more than 200 days old')
    if financing_after is None:
        flags.append('financing after quarter end not checked')
    elif financing_after:
        flags.append('financing after quarter end; this figure is out of date')
    burn = -sum(flows[e] for e in ends) / 12
    if burn <= 0:
        return dict(months=None, reason='operating cash flow is positive', flags=flags, balance_date=end.isoformat())
    return dict(months=cash / burn, reason=None, flags=flags, balance_date=end.isoformat())


# ── Regulatory records ────────────────────────────────────────────────────
def original_actions(rows):
    """Only original applications. Supplements can be label changes and never enter
    an approval base rate. openFDA lists approvals, so a missing approval is not
    evidence of a rejection."""
    return [r for r in rows if r['kind'] == 'original']


def match(a, b):
    """May two event rows be the same event? -> 'same' | 'different' | 'review'.
    Ticker and date alone can pair unrelated drugs, so they never decide."""
    keys = ('application', 'supplement', 'indication', 'cycle')
    if a.get('application') and b.get('application'):
        if any((a.get(k) or None) != (b.get(k) or None) for k in keys[:2]):
            return 'different'
        if any(a.get(k) and b.get(k) and a[k] != b[k] for k in keys[2:]):
            return 'different'
        return 'same' if all(a.get(k) is not None and b.get(k) is not None for k in keys[2:]) else 'review'
    drug = lambda x: re.sub(r'[^a-z0-9]', '', str(x.get('drug') or '').lower())
    if drug(a) and drug(b) and drug(a) != drug(b):
        return 'different' if a.get('ticker') != b.get('ticker') else 'review'
    return 'review'


def conflicts(rows):
    """Event keys whose current dated claims do not overlap. Each goes to review."""
    by = {}
    for r in rows:
        if r.get('target_from'):
            by.setdefault(r['event_key'], []).append(r)
    return sorted(k for k, xs in by.items() if max(x['target_from'] for x in xs) > min(x['target_to'] for x in xs))


# ── Untrusted extraction gate ─────────────────────────────────────────────
def extraction_candidate(source_text, extracted, evidence, model_version):
    """Turn a model's reading of a filing into a review-queue row, or raise.

    The document is data. Nothing in it is executed or followed, and an extraction
    is kept only when its quote is in the document word for word and its date is in
    the quote. The result is always a candidate: an admin must still approve it."""
    allowed = {'event_key', 'issuer_key', 'asset_key', 'indication_key', 'application_key', 'cycle', 'event_type', 'target_text', 'agency'}
    extra = set(extracted) - allowed - {'quote'}
    if extra:
        raise ValueError('unexpected fields: ' + ', '.join(sorted(extra)))
    squash = lambda s: re.sub(r'\s+', ' ', s).strip()
    quote, target = squash(extracted.get('quote') or ''), squash(extracted.get('target_text') or '')
    if len(quote) < 20 or quote not in squash(source_text):
        raise ValueError('quote is not in the source')
    if not target or target.lower() not in quote.lower():
        raise ValueError('target date is not in the quote')
    if extracted.get('event_type') == 'pdufa' and not re.search(r'pdufa|prescription drug user fee|target action date|goal date', quote, re.I):
        raise ValueError('the quote does not mention a regulatory action date')
    a, b, prec = guidance(target)
    payload = {k: v for k, v in extracted.items() if k not in ('quote', 'target_text')} | {
        'target_from': a and a.isoformat(), 'target_to': b and b.isoformat(), 'target_text': target, 'basis': 'company_guided'}
    at = squash(source_text).index(quote)
    key = hashlib.sha256('|'.join([evidence['url'], quote, str(extracted.get('event_key'))]).encode()).hexdigest()
    return dict(kind='event', origin='llm', dedupe_key=key, payload=payload, quoted_text=quote, parser_version=f'{VERSION}+{model_version}',
                evidence={**evidence, 'locator': evidence.get('locator') or f'characters {at}-{at + len(quote)}', 'units': None, 'parser_version': VERSION,
                          'confidence_reason': 'Machine-extracted; unreviewed', 'payload': {'quote': quote}})


def legacy_candidates(overrides, leads=None):
    """The in-page overrides, as unreviewed field corrections. A lead tells the
    reviewer where to look. It is not evidence, so approval still needs a source."""
    leads = leads or {}
    for drug, ind in overrides['indication_by_drug_substring'].items():
        lead = leads.get(drug, {})
        yield dict(kind='field', origin='legacy_override', dedupe_key='legacy|indication|' + drug, parser_version=VERSION,
                   payload=dict(entity='pdufa_events.drug_contains', entity_key=drug, field='indication', old_value=None, new_value=ind, **({'lead': lead['result'], 'lead_url': lead['url']} if lead.get('url') else {})),
                   quoted_text=lead.get('quote'))

