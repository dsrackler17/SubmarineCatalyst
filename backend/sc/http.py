"""One HTTP client for every job: request budget, backoff with jitter, Retry-After,
host allowlist, and no credentials in errors. Standard library only."""
import json
import random
import re
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

AGENT = 'ResearchDataClient/1.0'
RETRY = {408, 425, 429, 500, 502, 503, 504}
MAX_BODY = 200 * 1024 * 1024
_SECRET = re.compile(r'((?:api_key|apikey|key|token)=)[^&\s]+', re.I)


def redact(s):
    return _SECRET.sub(r'\1REDACTED', str(s))


class BudgetExceeded(Exception):
    """The run used its request budget. The checkpoint lets the next run continue."""


class RetryLater(Exception):
    def __init__(self, message, at=None):
        super().__init__(redact(message))
        self.at = at


class SourceError(Exception):
    def __init__(self, message, status=None):
        super().__init__(redact(message))
        self.status = status


class _SameHost(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        a, b = urlsplit(req.full_url), urlsplit(newurl)
        if b.scheme != 'https' or a.hostname != b.hostname:
            raise SourceError('Refused redirect to ' + str(b.hostname))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _transport(url, headers, timeout, data=None):
    """-> (status, headers, body). Raises URLError or TimeoutError on a failed connection."""
    try:
        with build_opener(_SameHost).open(Request(url, data=data, headers=headers), timeout=timeout) as r:
            body = r.read(MAX_BODY + 1)
            if len(body) > MAX_BODY:
                raise SourceError('Response too large')
            return r.status, dict(r.headers), body
    except HTTPError as e:
        return e.code, dict(e.headers or {}), e.read(2000)


def retry_after(value, now):
    """Seconds to wait, from either form of the header. None when absent or unreadable."""
    if not value:
        return None
    if re.fullmatch(r'\d+', value.strip()):
        return int(value)
    try:
        return max(0.0, (parsedate_to_datetime(value) - now).total_seconds())
    except (TypeError, ValueError):
        return None


class Client:
    def __init__(self, hosts, budget=100, attempts=5, max_wait=60, min_interval=0.25, timeout=45,
                 transport=_transport, sleep=time.sleep, rand=random.random, now=lambda: datetime.now(timezone.utc)):
        self.hosts, self.budget, self.attempts, self.max_wait = set(hosts), budget, attempts, max_wait
        self.min_interval, self.timeout = min_interval, timeout
        self.transport, self.sleep, self.rand, self.now = transport, sleep, rand, now
        self.requests = 0

    def get(self, url, params=None, headers=None, data=None):
        """-> (body, headers). Secrets belong in params or headers; neither is ever logged.
        data: JSON for the sources that take a query as a POST body. It changes nothing there."""
        u = urlsplit(url)
        if u.scheme != 'https' or u.hostname not in self.hosts:
            raise SourceError('Host not allowed: ' + str(u.hostname))
        full = url + (('&' if u.query else '?') + urlencode(params, doseq=True) if params else '')
        for n in range(self.attempts):
            if self.requests >= self.budget:
                raise BudgetExceeded(f'{self.budget} requests used')
            if self.requests:
                self.sleep(self.min_interval)
            self.requests += 1
            wait, why = None, ''
            try:
                status, head, body = self.transport(full, {'User-Agent': AGENT, 'Accept': 'application/json', **({'Content-Type': 'application/json'} if data else {}), **(headers or {})}, self.timeout, *([json.dumps(data).encode()] if data else []))
                head = {k.lower(): v for k, v in head.items()}
                if status == 200:
                    return body, head
                if status not in RETRY:
                    raise SourceError(f'HTTP {status} from {u.hostname}', status)
                why, wait = f'HTTP {status}', retry_after(head.get('retry-after'), self.now())
            except (URLError, TimeoutError, ConnectionError) as e:
                why = type(e).__name__
            if wait is not None and wait > self.max_wait:
                raise RetryLater(f'{u.hostname}: {why}', self.now() + timedelta(seconds=wait))
            if n + 1 < self.attempts:
                # Full jitter, but never sooner than the server asked.
                self.sleep(max(wait or 0, self.rand() * min(self.max_wait, 2 ** n)))
        raise RetryLater(f'{u.hostname}: {why} after {self.attempts} attempts')
