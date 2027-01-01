"""Feeds that need a contract, a rights review, or an archive we do not hold.

Each reads a CSV delivered to a private folder and checks it. All are off. One is
turned on only by a licence record naming the agreement and permitting display;
code alone cannot enable it. Columns are the minimum point-in-time fields."""
import csv
import io
import json
from datetime import date, datetime
from pathlib import Path

from .adapters import Drift, Page, VERSION, each, num

FEEDS = {
    'consensus': dict(why='Frozen pre-release expectations need a vendor contract. Without them no surprise score is shown.',
                      columns=['series', 'period', 'consensus', 'units', 'snapshot_at', 'release_at']),
    'futures_chain': dict(why='Exchange settlement history by contract needs display rights.',
                          columns=['contract', 'trade_date', 'expiry', 'settle', 'units', 'published_at']),
    'noaa_forecast_archive': dict(why='Forecasts as issued, not realized weather. The archive has not been acquired.',
                                  columns=['region', 'valid_date', 'heating_degree_days', 'issued_at']),
    'usda_crop_condition': dict(why='Quick Stats needs a key, and no view uses it yet.',
                                columns=['commodity', 'week_ending', 'percent_good_excellent', 'published_at']),
    'equity_history': dict(why='Event studies need delisted names, halts and corporate actions, under licence.',
                           columns=['issuer_key', 'session_date', 'adjusted_close', 'sector_benchmark_close', 'halted', 'delisted', 'published_at']),
    'issuer_news': dict(why='Historical issuer news needs redistribution rights.',
                        columns=['issuer_key', 'published_at', 'url', 'headline']),
}
TIMES = {'snapshot_at', 'release_at', 'published_at', 'issued_at'}
DATES = {'trade_date', 'expiry', 'valid_date', 'week_ending', 'session_date'}
NUMBERS = {'consensus', 'settle', 'heating_degree_days', 'percent_good_excellent', 'adjusted_close', 'sector_benchmark_close'}


def licence_ok(name, folder):
    """The licence record is a JSON file kept beside the private data."""
    f = Path(folder) / f'{name}.licence.json'
    if not f.is_file():
        return False, 'no licence record'
    r = json.loads(f.read_text())
    for k in ('agreement', 'reviewed_by', 'reviewed_on', 'expires_on', 'display_permitted'):
        if not r.get(k):
            return False, 'licence record lacks ' + k
    if r['display_permitted'] is not True or date.fromisoformat(r['expires_on']) < date.today():
        return False, 'display not permitted or licence expired'
    return True, r['agreement']


def parse(name, body):
    want = FEEDS[name]['columns']
    reader = csv.DictReader(io.StringIO(body.decode('utf8')))
    if reader.fieldnames != want:
        raise Drift(f'{name} columns are {reader.fieldnames}, expected {want}')

    def build(r):
        out = {}
        for k, v in r.items():
            if v is None or v == '':
                raise ValueError(k + ' is blank')
            if k in TIMES:
                t = datetime.fromisoformat(v.replace('Z', '+00:00'))
                if t.tzinfo is None:
                    raise ValueError(k + ' has no time zone')
                out[k] = t.isoformat()
            elif k in DATES:
                out[k] = date.fromisoformat(v).isoformat()
            else:
                out[k] = num(v) if k in NUMBERS else v
        if name == 'consensus' and out['snapshot_at'] >= out['release_at']:
            raise ValueError('consensus captured after the release')
        return dict(key='|'.join(r[c] for c in want if c not in NUMBERS), payload=out, parser_version=VERSION)
    return Page(body, *each(list(reader), build))
