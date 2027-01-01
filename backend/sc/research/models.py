"""Simple benchmarks first, then the experimental models they are compared with.
Each model is fit(train) -> predict, or a filter that predicts before it updates."""
import math
import random
import statistics as st

import numpy as np


# ── Benchmarks ────────────────────────────────────────────────────────────
def zero(train):
    return lambda x: 0.0


def trailing_variance(xs, n=20):
    return [None if i < n else st.fmean(y * y for y in xs[i - n:i]) for i in range(len(xs))]


def ewma_variance(xs, lam=0.94, warm=20):
    out, v = [], None
    for i, x in enumerate(xs):
        out.append(v if i >= warm else None)
        v = x * x if v is None else lam * v + (1 - lam) * x * x
    return out


# ── Regime: two-state zero-mean Gaussian HMM (same algorithm as the kit's lab.py) ──
def _step(x, q, v, a):
    e = [-.5 * (math.log(w) + x * x / w) for w in v]
    u = [math.exp(max(-700, z - max(e))) for z in e]
    p = q * u[0] / (q * u[0] + (1 - q) * u[1])
    return p, p * a[0] + (1 - p) * a[1]


def hmm_fit(xs, iters=30):
    if len(xs) < 120 or st.pvariance(xs) < 1e-14:
        raise ValueError('insufficient variation')
    s = st.pvariance(xs)
    v, a = [s / 2, 2 * s], [.96, .08]
    for _ in range(iters):
        q, fwd = .5, []
        for x in xs:
            p, q = _step(x, q, v, a)
            fwd.append((p, q))
        g, counts = [fwd[-1][0]], [0., 0.]
        for p, q in reversed(fwd[:-1]):
            left, right = p * a[0] * g[-1] / q, p * (1 - a[0]) * (1 - g[-1]) / (1 - q)
            counts[0] += left
            counts[1] += g[-1] - left
            g.append(min(1., max(0., left + right)))
        g.reverse()
        for i, w in enumerate((g, [1 - z for z in g])):
            a[i] = min(.999, max(.001, counts[i] / max(sum(w[:-1]), 1e-12)))
            v[i] = max(s * .0001, sum(c * x * x for c, x in zip(w, xs)) / max(sum(w), 1e-12))
    return v, a


def hmm_variance(xs, n):
    """Parameters from xs[:n] only. Each variance is predicted, then the state is updated.
    States are filtered, never smoothed: smoothing would use later data."""
    v, a = hmm_fit(xs[:n])
    q, out = .5, []
    for i, x in enumerate(xs):
        out.append(q * v[0] + (1 - q) * v[1] if i >= n else None)
        _, q = _step(x, q, v, a)
    return out


def garch_variance(xs, n):
    """GARCH(1,1) with the long-run variance fixed to the training variance, and a
    grid search for the rest. Coarse on purpose: two parameters, no optimizer."""
    s = st.fmean(x * x for x in xs[:n])

    def path(al, be, upto):
        v, out = s, []
        for x in xs[:upto]:
            out.append(v)
            v = s * (1 - al - be) + al * x * x + be * v
        return out
    grid = [(al, be) for al in (.02, .05, .08, .12, .18) for be in (.75, .8, .85, .9, .94, .97) if al + be < .995]
    best = min(grid, key=lambda g: sum(math.log(v) + x * x / v for v, x in zip(path(*g, n), xs)))
    return [None] * n + path(*best, len(xs))[n:]


# ── Seasonal stocks ───────────────────────────────────────────────────────
def seasonal_percentile(weeks, i, years=5, span=2):
    """Share of earlier same-season weeks below week i. weeks: [(date, value)].
    Uses the five years before, within two calendar weeks. None unless all five are there."""
    day, value = weeks[i]
    past, seen = [], set()
    for d, v in weeks[:i]:
        for k in range(1, years + 1):
            try:
                mid = day.replace(year=day.year - k)
            except ValueError:
                mid = day.replace(year=day.year - k, day=28)
            if abs((d - mid).days) <= 7 * span + 3:
                past.append(v)
                seen.add(k)
    if len(seen) < years or value is None or None in past:
        return None
    return sum(v < value for v in past) / len(past)


# ── Surprises ─────────────────────────────────────────────────────────────
def surprise(actual, expected, prior_errors):
    """First release minus frozen consensus, in past-error units. No consensus or
    fewer than 20 past errors gives None, never zero."""
    if actual is None or expected is None or len(prior_errors) < 20:
        return None
    sd = st.stdev(prior_errors)
    return (actual - expected) / sd if sd else None


# ── Positioning and curve ─────────────────────────────────────────────────
def net_share(long, short, oi):
    return None if None in (long, short, oi) or oi <= 0 else (long - short) / oi


def rolling_percentile(xs, i, window=156):
    past = [x for x in xs[max(0, i - window):i] if x is not None]
    return None if len(past) < window or xs[i] is None else sum(p < xs[i] for p in past) / len(past)


def front_next(chain, day, roll_days=5):
    """Front-minus-next spread. The roll rule is fixed: leave a contract `roll_days`
    before expiry. chain: [(contract, expiry, settle)] for one day."""
    live = sorted((e, c, p) for c, e, p in chain if (e - day).days > roll_days and p is not None)
    return None if len(live) < 2 else dict(front=live[0][1], next=live[1][1], spread=live[0][2] - live[1][2], days=(live[0][0] - day).days)


