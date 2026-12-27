"""
Varsha: planetary and regional drivers of the monsoon, daily, 1991 to today.

  ENSO   weekly Nino 3.4 anomaly and the Relative Oceanic Nino Index (NOAA CPC)
  IOD    Dipole Mode Index, computed here from NOAA ERSST v5 monthly fields
  MJO    RMM1, RMM2, phase and amplitude (Bureau of Meteorology, Wheeler-Hendon)
  Region daily circulation and moisture from the NOAA GEFS analysis (2000 on):
         low-level jet over the Arabian Sea, precipitable water in five boxes from
         the equatorial Indian Ocean to central India, and the pressure gradient
         that drives the monsoon flow

Every index has a publication delay. `known_at(day)` returns only what a
forecaster could have had on that day, for hindcasts and live runs alike.
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from functools import lru_cache
from threading import Lock

import httpx
import numpy as np
import pandas as pd

from data.paths import PROCESSED_DIR, cache_dir

log = logging.getLogger("varsha.drivers")
_HDF5_LOCK = Lock()                                    # the HDF5 library is not thread-safe

CPC = "https://www.cpc.ncep.noaa.gov/data/indices"
RONI_URL = f"{CPC}/RONI.ascii.txt"
WEEKLY_SST_URL = f"{CPC}/wksst9120.for"
RMM_URL = "http://www.bom.gov.au/clim_data/IDCKGEM000/rmm.74toRealtime.txt"
CLIENT = {"User-Agent": "varsha-monsoon-outlook/1.0"}
ERSST_URL = "https://www.ncei.noaa.gov/pub/data/cmb/ersst/v5/netcdf/ersst.v5.{ym}.nc"
GEFS_ANALYSIS = "https://dynamical-noaa-gefs.s3.us-west-2.amazonaws.com/noaa-gefs-analysis/v0.1.2.icechunk"

DAILY_FILE = PROCESSED_DIR / "drivers_daily.csv"
DMI_FILE = PROCESSED_DIR / "dmi_monthly.csv"
RONI_FILE = PROCESSED_DIR / "roni_monthly.csv"

# Days between the end of the averaging period and publication.
LAG = {"nino34": 5, "roni": 6, "dmi": 5, "mjo": 3, "region": 1}

# name: (variable, north, south, west, east); each box lies inside one storage tile.
BOXES = {
    "llj": ("wind_u_100m", 16.0, 10.25, 52.0, 59.75),
    "pw_eq": ("precipitable_water_atmosphere", 2.0, -5.75, 76.0, 83.75),
    "pw_south": ("precipitable_water_atmosphere", 10.0, 2.25, 76.0, 83.75),
    "pw_penin": ("precipitable_water_atmosphere", 18.0, 10.25, 76.0, 83.75),
    "pw_central": ("precipitable_water_atmosphere", 26.0, 18.25, 76.0, 83.75),
    "pw_bay": ("precipitable_water_atmosphere", 18.0, 10.25, 84.0, 91.75),
    "p_south": ("pressure_reduced_to_mean_sea_level", 10.0, 2.25, 76.0, 83.75),
    "p_nw": ("pressure_reduced_to_mean_sea_level", 26.0, 18.25, 68.0, 75.75),
}
REGION = ["llj", "pw_eq", "pw_south", "pw_penin", "pw_central", "pw_bay", "p_grad"]


def _text(url: str) -> str:
    err: Exception | None = None
    for attempt in range(4):
        try:
            r = httpx.get(url, timeout=60, follow_redirects=True, headers=CLIENT)
            r.raise_for_status()
            return r.text
        except httpx.HTTPError as e:
            err = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"could not read {url}: {err}")


# --- ENSO ---------------------------------------------------------------------

def fetch_roni() -> pd.DataFrame:
    """Three-month running RONI, dated by the last month of each season."""
    order = ["DJF", "JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO", "SON", "OND", "NDJ"]
    rows = []
    for line in _text(RONI_URL).splitlines()[1:]:
        p = line.split()
        if len(p) >= 3 and p[0] in order:
            k = order.index(p[0]) + 2                                    # DJF ends in February
            y = int(p[1]) + (1 if k == 13 else 0)                        # NDJ ends in January
            rows.append((date(y, k - 12 if k == 13 else k, 1), float(p[-1])))
    return pd.DataFrame(rows, columns=["month", "roni"])


def fetch_weekly_nino34() -> pd.Series:
    """Weekly Nino 3.4 SST anomaly, indexed by the Wednesday the week is centred on."""
    out = {}
    for line in _text(WEEKLY_SST_URL).splitlines():
        s = line.strip()
        if len(s) > 40 and s[:2].isdigit() and s[2:5].isalpha():
            # Columns after the date: SST and anomaly pairs for Nino 1+2, 3, 3.4, 4 (sign may touch the SST)
            nums = pd.Series([s[9:]]).str.findall(r"-?\d+\.\d").iat[0]
            if len(nums) == 8:
                out[pd.to_datetime(s[:9], format="%d%b%Y")] = float(nums[5])
    return pd.Series(out, name="nino34").sort_index()


# --- IOD ----------------------------------------------------------------------

def _ersst_boxes(year: int, month: int) -> tuple[float, float] | None:
    """Mean SST in the western and south-eastern IOD boxes for one month."""
    import netCDF4

    fn = cache_dir("ersst") / f"{year}{month:02d}.nc"
    if not fn.exists():
        for attempt in range(3):
            try:
                r = httpx.get(ERSST_URL.format(ym=f"{year}{month:02d}"), timeout=60)
                if r.status_code == 404:
                    return None
                r.raise_for_status()
                fn.write_bytes(r.content)
                break
            except httpx.HTTPError:
                time.sleep(2 * (attempt + 1))
        else:
            return None
    with _HDF5_LOCK, netCDF4.Dataset(fn) as h:
        h.set_auto_mask(False)
        lat, lon = h["lat"][:], h["lon"][:]
        sst = np.squeeze(h["sst"][:]).astype(float)
    sst = np.where((sst < -2) | (sst > 40), np.nan, sst)
    w = np.cos(np.radians(lat))[:, None] * np.isfinite(sst)

    def box(s, n, west, e):
        ys, xs = (lat >= s) & (lat <= n), (lon >= west) & (lon <= e)
        a, b = sst[np.ix_(ys, xs)], w[np.ix_(ys, xs)]
        return float(np.nansum(a * b) / b.sum())

    return box(-10, 10, 50, 70), box(-10, 0, 90, 110)


def fetch_dmi(start_year: int = 1990, known: pd.DataFrame | None = None) -> pd.DataFrame:
    """
    Dipole Mode Index from ERSST v5: SST anomaly (1991-2020 base) in the western
    Indian Ocean box minus the south-eastern box. With `known` (the committed
    table) only newer months are downloaded.
    """
    today = date.today()
    have = {} if known is None else {r.month: (r.west, r.east) for r in known.itertuples()}
    months = [date(y, m, 1) for y in range(start_year, today.year + 1) for m in range(1, 13) if date(y, m, 1) < today]
    todo = [d for d in months if d not in have]
    with ThreadPoolExecutor(8) as ex:
        for d, v in zip(todo, ex.map(lambda d: _ersst_boxes(d.year, d.month), todo)):
            if v is not None:
                have[d] = v
    t = pd.DataFrame([(d, *have[d]) for d in sorted(have)], columns=["month", "west", "east"])
    mon = pd.DatetimeIndex(t.month).month
    base = pd.DatetimeIndex(t.month).year.isin(range(1991, 2021))
    for c in ("west", "east"):
        t[c + "_a"] = t[c] - t[base].groupby(mon[base])[c].mean().reindex(mon).to_numpy()
    t["dmi"] = (t.west_a - t.east_a).round(3)
    return t[["month", "west", "east", "dmi"]].round({"west": 4, "east": 4})


# --- MJO ----------------------------------------------------------------------

def mjo_phase(rmm1, rmm2):
    """Phase 1-8 in the usual RMM diagram (phase 5 starts at angle 0, counter-clockwise)."""
    angle = np.degrees(np.arctan2(rmm2, rmm1)) % 360
    return ((np.floor(angle / 45).astype(int) + 4) % 8) + 1


def fetch_mjo() -> pd.DataFrame:
    """Daily Real-time Multivariate MJO index (RMM1, RMM2)."""
    rows = [ln.split()[:5] for ln in _text(RMM_URL).splitlines()[2:]]
    x = pd.DataFrame([r for r in rows if len(r) == 5], columns=["y", "m", "d", "mjo1", "mjo2"]).astype(float)
    x = x[(x.mjo1.abs() < 20) & (x.mjo2.abs() < 20)]
    out = x[["mjo1", "mjo2"]].set_axis(pd.to_datetime({"year": x.y, "month": x.m, "day": x.d}))
    out["mjo_amp"] = np.hypot(out.mjo1, out.mjo2)
    return out[~out.index.duplicated(keep="last")].sort_index()


# --- Regional circulation -----------------------------------------------------

def fetch_region(start: date, end: date, workers: int = 4) -> pd.DataFrame:
    """Daily means of each box from the GEFS analysis (3-hourly, 2000 to now)."""
    import icechunk
    import xarray as xr

    repo = icechunk.Repository.open(icechunk.http_storage(GEFS_ANALYSIS))
    ds = xr.open_zarr(repo.readonly_session("main").store, chunks=None, consolidated=False)
    t = ds.time.values
    chunk = 1440                                                         # storage chunk in time (180 days)
    i0 = int(np.searchsorted(t, np.datetime64(max(start, date(2000, 1, 1)))))
    i1 = int(np.searchsorted(t, np.datetime64(end) + np.timedelta64(1, "D")))
    jobs = [(name, k) for k in range(i0 // chunk, (i1 - 1) // chunk + 1) for name in BOXES]

    def one(job):
        name, k = job
        var, n, s, w, e = BOXES[name]
        full = (k + 1) * chunk <= len(t)
        fn = cache_dir("gefs_analysis") / f"{name}_{k:03d}.npz"
        if full and fn.exists():
            with np.load(fn) as z:
                return name, z["t"], z["v"]
        a, b = k * chunk, min((k + 1) * chunk, len(t))
        if not full:                                                     # live update: only the days asked for
            a = max(a, i0)
        for attempt in range(4):
            try:
                v = ds[var].isel(time=slice(a, b)).sel(latitude=slice(n, s), longitude=slice(w, e)).load().values
                break
            except Exception:
                if attempt == 3:
                    raise
                time.sleep(3 * (attempt + 1))
        series = np.nanmean(v.reshape(len(v), -1), axis=1).astype(np.float32)
        if full:
            np.savez_compressed(fn, t=t[a:b], v=series)
        return name, t[a:b], series

    parts: dict[str, list[pd.Series]] = {n: [] for n in BOXES}
    with ThreadPoolExecutor(workers) as ex:
        for i, (name, tt, v) in enumerate(ex.map(one, jobs), 1):
            parts[name].append(pd.Series(v, index=pd.DatetimeIndex(tt)))
            if i % 40 == 0:
                print(f"region: {i}/{len(jobs)} chunks", flush=True)
    df = pd.DataFrame({n: pd.concat(p).sort_index() for n, p in parts.items()})
    daily = df.resample("1D").mean()
    count = df["llj"].resample("1D").count()
    daily = daily[count >= 4]                                            # drop a half-finished last day
    daily["p_grad"] = (daily.p_south - daily.p_nw) / 100.0               # hPa
    return daily.loc[pd.Timestamp(start):pd.Timestamp(end), REGION].astype(float).round(3)


# --- Assembly -----------------------------------------------------------------

def build(start: date = date(1991, 1, 1), end: date | None = None) -> pd.DataFrame:
    """Full rebuild of the committed driver tables."""
    end = end or date.today()
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    fetch_roni().to_csv(RONI_FILE, index=False)
    fetch_dmi().to_csv(DMI_FILE, index=False)
    days = pd.date_range(start, end, name="date")
    daily = pd.DataFrame(index=days)
    daily["nino34"] = fetch_weekly_nino34().reindex(days)
    daily = daily.join(fetch_mjo().round(4)).join(fetch_region(start, end))
    daily.to_csv(DAILY_FILE, float_format="%.4g")
    load.cache_clear()
    return daily


def update(today: date | None = None, lookback_days: int = 60) -> dict:
    """Refresh recent values in memory. Each source may fail on its own; the report says which."""
    today = today or date.today()
    daily, dmi, roni = (x.copy() for x in load())
    days = daily.index.union(pd.date_range(daily.index[0], today))
    daily = daily.reindex(days)
    status = {}

    def step(name, fn):
        try:
            fn()
            status[name] = "ok"
        except Exception as e:  # noqa: BLE001  report and carry on with the last known values
            log.warning("driver %s not updated: %r", name, e)
            status[name] = f"not updated: {e!r}"[:160]

    def _nino():
        s = fetch_weekly_nino34()
        s = s[s.index.isin(daily.index)]
        daily.loc[s.index, "nino34"] = s

    def _mjo():
        m = fetch_mjo()
        m = m[m.index.isin(daily.index)]
        daily.loc[m.index, m.columns] = m

    def _region():
        r = fetch_region(today - timedelta(days=lookback_days), today)
        r = r[r.index.isin(daily.index)]
        daily.loc[r.index, r.columns] = r

    def _dmi():
        nonlocal dmi
        dmi = fetch_dmi(known=dmi)

    def _roni():
        nonlocal roni
        roni = fetch_roni()

    for name, fn in (("nino34", _nino), ("mjo", _mjo), ("region", _region), ("dmi", _dmi), ("roni", _roni)):
        step(name, fn)
    _live["tables"] = (daily, dmi, roni)
    return status


_live: dict = {}


@lru_cache(maxsize=1)
def _load_files():
    daily = pd.read_csv(DAILY_FILE, parse_dates=["date"], index_col="date")
    dmi = pd.read_csv(DMI_FILE)
    roni = pd.read_csv(RONI_FILE)
    for t in (dmi, roni):
        t["month"] = pd.to_datetime(t.month).dt.date
    return daily, dmi, roni


def load():
    """(daily table, monthly DMI, monthly RONI), including any live update made in this process."""
    return _live.get("tables") or _load_files()


load.cache_clear = _load_files.cache_clear


def _month_end(d: date) -> date:
    return (date(d.year + d.month // 12, d.month % 12 + 1, 1)) - timedelta(days=1)


def known_at(day: date) -> dict:
    """The driver state a forecaster could have known on `day`, with the date each value refers to."""
    daily, dmi, roni = load()
    ts = pd.Timestamp(day)
    out: dict = {}
    n = daily.nino34.loc[:ts - pd.Timedelta(days=LAG["nino34"])].dropna()
    out["nino34"], out["nino34_date"] = float(n.iloc[-1]), n.index[-1].date()
    out["nino34_change_8w"] = float(n.iloc[-1] - n.iloc[-9]) if len(n) > 9 else np.nan
    for name, t in (("dmi", dmi), ("roni", roni)):
        ok = [m for m in t.month if _month_end(m) + timedelta(days=LAG[name]) <= day]
        r = t[t.month == ok[-1]].iloc[0]
        out[name], out[f"{name}_month"] = float(r[name]), ok[-1]
    m = daily[["mjo1", "mjo2", "mjo_amp"]].loc[:ts - pd.Timedelta(days=LAG["mjo"])].dropna()
    out["mjo1"], out["mjo2"], out["mjo_amp"] = (float(v) for v in m.iloc[-1])
    out["mjo_date"] = m.index[-1].date()
    out["mjo_phase"] = int(mjo_phase(out["mjo1"], out["mjo2"]))
    back = m.loc[:m.index[-1] - pd.Timedelta(days=7)]
    out["mjo1_7ago"], out["mjo2_7ago"] = float(back.mjo1.iloc[-1]), float(back.mjo2.iloc[-1])
    r = daily[REGION].loc[:ts - pd.Timedelta(days=LAG["region"])].dropna()
    fresh = len(r) > 25 and (ts - r.index[-1]).days <= 12
    for c in REGION:
        out[c] = float(r[c].iloc[-5:].mean()) if fresh else np.nan
        out[c + "_trend"] = float(r[c].iloc[-5:].mean() - r[c].iloc[-20:-10].mean()) if fresh else np.nan
    out["region_date"] = r.index[-1].date() if fresh else None
    return out


if __name__ == "__main__":
    d = build()
    print(d.dropna(how="all").tail(3).to_string())
    print(d.notna().sum().to_dict())
