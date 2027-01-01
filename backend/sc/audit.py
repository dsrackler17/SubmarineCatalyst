"""Data-quality counts by source and month, each with its denominator.

  python -m sc.audit export.csv [--as-of 2027-01-01] [--issuers issuers.txt] [--label "what this file is"]

Reads a private CSV export. Prints counts only, never row values. A count is a
prompt for review, not a finding of error: 75, 77.5 and 78 are not flagged."""
import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date

from .adapters import num
from .biotech import guidance

FIELDS = ('indication', 'poa', 'net_edge_score', 'runway_months', 'runway_trustworthy', 'stn_score')


def audit(rows, as_of, issuers=None, stale_days=7):
    groups, seen, dates = defaultdict(Counter), defaultdict(list), defaultdict(set)
    for r in rows:
        s = lambda k: (r.get(k) or '').strip()
        a, b, prec = guidance(s('date'))
        key = (s('source') or 'unattributed', a.isoformat()[:7] if a else 'no date')
        c = groups[key]
        c['rows'] += 1
        for f in FIELDS:
            if f in r and not s(f):
                c['missing_' + f] += 1
        if prec == 'unknown':
            c['date_missing_or_invalid'] += 1
        elif prec == 'window':
            c['date_is_window'] += 1
        for f in ('poa', 'net_edge_score', 'stn_score'):
            try:
                v = num(s(f))
            except ValueError:
                c['invalid_' + f] += 1
                continue
            if v == 0:
                c['zero_' + f] += 1
            if f == 'poa' and v is not None:
                c['unit_conflict_poa'] += 0 < v <= 1
                c['out_of_range_poa'] += not 0 <= v <= 100
        upd = s('updated_at')[:10]
        if 'updated_at' in r:
            if not upd:
                c['staleness_unknown'] += 1
            elif (as_of - date.fromisoformat(upd)).days > stale_days:
                c['stale'] += 1
        if issuers is not None and s('ticker').upper() not in issuers:
            c['orphan_issuer'] += 1
        norm = lambda k: ' '.join(s(k).lower().split())
        ident = tuple(norm(k) for k in ('ticker', 'drug', 'indication', 'event_type'))
        if all(ident):
            seen[ident + (norm('date'),)].append(key)
            dates[ident].add(norm('date'))
        else:
            c['incomplete_identity'] += 1
    for ident, keys in seen.items():
        if len(keys) > 1:
            for k in keys:
                groups[k]['in_possible_duplicate_group'] += 1
        if len(dates[ident[:4]]) > 1:
            for k in keys:
                groups[k]['in_conflicting_date_group'] += 1
    return [dict(source=k[0], month=k[1], **{x: n for x, n in sorted(c.items()) if n or x == 'rows'}) for k, c in sorted(groups.items())]


def markdown(table, label):
    checks = sorted({k for r in table for k in r} - {'source', 'month', 'rows'})
    out = [f'### {label}', '', '| Check | ' + ' | '.join(f'{r["source"]} {r["month"]}' for r in table) + ' | All |', '|---|' + '---:|' * (len(table) + 1)]
    total = sum(r['rows'] for r in table)
    for c in checks:
        out.append(f'| {c.replace("_", " ")} | ' + ' | '.join(f'{r.get(c, 0)} / {r["rows"]}' for r in table) + f' | {sum(r.get(c, 0) for r in table)} / {total} |')
    return '\n'.join(out)


def main(argv=None):
    p = argparse.ArgumentParser(prog='sc.audit')
    p.add_argument('export')
    p.add_argument('--as-of', default=date.today().isoformat())
    p.add_argument('--issuers')
    p.add_argument('--label', default='Unlabelled export')
    p.add_argument('--markdown', action='store_true')
    a = p.parse_args(argv)
    issuers = {x.strip().upper() for x in open(a.issuers)} if a.issuers else None
    with open(a.export, encoding='utf-8-sig', newline='') as h:
        t = audit(csv.DictReader(h), date.fromisoformat(a.as_of), issuers)
    print(markdown(t, a.label) if a.markdown else json.dumps(dict(label=a.label, groups=t), indent=1))


if __name__ == '__main__':
    sys.exit(main())
