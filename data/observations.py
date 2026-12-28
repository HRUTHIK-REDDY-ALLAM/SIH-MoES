"""
Varsha: observed daily rainfall for every mandal, 1991 to now.

Two real sources, never mixed silently (each value carries a source flag):

  GAUGE  Telangana's own gauge/AWS network, by mandal (2004 on, see telangana_odp)
  IMD    IMD 0.25 degree gauge-based grid at the mandal centre, adjusted to the
         mandal's gauge climate. Used before 2004, outside June-September in
         2004-2017, for the last few weeks, and where a gauge was not working.

The adjustment is local intensity scaling (Schmidli et al. 2006): a grid average
drizzles too often and rains too gently, so for each mandal and season we match
the share of rainy days and the mean rain on a rainy day over the overlap years.

`build_history()` makes data/processed/rain_daily.npz (committed).
`update_recent()` extends it to the newest day IMD has published (never committed).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

from data.paths import PROCESSED_DIR, REFERENCE_DIR, ROOT

log = logging.getLogger("varsha.obs")

FIRST_DAY = date(1991, 1, 1)
GAUGE, IMD = 1, 2
SOURCE_NAMES = {GAUGE: "Telangana mandal gauges", IMD: "IMD 0.25 degree grid, adjusted to the mandal gauge"}
WET = 2.5                      # IMD rainy day, mm
HISTORY_FILE = PROCESSED_DIR / "rain_daily.npz"
ADJUST_FILE = PROCESSED_DIR / "imd_adjustment.npz"
TEMPERATURE_FILE = PROCESSED_DIR / "temperature_normals.npz"


def runtime_dir() -> Path:
    p = Path(os.environ.get("VARSHA_RUNTIME_DIR") or ROOT / "data" / "runtime")
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class Observations:
    dates: np.ndarray           # datetime64[D], continuous
    lgd: np.ndarray             # block codes, column order
    rain: np.ndarray            # [day, block] mm
    source: np.ndarray          # [day, block] GAUGE or IMD

    @property
    def last_day(self) -> date:
        return self.dates[-1].astype(object)

    def index(self, d: date) -> int:
        return int((np.datetime64(d, "D") - self.dates[0]).astype(int))

    def until(self, d: date) -> Observations:
        """Only what was known on day d."""
        n = self.index(d) + 1
        return self if n >= len(self.dates) else Observations(self.dates[:n], self.lgd, self.rain[:n], self.source[:n])

    def column(self, lgd: int) -> int:
        return int(np.flatnonzero(self.lgd == lgd)[0])


@lru_cache(maxsize=1)
def mandals() -> pd.DataFrame:
    return pd.read_csv(REFERENCE_DIR / "mandals.csv", encoding="utf-8", keep_default_na=False)


# --- IMD grid at the mandal centre --------------------------------------------

@lru_cache(maxsize=1)
def _grid_weights() -> tuple[np.ndarray, np.ndarray]:
    """Four surrounding grid cells and bilinear weights for each mandal."""
    from data.fetchers import imd

    m = mandals()
    fy = (m.lat.to_numpy() - imd.GRID_LAT[0]) / 0.25
    fx = (m.lon.to_numpy() - imd.GRID_LON[0]) / 0.25
    y0 = np.clip(fy.astype(int), 0, len(imd.GRID_LAT) - 2)
    x0 = np.clip(fx.astype(int), 0, len(imd.GRID_LON) - 2)
    wy, wx = np.clip(fy - y0, 0, 1), np.clip(fx - x0, 0, 1)
    n = len(imd.GRID_LON)
    cells = np.stack([y0 * n + x0, y0 * n + x0 + 1, (y0 + 1) * n + x0, (y0 + 1) * n + x0 + 1])
    w = np.stack([(1 - wy) * (1 - wx), (1 - wy) * wx, wy * (1 - wx), wy * wx])
    return cells, w


def grid_to_mandals(grid: np.ndarray) -> np.ndarray:
    """[..., lat, lon] -> [..., mandal], ignoring cells outside India."""
    cells, w = _grid_weights()
    v = grid.reshape(*grid.shape[:-2], -1)[..., cells]
    ok = np.isfinite(v)
    weight = (w * ok).sum(axis=-2)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where(ok, v, 0.0) * w
        return np.where(weight > 0.05, out.sum(axis=-2) / weight, np.nan).astype(np.float32)


# --- Adjustment of the grid to the gauge climate ------------------------------

def _season(dates: np.ndarray) -> np.ndarray:
    """0 = June-September, 1 = the rest of the year."""
    month = dates.astype("datetime64[M]").astype(int) % 12 + 1
    return np.where((month >= 6) & (month <= 9), 0, 1)


def fit_adjustment(grid: np.ndarray, gauge: np.ndarray, dates: np.ndarray) -> dict:
    """Wet-day threshold on the grid and intensity ratio, [season, mandal]."""
    n = grid.shape[1]
    thr, ratio = np.full((2, n), WET, np.float32), np.ones((2, n), np.float32)
    season = _season(dates)
    for s in (0, 1):
        g, o = grid[season == s], gauge[season == s]
        both = np.isfinite(g) & np.isfinite(o)
        pooled_wet_share = float((o[both] >= WET).mean())
        for j in range(n):
            ok = both[:, j]
            if ok.sum() < 400:
                continue
            x, y = g[ok, j], o[ok, j]
            share = (y >= WET).mean()
            share = np.clip(share, 0.5 * pooled_wet_share, 2.0 * pooled_wet_share)
            t = max(float(np.quantile(x, 1 - share)), 0.1)
            xw, yw = x[x >= t], y[y >= WET]
            thr[s, j] = t
            ratio[s, j] = np.clip((yw.mean() - WET) / max(xw.mean() - t, 0.5), 0.4, 2.5)
    return {"threshold": thr, "ratio": ratio}


def apply_adjustment(grid: np.ndarray, dates: np.ndarray, adj: dict) -> np.ndarray:
    s = _season(dates)
    t, r = adj["threshold"][s], adj["ratio"][s]
    dry = grid * (WET - 0.1) / t                                       # keeps drizzle below a rainy day
    return np.where(grid >= t, WET + (grid - t) * r, np.minimum(dry, WET - 0.1)).astype(np.float32)


# --- History ------------------------------------------------------------------

def gauge_matrix(dates: np.ndarray, first_year: int = 2004, refresh_latest: bool = False) -> np.ndarray:
    from data.fetchers import telangana_odp

    d = telangana_odp.daily(first_year, refresh_latest)
    cw = pd.read_csv(REFERENCE_DIR / "gauge_crosswalk.csv", encoding="utf-8").dropna(subset=["lgd"])
    d = d.merge(cw, left_on=["district", "mandal"], right_on=["source_district", "source_mandal"])
    r = d.groupby(["date", "lgd"]).rain.mean().unstack("lgd")
    return r.reindex(index=pd.DatetimeIndex(dates), columns=mandals().lgd).to_numpy(np.float32)


def drop_dead_gauges(gauge: np.ndarray, grid: np.ndarray, dates: np.ndarray) -> tuple[np.ndarray, int]:
    """
    A stuck gauge reports zeros while it rains all around it. Months where a gauge
    has under 10 % of the grid's rain (grid at least 80 mm) are treated as missing.
    """
    g = gauge.copy()
    month = dates.astype("datetime64[M]").astype(int)
    dropped = 0
    for mth in np.unique(month):
        r = month == mth
        go, gr = np.nansum(gauge[r], axis=0), np.nansum(grid[r], axis=0)
        bad = (gr >= 80) & (go < 0.10 * gr) & np.isfinite(gauge[r]).any(axis=0)
        if bad.any():
            g[np.ix_(r, bad)] = np.nan
            dropped += int(bad.sum())
    return g, dropped


def build_history(last: date | None = None) -> dict:
    from data.fetchers import imd

    last = last or date.today() - timedelta(days=1)
    dates = np.arange(np.datetime64(FIRST_DAY, "D"), np.datetime64(last, "D") + np.timedelta64(1, "D"))
    n = len(mandals())
    grid = np.full((len(dates), n), np.nan, np.float32)
    years = dates.astype("datetime64[Y]").astype(int) + 1970
    for y in range(FIRST_DAY.year, last.year):
        grid[years == y] = grid_to_mandals(imd.yearly(y))
    for d, g in imd.realtime_range(date(last.year, 1, 1), last).items():
        grid[int((np.datetime64(d, "D") - dates[0]).astype(int))] = grid_to_mandals(g)

    gauge = gauge_matrix(dates)
    gauge, dead = drop_dead_gauges(gauge, grid, dates)
    adj = fit_adjustment(grid, gauge, dates)
    filled = apply_adjustment(grid, dates, adj)
    use_gauge = np.isfinite(gauge)
    rain = np.where(use_gauge, gauge, filled)
    gaps = int(np.isnan(rain).sum())
    if gaps:                                                           # never invent a value
        raise RuntimeError(f"{gaps} mandal-days have neither a gauge nor a grid value")
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(HISTORY_FILE, first=str(dates[0]), lgd=mandals().lgd.to_numpy(np.int32),
                        rain=np.rint(rain * 10).astype(np.uint16),
                        source=np.where(use_gauge, GAUGE, IMD).astype(np.uint8))
    np.savez_compressed(ADJUST_FILE, **adj)
    return {"days": len(dates), "gauge_share": round(float(use_gauge.mean()), 3), "dead_gauge_months": dead}


def build_temperature_normals() -> None:
    """Mean daily Tmin and Tmax by month for each mandal, from the 2018+ weather stations."""
    from data.fetchers import telangana_odp

    d = telangana_odp.daily(2018)
    cw = pd.read_csv(REFERENCE_DIR / "gauge_crosswalk.csv", encoding="utf-8").dropna(subset=["lgd"])
    d = d.merge(cw, left_on=["district", "mandal"], right_on=["source_district", "source_mandal"])
    out = {}
    for v in ("tmin", "tmax"):
        t = d.groupby([d.date.dt.month, "lgd"])[v].median().unstack("lgd").reindex(columns=mandals().lgd)
        state = t.median(axis=1)
        t = t.where((t.sub(state, axis=0)).abs() < 6)                  # a mandal 6 C off the state median is a bad sensor
        out[v] = t.T.fillna(state).T.to_numpy(np.float32)
    np.savez_compressed(TEMPERATURE_FILE, lgd=mandals().lgd.to_numpy(np.int32), **out)


# --- Loading and daily update -------------------------------------------------

def _read(fn: Path) -> Observations:
    with np.load(fn) as z:
        raw = z["rain"]
        rain = np.where(raw == 65535, np.nan, raw / 10.0).astype(np.float32)
        dates = np.datetime64(str(z["first"]), "D") + np.arange(len(rain))
        return Observations(dates, z["lgd"], rain, z["source"])


def load(include_recent: bool = True) -> Observations:
    base = _read(HISTORY_FILE)
    recent = runtime_dir() / "rain_recent.npz"
    if include_recent and recent.exists():
        r = _read(recent)
        k = base.index(r.dates[0].astype(object))
        if len(r.dates) + k >= len(base.dates) and 0 < k <= len(base.dates):
            return Observations(np.concatenate([base.dates[:k], r.dates]), base.lgd,
                                np.concatenate([base.rain[:k], r.rain]), np.concatenate([base.source[:k], r.source]))
    return base


def update_recent(today: date | None = None, lookback_days: int = 75) -> dict:
    """
    Refresh the last weeks: newest state gauge file, then IMD's same-day grid.
    Only downloads what is needed, so it also runs on a small server.
    """
    from data.fetchers import imd

    last = today or date.today()                                       # IMD usually posts the day's grid by evening
    start = last - timedelta(days=lookback_days)
    base = _read(HISTORY_FILE)
    start = min(start, base.last_day + timedelta(days=1))
    dates = np.arange(np.datetime64(start, "D"), np.datetime64(last, "D") + np.timedelta64(1, "D"))
    grid = np.full((len(dates), len(base.lgd)), np.nan, np.float32)
    for d, g in imd.realtime_range(start, last).items():
        grid[int((np.datetime64(d, "D") - dates[0]).astype(int))] = grid_to_mandals(g)
    with np.load(ADJUST_FILE) as z:
        filled = apply_adjustment(grid, dates, {k: z[k] for k in z.files})
    note = None
    try:
        gauge = gauge_matrix(dates, first_year=start.year, refresh_latest=True)
        gauge, _ = drop_dead_gauges(gauge, grid, dates)
    except Exception as e:  # noqa: BLE001  the portal being down must not stop the forecast
        note = f"Telangana portal unavailable: {e!r}"[:200]
        log.warning(note)
        gauge = np.full_like(filled, np.nan)
    use = np.isfinite(gauge)
    rain = np.where(use, gauge, filled)
    source = np.where(use, GAUGE, IMD).astype(np.uint8)
    # Keep what the committed history already knows where nothing newer arrived.
    k = base.index(start)
    keep = min(len(base.dates) - k, len(dates))
    if keep > 0:
        old_r, old_s = base.rain[k:k + keep], base.source[k:k + keep]
        better = np.isnan(rain[:keep]) | ((old_s == GAUGE) & (source[:keep] == IMD))
        rain[:keep] = np.where(better, old_r, rain[:keep])
        source[:keep] = np.where(better, old_s, source[:keep])
    have = np.isfinite(rain).any(axis=1)
    if not have.any():
        raise RuntimeError("no recent observation could be downloaded")
    end = int(np.flatnonzero(have)[-1]) + 1
    rain, source, dates = rain[:end], source[:end], dates[:end]
    missing_days = int((~have[:end]).sum())
    np.savez_compressed(runtime_dir() / "rain_recent.npz", first=str(dates[0]), lgd=base.lgd,
                        rain=np.rint(np.nan_to_num(rain, nan=6553.5) * 10).astype(np.uint16), source=source)
    return {"from": str(dates[0]), "to": str(dates[-1]), "missing_days": missing_days, "note": note,
            "gauge_share": round(float((source == GAUGE).mean()), 2)}


if __name__ == "__main__":
    print(build_history())
    build_temperature_normals()
