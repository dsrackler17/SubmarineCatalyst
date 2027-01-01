"""Look for things that must not be published. Read-only, no network.

  python3 -m sc.prepublish [--history]

Values are never printed, only the file, the line and the kind. Exit code 1 if
something blocks publishing. Keys in old commits are listed apart: removing them
from files does not help, they must be replaced at the provider."""
import fnmatch
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SECRET = {
    'Stripe secret key': r'\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{10,}', 'Stripe webhook secret': r'\bwhsec_[A-Za-z0-9]{10,}', 'Supabase secret key': r'\bsb_secret_[\w-]{10,}',
    'private key': r'-----BEGIN (?:\w+ )*PRIVATE KEY', 'AWS key': r'\bAKIA[0-9A-Z]{16}\b', 'GitHub token': r'\bgh[pousr]_[A-Za-z0-9]{30,}', 'AI provider key': r'\bsk-(?:ant|proj|or)-[\w-]{16,}',
    'market data key': r"(?:polygonApiKey|finnhubApiKey|POLY_KEY|FINNHUB_KEY|POLYGON_API_KEY|FINNHUB_API_KEY|EIA_API_KEY|FRED_API_KEY)\b[^;\n]{0,80}?['\"](?!demo-|POLY-SECRET|FIN-SECRET)(?=\w*[a-z])(?=\w*\d)\w{16,}['\"]",
    'key in an address': r'(?:apiKey|api_key|token)=(?!\$|\{|<)[A-Za-z0-9_]{16,}', 'password in an address': r'postgres(?:ql)?://[^\s:/]+:[^\s@/]{4,}@'}
JWT = re.compile(r'eyJ[\w-]{10,}\.(eyJ[\w-]+)\.[\w-]+')
DATA = {'.csv', '.tsv', '.xlsx', '.xls', '.parquet', '.sql.gz', '.dump', '.db', '.sqlite', '.zip', '.env', '.pem', '.key'}


def git(*a):
    return subprocess.run(['git', '-C', str(ROOT), *a], capture_output=True, text=True, errors='replace', check=True).stdout


def kinds(text):
    import base64
    found = [k for k, p in SECRET.items() if re.search(p, text)]
    for m in JWT.finditer(text):
        body = base64.urlsafe_b64decode(m.group(1) + '=' * (-len(m.group(1)) % 4))
        if b'service_role' in body:
            found.append('Supabase service key')
    return found


def served(files):
    """What the website serves: every tracked file not named in .assetsignore."""
    skip = [x.strip() for x in (ROOT / '.assetsignore').read_text().splitlines() if x.strip() and x[0] != '#']
    return [f for f in files if not any(fnmatch.fnmatch(f.split('/')[0], s) or f == s for s in skip)]


def scan(files):
    out = []
    for f in files:
        p = ROOT / f
        if p.suffix.lower() in DATA or p.name.startswith('.env'):
            out.append((f, 0, 'data or secret file'))
        if p.is_file() and p.stat().st_size < 5_000_000:
            for n, line in enumerate(p.read_text(encoding='utf-8', errors='replace').splitlines(), 1):
                out += [(f, n, k) for k in kinds(line)]
    return out


def history():
    """Kinds of secret that any past commit added: {(kind, file): first commit}."""
    found, commit, file = {}, '', ''
    for line in git('log', '--all', '--reverse', '-p', '--no-color', '--format=commit %h').splitlines():
        if line.startswith('commit '):
            commit = line[7:]
        elif line.startswith('+++ b/'):
            file = line[6:]
        elif line.startswith('+'):
            for k in kinds(line[:20000]):
                found.setdefault((k, file), commit)
    return found


if __name__ == '__main__':
    files = git('ls-files', '--cached', '--others', '--exclude-standard').splitlines()
    files = [f for f in files if (ROOT / f).is_file()]
    web, bad = served(files), scan(files)
    print(f'{len(files)} files, {len(web)} of them served by the website')
    print('Blocking:', 'none' if not bad else '')
    for f, n, k in bad:
        print(f'  {f}:{n}  {k}')
    if '--history' in sys.argv:
        old = history()
        print('In past commits (replace at the provider):', 'none' if not old else '')
        for (k, f), c in sorted(old.items()):
            print(f'  {f}  {k}  first in {c}')
    sys.exit(bool(bad))
