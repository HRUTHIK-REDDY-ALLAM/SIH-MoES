"""
Varsha: probabilistic verification in plain numpy.

Brier score and its skill against climatology (BSS), with a block-bootstrap
range because neighbouring days and mandals are not independent; ROC area;
reliability; quantile loss and interval coverage for rain amounts.
"""

from __future__ import annotations

import numpy as np


def bss(p, y, ref) -> float:
    b, r = float(np.mean((p - y) ** 2)), float(np.mean((ref - y) ** 2))
    return 1 - b / r if r > 1e-9 else float("nan")


def bss_range(p, y, ref, blocks, draws: int = 400, seed: int = 3) -> tuple[float, float]:
    """90 % range of the BSS when whole blocks (year-months) are resampled. Axis 0 = issue date."""
    axes = tuple(range(1, p.ndim))
    a, b = ((p - y) ** 2).sum(axis=axes), ((ref - y) ** 2).sum(axis=axes)
    ids = np.unique(blocks)
    A = np.array([a[blocks == k].sum() for k in ids])
    B = np.array([b[blocks == k].sum() for k in ids])
    pick = np.random.default_rng(seed).integers(0, len(ids), (draws, len(ids)))
    s = 1 - A[pick].sum(axis=1) / np.maximum(B[pick].sum(axis=1), 1e-9)
    return float(np.quantile(s, 0.05)), float(np.quantile(s, 0.95))


def auc(p, y, bins: int = 4000) -> float:
    """Area under the ROC curve; ties count half."""
    p, y = np.asarray(p, np.float64).ravel(), np.asarray(y, bool).ravel()
    if y.all() or not y.any():
        return float("nan")
    k = np.clip((p * bins).astype(int), 0, bins)
    pos = np.bincount(k[y], minlength=bins + 1).astype(np.float64)
    neg = np.bincount(k[~y], minlength=bins + 1).astype(np.float64)
    below = np.cumsum(neg) - neg
    return float((pos * (below + 0.5 * neg)).sum() / (pos.sum() * neg.sum()))


def reliability(p, y, bins: int = 10) -> list[dict]:
    p, y = np.asarray(p, np.float64).ravel(), np.asarray(y, np.float64).ravel()
    k = np.clip((p * bins).astype(int), 0, bins - 1)
    n = np.bincount(k, minlength=bins)
    sp, sy = np.bincount(k, p, bins), np.bincount(k, y, bins)
    return [{"forecast": round(sp[i] / n[i], 3), "observed": round(sy[i] / n[i], 3), "count": int(n[i])}
            for i in range(bins) if n[i] >= 200]


def confidence(score: float) -> str:
    """Plain-language label from the hindcast BSS of the same event and lead week."""
    if not np.isfinite(score):
        return "low"
    return "high" if score >= 0.20 else "moderate" if score >= 0.05 else "low"