# ── Relationships ─────────────────────────────────────────────────────────
def ridge(lam=1.0):
    """Ridge on changes. Scaling is learned from the training rows only."""
    def fit(train):
        if len(train) < 30:
            return lambda x: None
        X, y = np.array([r.x for r in train], float), np.array([r.y for r in train], float)
        mu, sd = X.mean(0), X.std(0)
        sd[sd == 0] = 1
        Z = (X - mu) / sd
        b = np.linalg.solve(Z.T @ Z + lam * np.eye(Z.shape[1]), Z.T @ (y - y.mean()))
        return lambda x: float(y.mean() + ((np.array(x, float) - mu) / sd) @ b)
    return fit


def kalman_path(rows, start, drift=1e-4):
    """Time-varying coefficients. Each prediction uses only outcomes known by its
    cutoff; the state is updated afterwards. Scales come from rows before start."""
    rows = sorted(rows, key=lambda r: r.cutoff)
    base = [r for r in rows if r.known_at <= start]
    if len(base) < 30:
        return {}
    sx = np.array([r.x for r in base], float).std(0)
    sx[sx == 0] = 1
    noise = float(np.var([r.y for r in base])) or 1.0
    k = len(sx)
    b, P, Q = np.zeros(k), np.eye(k) * noise, np.eye(k) * noise * drift
    queue, out, j = sorted(rows, key=lambda r: r.known_at), {}, 0
    for r in rows:
        while j < len(queue) and queue[j].known_at <= r.cutoff:
            u = queue[j]
            h = np.array(u.x, float) / sx
            P = P + Q
            g = P @ h / (h @ P @ h + noise)
            b, P = b + g * (u.y - h @ b), P - np.outer(g, h @ P)
            j += 1
        if r.cutoff >= start:
            out[r.key] = float((np.array(r.x, float) / sx) @ b)
    return out


def residual_z(residuals, window=104):
    """How far the latest residual sits from its own past. Describes a model
    residual; it does not say that a price must return."""
    past = residuals[-window - 1:-1]
    if len(past) < window:
        return None
    sd = st.stdev(past)
    return (residuals[-1] - st.fmean(past)) / sd if sd else None


def dickey_fuller(xs):
    """t statistic of the lagged level. About -2.86 or less rejects a unit root at 5%."""
    x, d = np.array(xs[:-1], float), np.diff(np.array(xs, float))
    A = np.column_stack([np.ones_like(x), x])
    b, *_ = np.linalg.lstsq(A, d, rcond=None)
    e = d - A @ b
    cov = e @ e / (len(d) - 2) * np.linalg.inv(A.T @ A)
    return float(b[1] / math.sqrt(cov[1, 1]))


# ── Biotech events ────────────────────────────────────────────────────────
def shrunk_rate(train_cases, cls, strength=20):
    """Approval rate for a class, pulled toward the overall rate. cases: [(class, 0|1)].
    Original applications with a documented action only; pending ones stay out."""
    if len(train_cases) < 30:
        return None
    overall = sum(y for _, y in train_cases) / len(train_cases)
    mine = [y for c, y in train_cases if c == cls]
    return (sum(mine) + strength * overall) / (len(mine) + strength)


def abnormal_return(own, sector):
    """First tradable session through day k, minus the sector over the same sessions.
    None when halted or missing: a halt is not a zero return."""
    if not own or not sector or len(own) != len(sector) or None in own or None in sector or own[0] <= 0 or sector[0] <= 0:
        return None
    return own[-1] / own[0] - sector[-1] / sector[0]


def reliability(pairs, edges=(0, .5, .7, .8, .9, 1.0001)):
    out = []
    for a, b in zip(edges, edges[1:]):
        xs = [(p, y) for p, y in pairs if a <= p < b]
        out.append(dict(low=a, high=min(b, 1), n=len(xs), mean_forecast=st.fmean(p for p, _ in xs) if xs else None, observed=st.fmean(y for _, y in xs) if xs else None))
    return out


# ── Scenarios ─────────────────────────────────────────────────────────────
def scenarios(changes, horizon, draws=2000, block=5, seed=11, labels=None, state=None):
    """Resampled blocks of past joint changes. changes: list of tuples, one per day, so
    assets keep their same-day relationship. With labels and state, blocks start only
    on days with that volatility state."""
    rnd = random.Random(seed)
    starts = [i for i in range(len(changes) - block + 1) if labels is None or labels[i] == state]
    if len(starts) < 30:
        return None
    k, totals = len(changes[0]), []
    for _ in range(draws):
        path = []
        while len(path) < horizon:
            i = rnd.choice(starts)
            path += changes[i:i + block]
        totals.append(tuple(sum(p[j] for p in path[:horizon]) for j in range(k)))
    out = []
    for j in range(k):
        xs = sorted(t[j] for t in totals)
        q = lambda p: xs[min(draws - 1, int(p * draws))]
        out.append({50: (q(.25), q(.75)), 80: (q(.1), q(.9)), 95: (q(.025), q(.975))})
    return out


# ── Ensemble ──────────────────────────────────────────────────────────────
def simplex_weights(preds, ys, steps=400):
    """Nonnegative weights that sum to one, by exponentiated gradient on earlier
    out-of-fold squared error. preds: one list per model."""
    P, y = np.array(preds, float), np.array(ys, float)
    w = np.full(len(P), 1 / len(P))
    scale = float(np.mean(y ** 2)) or 1.0
    for _ in range(steps):
        g = 2 * P @ (w @ P - y) / len(y) / scale
        w = w * np.exp(-.5 * (g - g.min()))
        w /= w.sum()
    return [float(x) for x in w]
