"""Run one source or all. Rerunnable: repeating a run adds nothing.

  python -m sc.jobs list
  python -m sc.jobs run boc_fx --dry-run
  python -m sc.jobs run all --watchlist /private/watchlist.json

One source failing does not stop the others. Exit codes: 0 fine, 1 a source
failed or was quarantined, 2 bad use. Alerts are JSON lines on stderr; nothing
is sent anywhere."""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .adapters import Drift, registry
from .feeds import FEEDS, licence_ok
from .http import BudgetExceeded, Client, RetryLater, SourceError, redact
from .store import DryRun, Store, StoreError

REPO = Path(__file__).resolve().parents[2]


def raw_dir():
    d = os.getenv('SC_RAW_DIR')
    if not d:
        return None
    p = Path(d).resolve()
    if p == REPO or REPO in p.parents:
        raise SystemExit('SC_RAW_DIR must be outside the repository, which is the public web root')
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    return p


def keep_raw(folder, source, body):
    """Content-addressed, private, and never overwritten."""
    h = hashlib.sha256(body).hexdigest()
    if folder:
        f = folder / source / h
        f.parent.mkdir(exist_ok=True, mode=0o700)
        if not f.exists():
            fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as out:
                out.write(body)
    return h


def alert(**kw):
    print(json.dumps({'level': 'alert', **kw}, default=str), file=sys.stderr)


def run(adapter, store, client=None, since=None, raws=None):
    now = client.now if client else lambda: datetime.now(timezone.utc)
    rec = dict(source=adapter.name, started_at=now().isoformat(), status='ok', rows_in=0, rows_new=0, rows_unchanged=0, rows_rejected=0, requests=0)
    missing = adapter.missing_env()
    if missing:
        rec.update(status='disabled', error='missing ' + ', '.join(missing))
        store.run(rec)
        return rec
    client = client or Client([adapter.host], budget=adapter.budget)
    try:
        for page in adapter.pages(client, store.checkpoint(adapter.name), since):
            h = keep_raw(raws, adapter.name, page.raw)
            got = store.ingest(adapter.name, adapter.kind, page.rows, h)
            if page.rejects:
                store.quarantine(adapter.name, 'invalid_rows', h, page.rejects[:5], len(page.rejects))
                rec['status'] = 'partial'
            rec['rows_in'] += len(page.rows) + len(page.rejects)
            rec['rows_new'] += got['new']
            rec['rows_unchanged'] += got['unchanged']
            rec['rows_rejected'] += got['rejected'] + len(page.rejects)
            if page.checkpoint:
                rec['checkpoint'] = page.checkpoint  # only after the page is stored
    except BudgetExceeded as e:
        rec.update(status='partial', error=str(e), next_retry_at=(now() + timedelta(hours=1)).isoformat())
    except Drift as e:
        store.quarantine(adapter.name, 'schema_drift: ' + str(e), None, e.sample, 0)
        rec.update(status='failed', error='schema drift: ' + str(e))
    except RetryLater as e:
        rec.update(status='failed', error=str(e), next_retry_at=(e.at or now() + timedelta(minutes=30)).isoformat())
    except (SourceError, StoreError) as e:
        rec.update(status='failed', error=redact(e), next_retry_at=(now() + timedelta(hours=6)).isoformat())
    except Exception as e:  # one broken source must not stop the rest
        rec.update(status='failed', error=f'{type(e).__name__}: {redact(e)}')
    rec['requests'] = client.requests
    try:
        store.run(rec)
    except StoreError as e:
        rec.update(status='failed', error='could not record the run: ' + str(e))
    if rec['status'] == 'failed' or rec['rows_rejected']:
        alert(source=adapter.name, status=rec['status'], error=rec.get('error'), rejected=rec['rows_rejected'])
    return rec


def main(argv=None):
    p = argparse.ArgumentParser(prog='sc.jobs')
    sub = p.add_subparsers(dest='cmd', required=True)
    sub.add_parser('list')
    r = sub.add_parser('run')
    r.add_argument('source')
    r.add_argument('--dry-run', action='store_true')
    r.add_argument('--since')
    r.add_argument('--watchlist', help='JSON with ciks, ncts, sponsors, applications')
    a = p.parse_args(argv)
    if a.cmd == 'list':
        for n, x in registry().items():
            m = x.missing_env()
            print(f'{n:24}{"disabled: set " + ", ".join(m) if m else "ready":34}{x.licence["status"]}')
        for n, x in FEEDS.items():
            ok, why = licence_ok(n, os.getenv('SC_FEED_DIR', '/nonexistent'))
            print(f'{n:24}{"ready" if ok else "disabled: " + why:34}{x["why"]}')
        return 0
    if a.since:
        datetime.strptime(a.since, '%Y-%m-%d')
    sources = registry(**(json.loads(Path(a.watchlist).read_text()) if a.watchlist else {}))
    if a.source != 'all' and a.source not in sources:
        p.error('unknown source ' + a.source)
    bad = False
    for n, x in sources.items():
        if a.source in ('all', n):
            rec = run(x, DryRun() if a.dry_run else Store(), since=a.since, raws=None if a.dry_run else raw_dir())
            print(json.dumps(rec))
            bad |= rec['status'] == 'failed'
    return int(bad)


if __name__ == '__main__':
    sys.exit(main())
