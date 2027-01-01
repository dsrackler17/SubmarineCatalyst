"""Chance of approval after a complete response letter: a hierarchical survival model.

  python -m sc.research.crl_recovery --fetch DIR     download the two FDA files
  python -m sc.research.crl_recovery DIR             fit, test and print the report
  python -m sc.research.crl_recovery DIR --store     also save the test and today's forecasts
                                                     (never shown until an administrator releases the model)

Every letter is followed until approval or until the data ends. Letters still open at the
end count for the time they were watched; they are never counted as failures. Small groups
are pulled toward the average of all letters by an amount learned from the data.

GATES were written before the first fit. Until all pass, pages show "Insufficient data"."""
import argparse
import json
import statistics as st
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from . import crl_data
from .protocol import block_ci, brier

VERSION = 'crl-recovery/1.0.0'
TARGET = 'crl_approval_12m'
CUTS = (0, 6, 12, 18, 60)   # months; the approval rate is constant inside each step
FLAGS = ('quality', 'facility', 'nonclinical', 'clinical', 'human_factors', 'new_trial', 'prior_crl', 'biologic')
GATES = dict(min_forecasts=100, min_each_outcome=30, min_brier_gain=0.005, max_calibration_gap=0.10,
             max_width_80=0.30, min_category_letters=20, min_category_approvals=5)
# Asked for, but no dated history exists for past letters, so no effect can be estimated.
NOT_MEASURED = ('financial runway', 'manufacturing remediation progress', 'regulatory meeting outcomes')


# ── Model ─────────────────────────────────────────────────────────────────
def exposure(months):
    """Months spent in each step."""
    m = np.asarray(months, float)[:, None]
    lo, hi = np.array(CUTS[:-1], float), np.array(CUTS[1:], float)
    return np.clip(np.minimum(m, hi) - lo, 0, None)


def design(rows, cats):
    X = np.array([[float(r[f]) for f in FLAGS] for r in rows]).reshape(len(rows), len(FLAGS))
    return X, np.array([cats.index(r['category']) if r['category'] in cats else -1 for r in rows], int)


