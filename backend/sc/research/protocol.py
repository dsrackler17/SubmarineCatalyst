"""Shared rules for every experiment: what is predicted, what was known, and how
a model is compared with its baseline."""
import hashlib
import json
import math
import random
import statistics as st
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Spec:
    name: str
    version: str
    target: str
    horizon: str
    units: str
    as_of: str            # what counts as known at the cutoff
    exclusions: str
    baseline: str
    loss: str
    min_gain: float       # smallest mean loss reduction worth having, set beforehand
    min_n: int
    failure: str          # what result counts as a failure


@dataclass(frozen=True)
class Row:
    """One forecast opportunity. x was known at cutoff; y became known at known_at."""
    key: str
    cutoff: str           # ISO, comparable as text
    known_at: str
    x: tuple
    y: float
    group: str = ''       # issuer or asset, for clustered resampling

    def __post_init__(self):
        if not self.known_at > self.cutoff:
            raise ValueError(self.key + ': outcome known before the forecast')


class Leak(Exception):
    pass


def usable(rows, cutoff):
    """Training rows whose outcome was already known. This purges overlapping labels."""
    return [r for r in rows if r.known_at <= cutoff]


def walk_forward(rows, fit, start, step=1):
    """fit(train) -> predict(x). Refits every `step` rows, on known outcomes only."""
    rows, out, predict = sorted(rows, key=lambda r: r.cutoff), {}, None
    test = [r for r in rows if r.cutoff >= start]
    for i, r in enumerate(test):
        if i % step == 0:
            train = usable(rows, r.cutoff)
            if any(t.known_at > r.cutoff for t in train):
                raise Leak(r.key)
            predict = fit(train)
        p = predict(r.x)
        if p is not None:
            out[r.key] = p
    return out


def assert_future_blind(rows, forecaster, cut, scramble=1e6):
    """Change every outcome not yet known at `cut`, and every later row. Forecasts
    at or before the cut must be bit-for-bit the same."""
    before = forecaster(rows)
    changed = [Row(r.key, r.cutoff, r.known_at, tuple(v * -3 + scramble for v in r.x) if r.cutoff > cut else r.x,
                   r.y * -7 + scramble if r.known_at > cut else r.y, r.group) for r in rows]
    after = forecaster(changed)
    early = [r.key for r in rows if r.cutoff <= cut and r.key in before]
    if not early:
        raise ValueError('no forecasts before the cut; the test would pass for nothing')
    for k in early:
        if before[k] != after.get(k):
            raise Leak(f'{k} changed when the future changed')
    return len(early)


def qlike(pred, y):
    return math.log(pred) + y * y / pred


def squared(pred, y):
    return (pred - y) ** 2


def brier(pred, y):
    return (pred - y) ** 2


def log_loss(pred, y):
    p = min(1 - 1e-6, max(1e-6, pred))
    return -(y * math.log(p) + (1 - y) * math.log(1 - p))


def block_ci(diffs, block=10, draws=2000, seed=7, groups=None):
    """95% interval for a mean of dependent differences."""
    rnd, n = random.Random(seed), len(diffs)
    if groups:
        by = {}
        for g, d in zip(groups, diffs):
            by.setdefault(g, []).append(d)
        blocks = list(by.values())
        means = [st.mean([d for b in rnd.choices(blocks, k=len(blocks)) for d in b]) for _ in range(draws)]
    else:
        means = []
        for _ in range(draws):
            s = []
            while len(s) < n:
                i = rnd.randrange(n)
                s += [diffs[(i + j) % n] for j in range(block)]
            means.append(st.mean(s[:n]))
    means.sort()
    return means[int(.025 * draws)], means[int(.975 * draws) - 1]


def verdict(spec, n, gain, low):
    """Passing one test never makes a model fit to publish. It earns a forward test."""
    if n < spec.min_n:
        return 'inconclusive: too few rows'
    if gain <= 0:
        return 'failed: no better than the baseline'
    if low <= 0 or gain < spec.min_gain:
        return 'inconclusive: gain too small or uncertain'
    return 'candidate for a forward test; not validated'


def compare(spec, rows, model, base, loss, block=10, trials=1):
    """Model and baseline on identical rows. trials: how many variants were tried."""
    keys = [r for r in rows if r.key in model and r.key in base]
    out = dict(spec=asdict(spec), n=len(keys), n_offered=len(rows), coverage=round(len(keys) / len(rows), 4) if rows else None, trials=trials,
               rows_sha256=hashlib.sha256('\n'.join(r.key for r in keys).encode()).hexdigest())
    if len(keys) < 2:
        return {**out, 'verdict': 'inconclusive: too few rows'}
    lm, lb = [loss(model[r.key], r.y) for r in keys], [loss(base[r.key], r.y) for r in keys]
    diffs = [b - m for m, b in zip(lm, lb)]
    groups = [r.group for r in keys] if all(r.group for r in keys) else None
    lo, hi = block_ci(diffs, block, groups=groups)
    half = len(diffs) // 2
    return {**out, 'model_loss': st.mean(lm), 'baseline_loss': st.mean(lb), 'gain': st.mean(diffs), 'gain_95': [lo, hi],
            'gain_by_half': [st.mean(diffs[:half]), st.mean(diffs[half:])], 'verdict': verdict(spec, len(keys), st.mean(diffs), lo)}


def log_trial(path, result):
    """Every run is appended, failures included."""
    with open(path, 'a') as h:
        h.write(json.dumps(result, sort_keys=True) + '\n')
