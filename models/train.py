"""
Varsha: train and verify the hybrid model on real seasons.

    python -m models.train ensembles     post-process every archived ensemble run   (~3 min)
    python -m models.train statistical   LightGBM, out-of-sample for every year     (~5 min)
    python -m models.train blend         blend, verify, write artifacts             (~2 min)
    python -m models.train all

Hindcasts for a season never use that season: not in the quantile maps, the
climatology, the trees or the blend weights.
"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta

import numpy as np

from data import observations
from data.paths import MODEL_DIR, cache_dir
from impact import sowing
from models import dynamical, events as ev, statistical as st, verify
from models.climatology import Climatology
from models.regime import SPELLS, StateNormals, ensemble_outlook

FIRST_S2S_YEAR = 2021
ECMWF_AGE = (6, 11)                    # days old on the issue date, as in live use
S2S_KEYS = ("dry", "long_dry", "heavy", "very_heavy", "below", "above", "onset")
REGIME_KEYS = {"active": 28, "breaks": 28, "spell": len(SPELLS)}
WORKERS = max(1, min(4, (os.cpu_count() or 2) // 2))
THREADS = max(1, (os.cpu_count() or 3) // 4)
TRAIN_FROM = {"heavy": 2004}           # the older grid smooths cloudbursts, so its heavy-rain labels are too few

_ctx: dict = {}


def context():
    if not _ctx:
        obs = observations.load(include_recent=False)
        _ctx["obs"], _ctx["clim"] = obs, Climatology(obs)
        _ctx["run"] = ev.dry_run_length(obs.rain)
        _ctx["normals"] = StateNormals(obs)
    return _ctx["obs"], _ctx["clim"], _ctx["run"]


def archived(model: str) -> list[date]:
    files = cache_dir("s2s", model).glob("????????.npz")
    return sorted(date(int(f.stem[:4]), int(f.stem[4:6]), int(f.stem[6:])) for f in files)


# --- 1. Ensembles --------------------------------------------------------------------

def _hist_job(args):
    model, inits = args
    out: dict[int, np.ndarray] = {}
    for d in inits:
        h = dynamical.model_histogram(model, d)
        out[d.year] = out.get(d.year, 0) + h
    return out


def _feature_job(args):
    model, year, pairs, hist = args
    obs, clim, _ = context()
    qmap = dynamical.QuantileMap(hist, dynamical.observed_histogram(obs, dynamical.ARCHIVE_FROM[model], year), clim.W)
    res = []
    for issue, init in pairs:
        paths = dynamical.member_paths(model, init, qmap)[(issue - init).days:]
        c = clim.for_issue(issue, exclude=year)
        f = dynamical.features(paths, obs, issue, clim.threshold, c["quantiles"][:, [3, 5]],
                               st.onset_waiting(obs, clim, issue))
        o = ensemble_outlook([paths], obs, _ctx["normals"], issue)
        for k, n in REGIME_KEYS.items():
            f[k] = o[k].astype(np.float32) if o else np.full(n, np.nan, np.float32)
        f["survival"] = (sowing.survival_share(paths, obs, issue) if sowing.in_season(issue)
                         else np.full((len(sowing.COMBOS), len(obs.lgd)), np.nan, np.float32))
        res.append((issue, f))
    return res


def ensembles():
    obs, clim, _ = context()
    t0 = time.time()
    gefs = [d for d in archived("gefs") if d.year >= FIRST_S2S_YEAR and d <= obs.last_day]
    ecmwf = archived("ecmwf")
    pairs = {"gefs": [(d, d) for d in gefs], "ecmwf": []}
    for d in gefs:
        ok = [i for i in ecmwf if ECMWF_AGE[0] <= (d - i).days <= ECMWF_AGE[1]]
        if ok:
            pairs["ecmwf"].append((d, ok[-1]))
    with ProcessPoolExecutor(WORKERS) as ex:
        for model, runs in (("gefs", gefs), ("ecmwf", ecmwf)):
            hist: dict[int, np.ndarray] = {}
            for part in ex.map(_hist_job, [(model, runs[i::16]) for i in range(16)]):
                for y, h in part.items():
                    hist[y] = hist.get(y, 0) + h
            total = sum(hist.values())
            np.savez_compressed(cache_dir("train") / f"hist_{model}.npz", total=total)
            jobs = []
            for y in sorted({i.year for i, _ in pairs[model]}):
                p = [x for x in pairs[model] if x[0].year == y]
                h = total - hist.get(y, 0)
                jobs += [(model, y, p[k::3], h) for k in range(3)]
            rows = sorted((r for part in ex.map(_feature_job, jobs) for r in part), key=lambda r: r[0])
            n, M = len(rows), len(obs.lgd)
            out = {k: np.full((n, ev.WEEKS, M), np.nan, np.float32) for k in S2S_KEYS}
            for k in ("quantiles", "longest", "survival", *REGIME_KEYS):
                out[k] = np.stack([f[k] for _, f in rows]).astype(np.float32)
            for i, (_, f) in enumerate(rows):
                for k in S2S_KEYS:
                    if k in f:
                        out[k][i] = f[k]
            np.savez_compressed(cache_dir("train") / f"features_{model}.npz",
                                issues=np.array([d.isoformat() for d, _ in rows]), **out)
            print(f"{model}: {n} forecasts post-processed, {time.time() - t0:.0f}s", flush=True)


# --- 2. Statistical model ---------------------------------------------------------------

def _stat_table(columns_per_issue: int = 98):
    """Features, labels and climatology for every issue date since 1992 (random mandals each time)."""
    obs, clim, run = context()
    rng = np.random.default_rng(11)
    dates = list(st.issue_dates(1992, obs.last_day - timedelta(days=36)))
    X, Y, B, years = [], {k: [] for k in st.EVENTS}, {k: [] for k in st.EVENTS}, []
    for d in dates:
        cols = np.sort(rng.choice(len(obs.lgd), columns_per_issue, replace=False))
        c = st.climatology_for(clim, d, exclude=d.year)
        lab = st.labels(obs, clim, d, run, c["quantiles"][:, [3, 5]])
        if lab is None:
            continue
        X.append(st.feature_block(obs, clim, d, cols))
        for k in st.EVENTS:
            if k in lab and k in c:
                y = lab[k][:, cols].astype(np.float32)
                if k == "onset":
                    y = np.where(lab["onset_valid"][:, cols], y, np.nan)
                Y[k].append(y)
                B[k].append(st.logit(c[k][:, cols]).astype(np.float32))
            else:
                Y[k].append(np.full((ev.WEEKS, columns_per_issue), np.nan, np.float32))
                B[k].append(np.zeros((ev.WEEKS, columns_per_issue), np.float32))
        years.append(d.year)
    return np.stack(X), {k: np.stack(v) for k, v in Y.items()}, {k: np.stack(v) for k, v in B.items()}, np.array(years)


def _folds(years: np.ndarray) -> list[tuple[int, ...]]:
    old = [tuple(range(y, min(y + 3, FIRST_S2S_YEAR))) for y in range(1992, FIRST_S2S_YEAR, 3)]
    return old + [(y,) for y in range(FIRST_S2S_YEAR, years.max() + 1)]


def _stat_job(event: str):
    f = np.load(cache_dir("train") / "stat_table.npz")
    X, y, b, years = f["X"], f[f"y_{event}"], f[f"b_{event}"], f["years"]
    obs, clim, _ = context()
    usable = years >= TRAIN_FROM.get(event, 0)
    pred = np.full(y.shape, np.nan, np.float32)
    full: dict[str, np.ndarray] = {}
    for fold in _folds(years):
        test = np.isin(years, fold)
        ok = np.isfinite(y) & (~test & usable)[:, None, None]
        m = st.fit(event, X[ok], y[ok], b[ok], threads=THREADS)
        if test.any():
            pred[test] = st.predict(m, X[test], b[test], threads=THREADS)
        if fold[0] >= FIRST_S2S_YEAR:                                   # every mandal for the replay seasons
            for d in st.issue_dates(fold[0], date(fold[0], 10, 31)):
                if d > obs.last_day:
                    continue
                c = st.climatology_for(clim, d, exclude=d.year)
                if event in c:
                    full[d.isoformat()] = st.predict(m, st.feature_block(obs, clim, d), st.logit(c[event]), threads=THREADS)
    ok = np.isfinite(y) & usable[:, None, None]
    final = st.fit(event, X[ok], y[ok], b[ok], threads=THREADS)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    final.save_model(str(MODEL_DIR / f"{event}.lgb.txt"))
    gain = dict(zip(st.FEATURES, final.feature_importance("gain").tolist()))
    np.savez_compressed(cache_dir("train") / f"ml_{event}.npz", pred=pred, issues=np.array(list(full)),
                        full=np.stack(list(full.values())) if full else np.zeros(0))
    seen = np.isfinite(pred) & np.isfinite(y)
    p, q, ref = pred[seen], y[seen], 1 / (1 + np.exp(-b[seen]))
    return event, round(verify.bss(p, q, ref), 4), gain


def statistical(only: list[str] | None = None):
    """All events, or only the named ones (reusing the table and the other results)."""
    t0 = time.time()
    summary = cache_dir("train") / "stat_summary.json"
    res = json.loads(summary.read_text()) if only and summary.exists() else {}
    if not only:
        X, Y, B, years = _stat_table()
        np.savez(cache_dir("train") / "stat_table.npz", X=X, years=years,
                 **{f"y_{k}": v for k, v in Y.items()}, **{f"b_{k}": v for k, v in B.items()})
        print(f"table {X.shape}, {time.time() - t0:.0f}s", flush=True)
    with ProcessPoolExecutor(3) as ex:
        for event, score, gain in ex.map(_stat_job, only or st.EVENTS):
            total = sum(gain.values()) or 1
            res[event] = {"bss_1992_on": score,
                          "importance": {g: round(sum(gain[f] for f in fs) / total, 3) for g, fs in st.GROUPS.items()}}
            print(event, "out-of-sample BSS since 1992:", score, f"{time.time() - t0:.0f}s", flush=True)
    summary.write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    if step in ("ensembles", "all"):
        ensembles()
    if step in ("statistical", "all"):
        statistical(sys.argv[2:])
    if step in ("blend", "all"):
        from models.finalise import finalise

        finalise()
