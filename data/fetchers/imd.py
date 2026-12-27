"""
Varsha: India Meteorological Department gridded rainfall (0.25 degree, gauge based).

  yearly()    quality-controlled NetCDF, 1901 to last year       (Pai et al. 2014)
  realtime()  one grid per day, published the same day           (IMD Pune, CMPG)

Rainfall on date D is the 24 h total ending 08:30 IST on D. Only the Telangana
window is kept. IMD asks users to cite: Pai D.S. et al. (2014), Mausam 65(1), 1-18.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import httpx
import numpy as np

from data.paths import cache_dir

log = logging.getLogger("varsha.imd")

YEARLY_URL = "https://www.imdpune.gov.in/cmpg/Griddata/RF25.php"
REALTIME_URL = "https://www.imdpune.gov.in/cmpg/Realtimedata/Rainfall/rain.php"
LAT = np.round(6.5 + 0.25 * np.arange(129), 2)
LON = np.round(66.5 + 0.25 * np.arange(135), 2)
IY = np.flatnonzero((LAT >= 15.5) & (LAT <= 20.25))
IX = np.flatnonzero((LON >= 77.0) & (LON <= 81.5))
GRID_LAT, GRID_LON = LAT[IY], LON[IX]


def _post(url: str, data: dict, minimum: int, timeout: float) -> bytes:
    err: Exception | None = None
    for attempt in range(4):
        try:
            r = httpx.post(url, data=data, timeout=timeout, follow_redirects=True)
            r.raise_for_status()
            if len(r.content) < minimum:
                raise ValueError(f"only {len(r.content)} bytes")
            return r.content
        except (httpx.HTTPError, ValueError) as e:
            err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"IMD did not return {data}: {err}")


def yearly(year: int) -> np.ndarray:
    """[days, lat, lon] mm over Telangana for one full year. Outside India: NaN."""
    small = cache_dir("imd") / f"tg_{year}.npy"
    if small.exists():
        return np.load(small)
    raw = cache_dir("imd") / f"RF25_ind{year}_rfp25.nc"
    if not raw.exists():
        raw.write_bytes(_post(YEARLY_URL, {"RF25": str(year)}, 20_000_000, 180))
    import xarray as xr

    with xr.open_dataset(raw) as ds:
        var = next(v for v in ds.data_vars if ds[v].ndim == 3)
        a = ds[var]
        la, lo = (next(d for d in a.dims if d.lower().startswith(p)) for p in ("lat", "lon"))
        a = a.sel({la: GRID_LAT, lo: GRID_LON}, method="nearest").values.astype(np.float32)
    a = np.where(a < 0, np.nan, a)
    days = 366 if year % 4 == 0 else 365
    if a.shape[0] != days:
        raise ValueError(f"IMD {year}: {a.shape[0]} days, expected {days}")
    np.save(small, a)
    return a


def realtime(day: date) -> np.ndarray | None:
    """[lat, lon] mm for one recent day, or None if IMD has not published it."""
    fn = cache_dir("imd", "realtime") / f"{day:%Y%m%d}.npy"
    if fn.exists():
        return np.load(fn)
    try:
        raw = _post(REALTIME_URL, {"rain": f"{day:%d%m%Y}"}, 69_660, 40)
    except RuntimeError as e:
        log.info("%s", e)
        return None
    grid = np.frombuffer(raw[:69_660], dtype="<f4").reshape(129, 135)[np.ix_(IY, IX)].astype(np.float32)
    grid = np.where(grid < 0, np.nan, grid)
    if np.isnan(grid).all():
        return None
    np.save(fn, grid)
    return grid


def realtime_range(start: date, end: date, workers: int = 4) -> dict[date, np.ndarray]:
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    with ThreadPoolExecutor(workers) as ex:
        return {d: g for d, g in zip(days, ex.map(realtime, days)) if g is not None}