@np.errstate(over='ignore', invalid='ignore')
def posterior(rows, seed=1, chains=8, warm=600, keep=600, covariates=True):
    """Hamiltonian Monte Carlo, chains run side by side.

    log rate = step level + shared effects of each flag + group effect.
    level ~ N(-3.5, 1), changes between steps ~ N(0, 0.5), effects ~ N(0, tau_b),
    groups ~ N(0, tau_u), both taus half-normal(0.5). Effects are fitted in standard units."""
    cats = sorted({r['category'] for r in rows}) if covariates else []
    X, g = design(rows, cats)
    mean = X.mean(0)
    Xc, E = (X - mean) if covariates else X[:, :0], exposure([r['months'] for r in rows])
    J, P, C = E.shape[1], Xc.shape[1], len(cats)
    D = np.zeros_like(E)
    for i, r in enumerate(rows):
        if r['approved']:
            D[i, min(J - 1, int(np.searchsorted(CUTS[1:], r['months'], 'left')))] = 1
    G = np.eye(C)[g] if C else np.zeros((len(rows), 0))
    dim = J + P + C + (2 if covariates else 0)
    L = np.tril(np.ones((J, J)))                       # level and later changes -> each step
    scale, centre = np.r_[1., np.full(J - 1, .5)], np.r_[-3.5, np.zeros(J - 1)]

    def unpack(q):
        a = (q[:, :J] * scale + centre) @ L.T
        if not covariates:
            return a, np.zeros((len(q), 0)), np.zeros((len(q), 0)), None, None
        tb, tu = np.exp(q[:, -2]), np.exp(q[:, -1])
        return a, q[:, J:J + P] * tb[:, None], q[:, J + P:J + P + C] * tu[:, None], tb, tu

    @np.errstate(over='ignore', invalid='ignore')   # a wild step is rejected below
    def logp(q):
        a, b, u, tb, tu = unpack(q)
        eta = (b @ Xc.T + u @ G.T)[:, :, None] + a[:, None, :]
        mu = E * np.exp(np.clip(eta, -30, 10))
        r = D - mu
        n = J + P + C
        lp = (D * eta).sum((1, 2)) - mu.sum((1, 2)) - .5 * (q[:, :n] ** 2).sum(1)
        grad = np.empty_like(q)
        grad[:, :J] = (r.sum(1) @ L) * scale - q[:, :J]
        if covariates:
            rr = r.sum(2)
            gb, gu = rr @ Xc, rr @ G
            grad[:, J:J + P] = gb * tb[:, None] - q[:, J:J + P]
            grad[:, J + P:n] = gu * tu[:, None] - q[:, J + P:n]
            # half-normal(0.5) on each tau, with the log change of variable
            lp += -2 * tb ** 2 + q[:, -2] - 2 * tu ** 2 + q[:, -1]
            grad[:, -2] = (gb * b).sum(1) - 4 * tb ** 2 + 1
            grad[:, -1] = (gu * u).sum(1) - 4 * tu ** 2 + 1
        return lp, grad

    rng = np.random.default_rng(seed)
    q = rng.normal(0, .3, (chains, dim))
    if covariates:
        q[:, -2:] -= 1
    lp, gr = logp(q)
    eps, mass, H, bar, draws, past, accepted = .1, np.ones(dim), 0., 0., [], [], []
    for it in range(warm + keep):
        p = rng.normal(size=q.shape) / np.sqrt(mass)
        q1, p1, g1 = q.copy(), p + .5 * eps * gr, gr
        steps = int(rng.integers(8, 25))
        for s in range(steps):
            q1 = q1 + eps * mass * p1
            lp1, g1 = logp(q1)
            p1 = p1 + (eps if s < steps - 1 else .5 * eps) * g1
        k0, k1 = .5 * (p * p * mass).sum(1), .5 * (p1 * p1 * mass).sum(1)
        a = np.exp(np.minimum(0, np.nan_to_num(lp1 - k1 - lp + k0, nan=-np.inf)))
        ok = rng.random(chains) < a
        q, lp, gr = np.where(ok[:, None], q1, q), np.where(ok, lp1, lp), np.where(ok[:, None], g1, gr)
        if it < warm:
            H += (.85 - a.mean() - H) / (it % (warm // 2) + 11)
            log_eps = np.log(.5) - np.sqrt(it % (warm // 2) + 1) / .05 * H if it % (warm // 2) else np.log(eps)
            eps = float(np.exp(np.clip(log_eps, -7, .3)))
            w = (it % (warm // 2) + 1) ** -.75
            bar = w * np.log(eps) + (1 - w) * bar
            past.append(q)
            if it == warm // 2 - 1:                     # learn the scale of each parameter once
                mass = np.clip(np.concatenate(past[warm // 4:]).var(0), 1e-3, 10)
                H = bar = 0.
            if it == warm - 1:
                eps = float(np.exp(bar))
        else:
            draws.append(q)
            accepted.append(a.mean())
    Q = np.array(draws)
    a, b, u, tb, tu = unpack(Q.reshape(-1, dim))
    return dict(cats=cats, mean=mean, a=a, b=b, u=u, tb=tb, tu=tu, rhat=float(max(rhat(Q[:, :, k]) for k in range(dim))), accept=float(np.mean(accepted)), covariates=covariates)


def rhat(x):
    """Split R-hat. Near 1 when the chains agree. x: draws by chains."""
    h = len(x) // 2
    y = np.concatenate([x[:h], x[h:2 * h]], 1)
    w, b = y.var(0, ddof=1).mean(), y.mean(0).var(ddof=1)
    return np.sqrt((h - 1) / h + b / w)


def predict(f, rows, horizon, waited=0., seed=3):
    """Draws of P(approval within `horizon` months from now | not approved after `waited`).
    A group never seen gets a fresh draw from the group distribution, so it is less certain."""
    X, g = design(rows, f['cats'])
    n = len(f['a'])
    eta = np.zeros((n, len(rows)))
    if f['covariates']:
        u = np.c_[f['u'], np.random.default_rng(seed).normal(size=n) * f['tu']]
        eta = f['b'] @ (X - f['mean']).T + u[:, g]
    w = exposure([waited + horizon])[0] - exposure([waited])[0]
    return 1 - np.exp(-np.exp(eta) * (np.exp(f['a']) @ w)[:, None])


# ── Test on letters the model had not seen ────────────────────────────────
def as_of(rows, cut):
    """What was known on a past day: later letters are absent, later approvals still open."""
    out = []
    for r in rows:
        d = date.fromisoformat(r['letter_date'])
        seen = (cut - d).days / 30.4375
        if seen > 0:
            out.append(r if seen >= r['months'] else dict(r, months=seen, approved=False, tentative=False))
    return out


def walk(rows, through, horizon=12, first=date(2025, 1, 1), step=92):
    """Each letter is forecast from data that ended before it was sent."""
    done, cut = [], first
    last = through - timedelta(days=int(horizon * 30.4375) + 1)
    while cut <= last:
        nxt = cut + timedelta(days=step)
        test = [r for r in rows if cut <= date.fromisoformat(r['letter_date']) < nxt and date.fromisoformat(r['letter_date']) <= last]
        if test:
            train = as_of(rows, cut)
            full, base = posterior(train), posterior(train, covariates=False)
            P, B = predict(full, test, horizon), predict(base, test, horizon)
            for i, r in enumerate(test):
                lo, hi = np.quantile(P[:, i], (.1, .9))
                done.append(dict(application=r['application'], company=r['company'], y=float(r['approved'] and r['months'] <= horizon), p=float(P[:, i].mean()), base=float(B[:, i].mean()), width=float(hi - lo)))
        cut = nxt
    return done


def folds(rows, through, horizon=12, k=8):
    """Same comparison with every letter old enough to judge; time order ignored."""
    old = [r for r in rows if (through - date.fromisoformat(r['letter_date'])).days / 30.4375 >= horizon]
    names, out = sorted({r['company'] for r in old}), []
    for j in range(k):
        out_names = set(names[j::k])
        test, train = [r for r in old if r['company'] in out_names], [r for r in rows if r['company'] not in out_names]
        P, B = predict(posterior(train), test, horizon), predict(posterior(train, covariates=False), test, horizon)
        out += [dict(application=r['application'], company=r['company'], y=float(r['approved'] and r['months'] <= horizon), p=float(P[:, i].mean()), base=float(B[:, i].mean()), width=float(np.diff(np.quantile(P[:, i], (.1, .9)))[0])) for i, r in enumerate(test)]
    return out


def score(done):
    if not done:
        return dict(n=0)
    gain = [brier(d['base'], d['y']) - brier(d['p'], d['y']) for d in done]
    lo, hi = block_ci(gain, groups=[d['company'] for d in done])
    return dict(n=len(done), approved=int(sum(d['y'] for d in done)), model_brier=st.fmean(brier(d['p'], d['y']) for d in done), baseline_brier=st.fmean(brier(d['base'], d['y']) for d in done),
                gain=st.fmean(gain), gain_95=[lo, hi], mean_forecast=st.fmean(d['p'] for d in done), observed=st.fmean(d['y'] for d in done), median_width_80=st.median(d['width'] for d in done))


def gates(s, complete=False, forward=False):
    """-> {gate: passed}. `complete` and `forward` need a person to record evidence."""
    n, k = s.get('n', 0), s.get('approved', 0)
    return {
        'enough past forecasts to judge': n >= GATES['min_forecasts'] and min(k, n - k) >= GATES['min_each_outcome'],
        'more accurate than the overall rate': n > 0 and s['gain'] >= GATES['min_brier_gain'] and s['gain_95'][0] > 0,
        'forecasts match what happened': n > 0 and abs(s['mean_forecast'] - s['observed']) <= GATES['max_calibration_gap'],
        'estimates narrow enough to use': n > 0 and s['median_width_80'] <= GATES['max_width_80'],
        'list of letters checked as complete': bool(complete),
        'live forecasts tested': bool(forward),
    }


def kaplan_meier(rows, at=(6, 12, 18, 24)):
    """Share approved by each time, allowing for letters still open."""
    out, s, ends = {}, 1., sorted({r['months'] for r in rows if r['approved']})
    for h in at:
        s = 1.
        for t in (t for t in ends if t <= h):
            risk = sum(r['months'] >= t for r in rows)
            s *= 1 - sum(r['approved'] and r['months'] == t for r in rows) / risk
        out[h] = round(1 - s, 4) if any(r['months'] >= h for r in rows) else None
    return out


def groups(rows, f, horizon=12):
    out = []
    for name in sorted({r['category'] for r in rows}):
        rs = [r for r in rows if r['category'] == name]
        # The group's own mix of flags, averaged.
        m = predict(f, rs, horizon).mean(1)
        n, k = len(rs), sum(r['approved'] for r in rs)
        out.append(dict(category=name, letters=n, approved=k, still_open=n - k, approved_by_12m=kaplan_meier(rs, (12,))[12], model_12m=float(m.mean()), model_80=[float(x) for x in np.quantile(m, (.1, .9))],
                        enough_letters=n >= GATES['min_category_letters'] and k >= GATES['min_category_approvals']))
    return out


def effects(f):
    """Ratio of monthly approval rates, letters with the flag against letters without."""
    return [dict(flag=k, ratio=float(np.exp(np.median(f['b'][:, i]))), low=float(np.exp(np.quantile(f['b'][:, i], .025))), high=float(np.exp(np.quantile(f['b'][:, i], .975)))) for i, k in enumerate(FLAGS)]


def report(letters, approvals, through):
    rows, skipped = crl_data.build(letters, approvals, through)
    f = posterior(rows)
    w, c = score(walk(rows, through)), score(folds(rows, through))
    resub = [(b - a).days / 30.4375 for r in letters if (x := crl_data.resubmitted(r.get('text') or '')) for b, a in [x]]
    done = sorted(r['months'] for r in rows if r['approved'])
    g = gates(w)
    return dict(model=VERSION, target_key=TARGET, data_through=through.isoformat(), status='published' if all(g.values()) else 'insufficient_data', target='approval or tentative approval of the application within 12 months of its first complete response letter since January 2024',
                letters=len(rows), approved=len(done), still_open=len(rows) - len(done), excluded=skipped, approved_by=kaplan_meier(rows), months_to_approval_when_approved=dict(median=st.median(done), low=done[0], high=done[-1]) if done else None,
                months_to_resubmission=dict(n=len(resub), median=st.median(resub) if resub else None, note='only letters that answer an earlier letter; successful resubmissions are missing, so this cannot be used in the model'),
                flags={k: sum(r[k] for r in rows) for k in FLAGS}, sampler=dict(rhat=f['rhat'], accept=f['accept']), groups=groups(rows, f), effects=effects(f),
                walk_forward=w, company_folds=c, gates=g, rules=GATES, not_measured={k: f'0 of {len(rows)} letters have a dated value' for k in NOT_MEASURED})


def forecasts(letters, approvals, through, passed, now=None):
    """Live forecasts for every open application, stored before the outcome is known."""
    now = now or datetime.now(timezone.utc)
    rows, _ = crl_data.build(letters, approvals, through)
    f, out = posterior(rows), []
    for g in groups(rows, f):
        for r in (r for r in rows if r['category'] == g['category'] and not r['approved']):
            p = predict(f, [r], 12, waited=r['months'])[:, 0]
            lo, hi = (float(x) for x in np.quantile(p, (.1, .9)))
            out.append(dict(subject=r['application'], target=TARGET, model_version=VERSION, input_cutoff=through.isoformat() + 'T00:00:00Z', issued_at=now.isoformat(), horizon_end=(now + timedelta(days=365)).isoformat(),
                            record_kind='live', probability=round(float(p.mean()), 4), inputs=dict(low_80=round(lo, 4), high_80=round(hi, 4), months_waited=round(r['months'], 2), category=r['category'], letter_date=r['letter_date'],
                                                                                                       publishable=bool(passed and g['enough_letters'] and hi - lo <= GATES['max_width_80']))))
    return out


def outcomes(open_fc, approvals, through):
    """Results of earlier live forecasts: approved in time, or the horizon has passed."""
    for f in open_fc:
        end, start = date.fromisoformat(f['horizon_end'][:10]), date.fromisoformat(f['issued_at'][:10])
        acts = [(s['submission_status_date'], s['submission_status']) for s in (approvals.get(f['subject']) or {}).get('submissions', []) if s.get('submission_type') == 'ORIG' and s.get('submission_status') in ('AP', 'TA') and s.get('submission_status_date')]
        hit = min((d for d, _ in acts if start <= date(int(d[:4]), int(d[4:6]), int(d[6:])) <= end), default=None)
        if hit or through > end:
            yield dict(subject=f['subject'], target=f['target'], horizon_end=f['horizon_end'], label='approved' if hit else 'not approved in time', value=int(bool(hit)),
                       evidence=dict(source='openfda_drugsfda', key=f'{f["subject"]}|{through}', url=f'https://api.fda.gov/drug/drugsfda.json?search=application_number:{f["subject"]}', locator='submissions, ORIG', parser_version=VERSION, payload=dict(approved_on=hit, checked_through=through.isoformat())))


# ── Data ──────────────────────────────────────────────────────────────────
def get(url):
    for wait in (0, 3, 8, 20):
        time.sleep(wait)
        try:
            return json.load(urllib.request.urlopen(url, timeout=30))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code not in (429, 500, 502, 503):
                raise
    raise SystemExit('openFDA did not answer: ' + url)


def fetch(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    letters, total = [], 1
    while len(letters) < total:
        j = get(f'https://api.fda.gov/transparency/crl.json?limit=100&skip={len(letters)}')
        total = j['meta']['results']['total']
        letters += j['results']
    keys = sorted({k for r in letters if r.get('letter_date') and crl_data.day(r['letter_date']) >= crl_data.START for k in [crl_data.number((r.get('application_number') or [''])[0])] if k})
    with ThreadPoolExecutor(4) as ex:
        got = dict(zip(keys, ex.map(lambda k: get(f'https://api.fda.gov/drug/drugsfda.json?search=application_number:{k}&limit=1'), keys)))
    through = min(v['meta']['last_updated'] for v in got.values() if v)
    (folder / 'crl_source.json').write_text(json.dumps(dict(through=through, letters=letters, approvals={k: v['results'][0] if v else None for k, v in got.items()})))
    return len(letters), len(keys), through


def main(argv=None):
    p = argparse.ArgumentParser(prog='sc.research.crl_recovery')
    p.add_argument('folder')
    p.add_argument('--fetch', action='store_true')
    p.add_argument('--store', action='store_true')
    a = p.parse_args(argv)
    if a.fetch:
        print(json.dumps(fetch(a.folder)))
        return
    j = json.loads((Path(a.folder) / 'crl_source.json').read_text())
    through = date.fromisoformat(j['through'])
    r = report(j['letters'], j['approvals'], through)
    print(json.dumps(r, indent=1))
    if a.store:
        from ..store import Store
        s, fc = Store(), forecasts(j['letters'], j['approvals'], through, all(r['gates'].values()))
        s.call('record_evaluation', r)
        done = list(outcomes(s.call('open_forecasts', TARGET), j['approvals'], through))
        for o in done:
            s.call('record_outcome', o)
        for f in fc:
            s.call('issue_forecast', f)
        print(json.dumps(dict(stored_forecasts=len(fc), outcomes=len(done), shown_to_subscribers=0)))


if __name__ == '__main__':
    main()
