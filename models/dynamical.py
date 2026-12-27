"""
Varsha: turning global ensemble forecasts into mandal forecasts.

A 25-150 km model cell is not a mandal gauge. Three steps:
  1. interpolate each member to the mandal centre;
  2. quantile mapping: replace each rain amount by the amount with the same rank
     in the mandal's own gauge record of the same years. Separate maps for each
     model, month group and lead time, because models drift as they run;
  3. append each member to the rain already observed, then apply the same event
     definitions as for observations.

Hindcasts use maps fitted without the year being predicted.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache

import numpy as np

from data.fetchers import s2s_ensembles as s2s
from data.observations import Observations, mandals
from data.paths import MODEL_DIR
from models import events as ev
from models.climatology import QUANTILES, SPELL_LEVELS

BINS = np.concatenate([[0.0], np.geomspace(0.05, 600.0, 150)])     # mm, histogram edges
MONTH_GROUP = {1: 4, 2: 4, 3: 4, 4: 4, 5: 3, 6: 0, 7: 1, 8: 1, 9: 2, 10: 3, 11: 4, 12: 4}
N_GROUPS, N_LEADS = 5, 3                                            # leads: week 1, week 2, later
PAST_DAYS = 40
ARCHIVE_FROM = {"gefs": 2021, "ecmwf": 2023}                         # first full year of each archive used here


@lru_cache(maxsize=4)
def _weights(lat0: float, dlat: float, nlat: int, lon0: float, dlon: float, nlon: int):
    m = mandals()
    fy = np.clip((m.lat.to_numpy() - lat0) / dlat, 0, nlat - 1.001)
    fx = np.clip((m.lon.to_numpy() - lon0) / dlon, 0, nlon - 1.001)
    y, x = fy.astype(int), fx.astype(int)
    wy, wx = fy - y, fx - x
    cells = np.stack([y * nlon + x, y * nlon + x + 1, (y + 1) * nlon + x, (y + 1) * nlon + x + 1])
    return cells, np.stack([(1 - wy) * (1 - wx), (1 - wy) * wx, wy * (1 - wx), wy * wx]).astype(np.float32)


def to_mandals(ens: s2s.EnsembleRain) -> np.ndarray:
    """[day, member, mandal] by bilinear interpolation."""
    la, lo = ens.lat, ens.lon
    cells, w = _weights(float(la[0]), float(la[1] - la[0]), len(la), float(lo[0]), float(lo[1] - lo[0]), len(lo))
    flat = ens.rain.reshape(*ens.rain.shape[:2], -1)
    return np.einsum("mdck,ck->dmk", flat[..., cells], w, optimize=True).astype(np.float32)


def lead_group(day_index: int) -> int:
    return min(day_index // 7, N_LEADS - 1)


def _counts(x: np.ndarray) -> np.ndarray:
    """Histogram of [samples, mandal] into BINS -> [mandal, bin]."""
    k = np.searchsorted(BINS, x, side="right") - 1
    n = x.shape[1]
    flat = (k + np.arange(n)[None] * len(BINS)).ravel()
    return np.bincount(flat, minlength=n * len(BINS)).reshape(n, len(BINS))


def model_histogram(model: str, init: date) -> np.ndarray:
    """[month group, lead, mandal, bin] counts of raw member rain for one run."""
    r = to_mandals(s2s.load(model, init))
    out = np.zeros((N_GROUPS, N_LEADS, r.shape[2], len(BINS)), np.int32)
    for d in range(min(r.shape[0], 35)):
        g = MONTH_GROUP[(init + timedelta(days=d + 1)).month]
        out[g, lead_group(d)] += _counts(r[d]).astype(np.int32)
    return out


def observed_histogram(obs: Observations, first_year: int, exclude: int | None = None) -> np.ndarray:
    """[month group, mandal, bin] counts of observed daily rain, over the same years as the model archive."""
    d = obs.dates.astype("datetime64[M]").astype(int)
    month, year = d % 12 + 1, d // 12 + 1970
    use = (year >= first_year) & (year != (exclude if exclude is not None else -1))
    grp = np.array([MONTH_GROUP[m] for m in month])
    return np.stack([_counts(obs.rain[use & (grp == g)]) for g in range(N_GROUPS)])


def _cdf(h: np.ndarray) -> np.ndarray:
    c = np.cumsum(h, axis=-1, dtype=np.float64)
    return c / np.maximum(c[..., -1:], 1)


class QuantileMap:
    """Maps model rain to mandal gauge rain for one model."""

    def __init__(self, model_hist: np.ndarray, obs_hist: np.ndarray, smooth: np.ndarray | None = None):
        # Neighbouring mandals share information about the rare, heavy end.
        if smooth is not None:
            obs_hist = np.einsum("jk,gkb->gjb", smooth, obs_hist.astype(np.float32))
        fm, fo = _cdf(model_hist), _cdf(obs_hist)
        G, L, M, B = fm.shape
        edges = np.append(BINS[1:], 900.0)
        table = np.empty((G, L, M, B), np.float32)                   # mapped value at each upper bin edge
        for g in range(G):
            for j in range(M):
                po, keep = np.unique(fo[g, j], return_index=True)
                for w in range(L):
                    table[g, w, j] = np.interp(fm[g, w, j], po, edges[keep], left=0.0)
        dry = fo[:, None, :, 0:1]                                    # share of days with no rain at all
        table = np.where(fm <= dry, 0.0, table)
        self.table = np.concatenate([np.zeros((G, L, M, 1), np.float32), table], axis=-1).astype(np.float32)
        self.edges = np.concatenate([[0.0], edges])

    @classmethod
    def load(cls, model: str) -> QuantileMap:
        """The map fitted on all archived seasons, written by models.finalise."""
        q = cls.__new__(cls)
        with np.load(MODEL_DIR / "quantile_maps.npz") as z:
            q.table, q.edges = z[model].astype(np.float32) / 10, z["edges"]
        return q

    def apply(self, rain: np.ndarray, init: date) -> np.ndarray:
        """rain [day, member, mandal] -> gauge-scale rain."""
        out = np.empty_like(rain)
        cols = np.arange(rain.shape[2])
        for d in range(rain.shape[0]):
            t = self.table[MONTH_GROUP[(init + timedelta(days=d + 1)).month], lead_group(d)]      # [mandal, edge]
            x = rain[d]
            k = np.clip(np.searchsorted(self.edges, x, side="right") - 1, 0, len(self.edges) - 2)
            a, b = self.edges[k], self.edges[k + 1]
            f = (x - a) / (b - a)
            out[d] = t[cols, k] * (1 - f) + t[cols, k + 1] * f
        return out


def member_paths(model: str, init: date, qmap: QuantileMap) -> np.ndarray:
    return qmap.apply(to_mandals(s2s.load(model, init)), init)


def features(paths: np.ndarray, obs: Observations, issue: date, threshold: np.ndarray, terciles: np.ndarray,
             waiting: np.ndarray | None) -> dict[str, np.ndarray]:
    """
    Share of members with each event in weeks 1-4, and weekly rain quantiles.

    paths     [day, member, mandal] gauge-scale rain, day 0 = issue + 1
    terciles  [week, 2, mandal] climatological tercile limits of the weekly total
    waiting   [mandal] True where the onset has not come yet (None outside the onset season)
    """
    i = obs.index(issue)
    past = obs.rain[i - PAST_DAYS + 1:i + 1]
    past = np.broadcast_to(past[:, None], (PAST_DAYS, paths.shape[1], paths.shape[2]))
    full = np.concatenate([past, paths]).astype(np.float32)
    e = ev.weekly_events(full, PAST_DAYS)
    out = {k: e[k].mean(axis=1, dtype=np.float32) for k in ("dry", "long_dry", "heavy", "very_heavy")}
    out["longest"] = np.quantile(ev.longest_dry_run(full, PAST_DAYS), SPELL_LEVELS, axis=0).astype(np.float32)
    t = e["total"]
    out["below"] = (t < terciles[:, 0][:, None]).mean(axis=1, dtype=np.float32)
    out["above"] = (t > terciles[:, 1][:, None]).mean(axis=1, dtype=np.float32)
    out["quantiles"] = np.quantile(t, QUANTILES, axis=1).transpose(1, 0, 2).astype(np.float32)
    if waiting is not None:
        # The last four observed days may already be the start of the onset spell.
        o = ev.onset_by_week(full[PAST_DAYS - ev.WET_DAYS + 1:], ev.WET_DAYS - 1, threshold)
        out["onset"] = np.where(waiting, o.mean(axis=1, dtype=np.float32), np.nan)
    return out
