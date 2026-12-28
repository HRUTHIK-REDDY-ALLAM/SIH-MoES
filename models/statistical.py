"""
Varsha: statistical half of the hybrid. Gradient-boosted trees (LightGBM) that
learn how the planetary and regional state shifts local odds away from normal.

The trees start from the climatological log-odds (init_score), so with no useful
signal the forecast is exactly climatology. Inputs, all known on the issue date:

  ENSO, IOD, MJO     Nino 3.4, RONI, DMI, RMM1/RMM2 now and a week ago
  Regional flow      low-level jet, pressure gradient, moisture from the equator to central India
  Local state        recent rain at the mandal and state-wide, current dry run, season so far
  Calendar, place    day of year, latitude, longitude, lead week

One model per event, all four weeks together. Every hindcast comes from a model
that never saw the target year.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np

from data import drivers
from data.observations import Observations, mandals
from models import events as ev
from models.climatology import Climatology

EVENTS = ("dry", "heavy", "below", "above", "onset")
GROUPS = {
    "ENSO": ["nino34", "nino34_change_8w", "roni"],
    "IOD": ["dmi"],
    "MJO": ["mjo1", "mjo2", "mjo_amp", "mjo1_7ago", "mjo2_7ago"],
    "Monsoon circulation": ["llj", "llj_trend", "p_grad", "p_grad_trend"],
    "Atmospheric moisture": [f"{b}{s}" for b in ("pw_eq", "pw_south", "pw_penin", "pw_central", "pw_bay")
                             for s in ("", "_trend")],
    "Recent local rain": ["rain7", "rain30", "dry_run", "state7", "state21", "season_ratio"],
    "Season and place": ["doy", "lat", "lon", "week"],
}
FEATURES = [f for g in GROUPS.values() for f in g]
PARAMS = dict(objective="binary", learning_rate=0.03, num_leaves=12, min_data_in_leaf=1500, lambda_l2=80.0,
              feature_fraction=0.5, bagging_fraction=0.6, bagging_freq=1, max_bin=63, verbose=-1, seed=7)
ROUNDS = 140
# One onset a year is a small sample: only very simple trees are safe there.
SIMPLE = {"onset": (dict(num_leaves=4, min_data_in_leaf=3000, lambda_l2=200.0), 120)}


def in_season(d: date) -> bool:
    """The statistical model runs from late April to October; in the dry season it has nothing to add."""
    return date(d.year, 4, 20) <= d <= date(d.year, 10, 31)


def local_state(obs: Observations, clim: Climatology, issue: date) -> dict[str, np.ndarray]:
    i = obs.index(issue)
    r = obs.rain[max(0, i - 199):i + 1]
    dry = r[::-1] < ev.RAINY
    run = np.where(dry.all(axis=0), len(r), np.argmin(dry, axis=0)).astype(np.float32)
    s = r.mean(axis=1)
    june1 = date(issue.year, 6, 1)
    n = (issue - june1).days + 1
    if 10 <= n <= 160:
        so_far = obs.rain[i - n + 1:i + 1].sum(axis=0)
        past = [obs.rain[obs.index(date(y, 6, 1)):obs.index(date(y, 6, 1)) + n].sum(axis=0) for y in range(1991, 2021)]
        ratio = so_far / np.maximum(np.mean(past, axis=0), 10)
    else:
        ratio = np.full(r.shape[1], np.nan)
    M = r.shape[1]
    return {
        "rain7": np.log1p(r[-7:].sum(axis=0)), "rain30": np.log1p(r[-30:].sum(axis=0)),
        "dry_run": np.minimum(run, 60), "state7": np.full(M, np.log1p(s[-7:].sum())),
        "state21": np.full(M, np.log1p(s[-21:].sum())), "season_ratio": np.clip(ratio, 0, 4),
    }


def feature_block(obs: Observations, clim: Climatology, issue: date, columns: np.ndarray | None = None) -> np.ndarray:
    """[week, mandal, feature] float32 for one issue date."""
    m = mandals()
    cols = np.arange(len(m)) if columns is None else columns
    d = drivers.known_at(issue)
    loc = local_state(obs, clim, issue)
    out = np.empty((ev.WEEKS, len(cols), len(FEATURES)), np.float32)
    for f, name in enumerate(FEATURES):
        if name == "week":
            out[:, :, f] = np.arange(1, ev.WEEKS + 1)[:, None]
        elif name == "doy":
            out[:, :, f] = issue.timetuple().tm_yday
        elif name in ("lat", "lon"):
            out[:, :, f] = m[name].to_numpy()[cols]
        elif name in loc:
            out[:, :, f] = loc[name][cols]
        else:
            out[:, :, f] = d[name]
    return out


def onset_waiting(obs: Observations, clim: Climatology, issue: date) -> np.ndarray | None:
    """[mandal] True where the season's first wet spell has not started by the issue date."""
    a, b = ev.onset_search(issue.year)
    if not (a - timedelta(days=28) <= issue < b):
        return None
    if issue < a:
        return np.ones(len(obs.lgd), bool)
    r = obs.rain[obs.index(a):obs.index(issue) + 1]
    return ~ev.wet_spell_starts(r, clim.threshold).any(axis=0)


