"""
Varsha: the blend. One calibrated probability from four opinions.

    logit p = clim + a + b1*(ml - clim) + b2*(gefs - clim) + b3*(ecmwf - clim)

with every term in log-odds. The weights start from a plain multi-model average
(PRIOR) and move away from it only as far as past seasons clearly support, using
an honest count of independent cases: neighbouring mandals and days repeat each
other, and there is just one onset a year. Separate weights per event and week,
always fitted on seasons other than the one predicted.

Weekly rain amounts are blended the same way, by averaging quantiles.
"""

from __future__ import annotations

import numpy as np

from models.climatology import QUANTILES

MEMBERS = {"gefs": 31, "ecmwf": 101}
PRIOR = {"ml": 0.5, "gefs": 0.3, "ecmwf": 0.3}
RIDGE_BIAS, RIDGE_WEIGHT = 20.0, 12.0
CASES_PER_ISSUE = 10.0              # independent cases in one state-wide weekly forecast, roughly
CASES_PER_ONSET_SEASON = 10.0       # for the onset: per season, however many forecasts were issued


def logit(p, eps: float = 0.002):
    p = np.clip(np.asarray(p, np.float64), eps, 1 - eps)
    return np.log(p / (1 - p))


def share_to_probability(share, members: int):
    """A finite ensemble never proves 0 % or 100 %."""
    return (np.asarray(share, np.float64) * members + 0.5) / (members + 1.0)


def design(clim, parts: dict[str, np.ndarray], use: tuple[str, ...]) -> tuple[np.ndarray, np.ndarray]:
    """(offset, X): the climatological log-odds, and one column per term of the blend."""
    c = logit(clim)
    cols = [np.ones_like(c)]
    for s in use:
        p = parts[s] if s == "ml" else share_to_probability(parts[s], MEMBERS[s])
        cols.append(np.clip(logit(p) - c, -4, 4))
    return c, np.stack(cols, axis=-1)


def fit(offset: np.ndarray, X: np.ndarray, y: np.ndarray, use: tuple[str, ...], cases: float) -> np.ndarray:
    """Penalised logistic regression around PRIOR (Newton steps with halving); weights are never negative."""
    n_ens = sum(s != "ml" for s in use)
    prior = np.array([0.0] + [PRIOR[s] if s == "ml" or n_ens > 1 else 0.5 for s in use])
    ridge = np.diag([RIDGE_BIAS] + [RIDGE_WEIGHT] * len(use))
    w = cases / max(len(y), 1)

    def loss(b):
        z = np.clip(offset + X @ b, -30, 30)
        return w * float(np.sum(np.logaddexp(0, z) - y * z)) + 0.5 * float((b - prior) @ ridge @ (b - prior))

    b = prior.copy()
    now = loss(b)
    for _ in range(40):
        p = 1 / (1 + np.exp(-np.clip(offset + X @ b, -30, 30)))
        grad = w * X.T @ (p - y) + ridge @ (b - prior)
        step = np.linalg.solve(w * (X * (p * (1 - p))[:, None]).T @ X + ridge, grad)
        size = 1.0
        while size > 1e-4 and (new := loss(b - size * step)) > now:
            size /= 2
        if size <= 1e-4 or now - new < 1e-9 * max(abs(now), 1):
            break
        b, now = b - size * step, new
    for k in range(1, len(b)):                                   # a source may be ignored, never used upside down
        if b[k] < 0:
            keep = [i for i in range(len(b)) if i != k]
            sub = fit(offset, X[:, keep], y, tuple(s for i, s in enumerate(use) if i + 1 != k), cases)
            return np.insert(sub, k, 0.0)
    return b


def apply(b: np.ndarray, offset: np.ndarray, X: np.ndarray) -> np.ndarray:
    return (1 / (1 + np.exp(-np.clip(offset + X @ b, -30, 30)))).astype(np.float32)


# --- Weekly rain amounts ----------------------------------------------------------

def pinball(q: np.ndarray, y: np.ndarray, levels: np.ndarray = QUANTILES) -> float:
    """Mean quantile loss; q [level, ...], y [...]."""
    lv = levels.reshape(-1, *([1] * y.ndim))
    d = y[None] - q
    return float(np.mean(np.maximum(lv * d, (lv - 1) * d)))


def fit_quantile_weights(clim: np.ndarray, parts: dict[str, np.ndarray], y: np.ndarray, use: tuple[str, ...],
                         levels: np.ndarray = QUANTILES) -> dict:
    """Weights on a 0.1 grid (ensembles + climatology = 1) with the lowest quantile loss."""
    grid = np.round(np.arange(0, 1.01, 0.1), 1)
    best, best_loss = dict.fromkeys(use, 0.0), pinball(clim, y, levels)
    combos = [(a,) for a in grid] if len(use) == 1 else [(a, b) for a in grid for b in grid if a + b <= 1.001]
    for c in combos:
        q = clim * (1 - sum(c))
        for s, a in zip(use, c):
            q = q + a * parts[s]
        loss = pinball(q, y, levels)
        if loss < best_loss - 1e-6:
            best, best_loss = dict(zip(use, (float(v) for v in c))), loss
    return best


def apply_quantile_weights(clim: np.ndarray, parts: dict[str, np.ndarray], weights: dict) -> np.ndarray:
    q = clim * (1 - sum(weights.values()))
    for s, a in weights.items():
        if a:
            q = q + a * parts[s]
    return np.maximum.accumulate(q, axis=0).astype(np.float32)
