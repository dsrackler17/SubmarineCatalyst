"""Talks to Postgres through psql, as the restricted worker. Connection settings
come from the usual PG* environment variables, so no password reaches argv.
Every write goes through a sc_lab function: the worker has no table rights."""
import json
import os
import subprocess


def literal(x):
    return "'" + (x if isinstance(x, str) else json.dumps(x, allow_nan=False)).replace("'", "''") + "'"


class StoreError(Exception):
    pass


class Store:
    def __init__(self, role='sc_worker', env=None):
        self.role, self.env = role, {**os.environ, **(env or {})}

    def sql(self, text):
        script = f"set client_min_messages=warning;\nset standard_conforming_strings=on;\nset role {self.role};\n{text}"
        p = subprocess.run(['psql', '-XqAt', '-v', 'ON_ERROR_STOP=1', '-f', '-'], input=script, text=True, capture_output=True, env=self.env)
        if p.returncode:
            raise StoreError(p.stderr.strip()[:500])
        return p.stdout.strip()

    def call(self, fn, arg):
        out = self.sql(f'select sc_lab.{fn}({literal(arg)});')
        return json.loads(out) if out and out[0] in '{[' else out

    def ingest(self, source, page_kind, rows, raw_sha256, size=2000):
        total = {'new': 0, 'unchanged': 0, 'rejected': 0}
        fn = 'ingest_observations' if page_kind == 'observation' else 'ingest_records'
        for i in range(0, len(rows), size):
            got = self.call(fn, {'source': source, 'raw_sha256': raw_sha256, 'rows': rows[i:i + size]})
            for k in total:
                total[k] += got[k]
        return total

    def checkpoint(self, source):
        out = self.sql(f'select sc_lab.last_checkpoint({literal(source)});')
        return json.loads(out) if out else None

    def quarantine(self, source, reason, raw_sha256, sample, rows):
        self.call('quarantine_batch', dict(source=source, reason=reason, raw_sha256=raw_sha256, sample=sample, rows=rows))

    def run(self, record):
        self.call('record_run', record)


class DryRun:
    """Parses and counts. Writes nothing anywhere."""
    def checkpoint(self, source): return None
    def ingest(self, source, kind, rows, raw, size=0): return {'new': 0, 'unchanged': 0, 'rejected': 0}
    def quarantine(self, *a): pass
    def run(self, record): pass