def labels(obs: Observations, clim: Climatology, issue: date, run: np.ndarray, terciles: np.ndarray) -> dict | None:
    """Observed outcomes for weeks 1-4, or None while the future is not known yet."""
    i = obs.index(issue)
    if i + 7 * ev.WEEKS + 7 >= len(obs.rain):
        return None
    lo = i - 40
    e = ev.weekly_events(obs.rain[lo:i + 40], 41, run[lo:i + 40])
    out = {k: e[k] for k in ("dry", "long_dry", "heavy", "very_heavy", "total")}
    out["longest"] = ev.longest_dry_run(obs.rain, i + 1)
    out["below"] = e["total"] < terciles[:, 0]
    out["above"] = e["total"] > terciles[:, 1]
    w = onset_waiting(obs, clim, issue)
    if w is not None:
        o = ev.onset_by_week(obs.rain[i - ev.WET_DAYS + 2:i + 45], ev.WET_DAYS - 1, clim.threshold)
        # Before 15 May an early wet spell does not count as the onset.
        first = ev.onset_search(issue.year)[0]
        if issue < first:
            r = obs.rain[i + 1:i + 45].copy()
            r[:(first - issue).days - 1] = 0
            o = ev.onset_by_week(r, 0, clim.threshold)
        out["onset"] = np.where(w, o, False)
        out["onset_valid"] = np.broadcast_to(w, o.shape)
    return out


def logit(p):
    p = np.clip(p, 0.001, 0.999)
    return np.log(p / (1 - p))


def climatology_for(clim: Climatology, issue: date, exclude: int | None) -> dict[str, np.ndarray]:
    """[week, mandal] climatological chance of each event, and the weekly quantiles."""
    c = clim.for_issue(issue, exclude)
    ones = np.full_like(c["dry"], 1 / 3)
    out = {**{k: c[k] for k in ("dry", "long_dry", "heavy", "very_heavy", "quantiles", "longest")},
           "below": ones, "above": ones}
    # When a third of past weeks were totally dry, "below normal" cannot happen: use the real frequency.
    t1 = c["quantiles"][:, 3]
    out["below"] = np.where(t1 <= 0.05, 0.02, out["below"]).astype(np.float32)
    if "onset" in c:
        out["onset"] = c["onset"]
    return out


def fit(event: str, X: np.ndarray, y: np.ndarray, base_logit: np.ndarray, threads: int = 0):
    import lightgbm as lgb

    extra, rounds = SIMPLE.get(event, ({}, ROUNDS))

    data = lgb.Dataset(X, y.astype(np.float32), init_score=base_logit, feature_name=FEATURES, free_raw_data=True)
    return lgb.train({**PARAMS, **extra, "num_threads": threads}, data, num_boost_round=rounds)


def predict(booster, X: np.ndarray, base_logit: np.ndarray, threads: int = 0) -> np.ndarray:
    raw = booster.predict(X.reshape(-1, X.shape[-1]), raw_score=True, num_threads=threads)
    return (1 / (1 + np.exp(-(raw.reshape(X.shape[:-1]) + base_logit)))).astype(np.float32)


def contributions(booster, X: np.ndarray) -> dict[str, np.ndarray]:
    """Log-odds pushed up or down by each driver group (exact tree SHAP values). Groups without any value today are left out."""
    c = np.asarray(booster.predict(X.reshape(-1, X.shape[-1]), pred_contrib=True))
    out = {}
    for g, names in GROUPS.items():
        i = [FEATURES.index(f) for f in names]
        if np.isfinite(X[..., i]).any():
            out[g] = c[:, i].sum(axis=1).reshape(X.shape[:-1]).astype(np.float32)
    return out


def issue_dates(first: int, last: date) -> list[date]:
    """Mondays and Thursdays, late April to October: the same days as the ensemble archive."""
    d, out = date(first, 4, 20), []
    while d <= last:
        if in_season(d) and d.weekday() in (0, 3):
            out.append(d)
        d += timedelta(days=1)
    return out
