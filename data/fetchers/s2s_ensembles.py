"""
Varsha: sub-seasonal ensemble rainfall forecasts (real, open data).

Two operational global ensembles, read straight from dynamical.org's public
cloud archives (CC-BY-4.0). The same store holds past and current runs, so
training, season replays and the live forecast all use identical inputs.

  gefs   NOAA GEFS v12        31 members, 35 days, 0.25 deg   Oct 2020 -> today
  ecmwf  ECMWF IFS sub-seasonal  101 members, 46 days, 1.5 deg   Jun 2023 -> today

`load(model, init)` returns daily rainfall (mm) over Telangana:
    rain[member, day, lat, lon], day k = the 24 h ending at 00 UTC on init + k days
which lines up with the rainfall reported on date init + k by IMD and the
Telangana gauges (24 h ending 03 UTC), apart from a 3-hour offset.
"""

from __future__ import annotations

import argparse
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import lru_cache

import numpy as np

from data.paths import cache_dir

log = logging.getLogger("varsha.s2s")

BBOX = {"lat": (15.5, 20.25), "lon": (77.0, 81.5)}  # Telangana plus a margin

STORES = {
    "gefs": {
        "url": "https://dynamical-noaa-gefs.s3.us-west-2.amazonaws.com/noaa-gefs-forecast-35-day/v0.2.0.icechunk",
        "first": date(2020, 10, 1),
        "days": 35,
        "pad": 0.0,
        "name": "NOAA GEFS v12 (31 members, 35 days)",
    },
    "ecmwf": {
        "url": "https://dynamical-ecmwf-ifs-subs.s3.us-west-2.amazonaws.com/"
               "ecmwf-ifs-subs-forecast-46-day-daily-1-5-degree/v0.1.0.icechunk",
        "first": date(2023, 6, 28),
        "days": 46,
        "pad": 1.5,
        "name": "ECMWF IFS sub-seasonal (101 members, 46 days)",
    },
}


@dataclass
class EnsembleRain:
    model: str
    init: date
    rain: np.ndarray  # [member, day, lat, lon] mm/day
    lat: np.ndarray
    lon: np.ndarray


@lru_cache(maxsize=4)
def _dataset(model: str):
    import icechunk
    import xarray as xr

    repo = icechunk.Repository.open(icechunk.http_storage(STORES[model]["url"]))
    return xr.open_zarr(repo.readonly_session("main").store, chunks=None, consolidated=False)


def available_inits(model: str) -> list[date]:
    return [t.astype("datetime64[D]").astype(object) for t in _dataset(model).init_time.values]


def latest_init(model: str) -> date:
    return available_inits(model)[-1]


def _download(model: str, init: date) -> EnsembleRain:
    spec = STORES[model]
    ds = _dataset(model)
    pad = spec["pad"]
    lo, hi = BBOX["lat"][0] - pad, BBOX["lat"][1] + pad
    lat = ds.latitude.values
    lat_slice = slice(hi, lo) if lat[0] > lat[-1] else slice(lo, hi)
    a = (
        ds["precipitation_surface"]
        .sel(init_time=np.datetime64(init, "ns"))
        .sel(latitude=lat_slice, longitude=slice(BBOX["lon"][0] - pad, BBOX["lon"][1] + pad))
        .transpose("ensemble_member", "lead_time", "latitude", "longitude")
        .load()
    )
    hours = (a.lead_time.values / np.timedelta64(1, "h")).astype(int)
    step_h = np.diff(hours, prepend=0)
    # Rates are means since the previous step, so rate x step length = mm in the step.
    mm = np.where(np.isfinite(a.values), a.values, np.nan) * 3600.0 * step_h[None, :, None, None]
    n_days = min(spec["days"], hours.max() // 24)
    out = np.full((a.shape[0], n_days, a.shape[2], a.shape[3]), np.nan, dtype=np.float32)
    for k in range(1, n_days + 1):
        sel = (hours > 24 * (k - 1)) & (hours <= 24 * k)
        if sel.any() and step_h[sel].sum() == 24:
            out[:, k - 1] = mm[:, sel].sum(axis=1)
    if np.isnan(out).any():
        # A run that is still being written has empty trailing steps: not usable yet.
        share = float(np.isnan(out).mean())
        raise ValueError(f"{model} {init}: {share:.0%} of values are missing")
    return EnsembleRain(model, init, np.clip(out, 0, None), a.latitude.values, a.longitude.values)


def load(model: str, init: date, use_cache: bool = True) -> EnsembleRain:
    """Ensemble rainfall for one run, from the local cache when present."""
    fn = cache_dir("s2s", model) / f"{init:%Y%m%d}.npz"
    if use_cache and fn.exists():
        with np.load(fn) as z:
            return EnsembleRain(model, init, z["rain"].astype(np.float32) / 10.0, z["lat"], z["lon"])
    ens = _download(model, init)
    tenths = np.clip(np.rint(ens.rain * 10), 0, 65535).astype(np.uint16)
    tmp = fn.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, rain=tenths, lat=ens.lat, lon=ens.lon)
    tmp.replace(fn)
    return ens


def load_latest(model: str, on_or_before: date | None = None, max_age_days: int = 7) -> EnsembleRain:
    """Newest complete run on or before a date (skips runs still being written)."""
    inits = [d for d in available_inits(model) if on_or_before is None or d <= on_or_before]
    err: Exception | None = None
    for init in reversed(inits[-max_age_days:]):
        try:
            return load(model, init)
        except (ValueError, KeyError) as e:
            err = e
            log.info("skipping %s %s: %s", model, init, e)
    raise RuntimeError(f"no complete {model} run in the last {max_age_days} days") from err


def training_inits(model: str, end: date) -> list[date]:
    """Mondays and Thursdays from May to October, Thursdays in the other months."""
    first = max(STORES[model]["first"], date(2021, 1, 1))
    out, d = [], first
    while d <= end:
        if d.weekday() == 3 or (d.weekday() == 0 and 5 <= d.month <= 10):
            out.append(d)
        d += timedelta(days=1)
    return out


def prefetch(model: str, inits: list[date], workers: int = 6) -> dict:
    """Download many runs in parallel. Returns {"ok": n, "failed": [...]}."""
    ok, failed, t0 = 0, [], time.time()

    def one(d: date):
        for attempt in range(3):
            try:
                load(model, d)
                return d, None
            except (ValueError, KeyError) as e:   # missing data: retrying will not help
                return d, str(e)
            except Exception as e:  # noqa: BLE001  network trouble: retry
                err = repr(e)[:160]
                time.sleep(2 * (attempt + 1))
        return d, err

    with ThreadPoolExecutor(workers) as ex:
        futures = [ex.submit(one, d) for d in inits]
        for i, f in enumerate(as_completed(futures), 1):
            d, err = f.result()
            ok += err is None
            if err:
                failed.append((d.isoformat(), err))
            if i % 20 == 0 or i == len(inits):
                print(f"{model}: {i}/{len(inits)} runs, {len(failed)} failed, {time.time() - t0:.0f}s", flush=True)
    return {"ok": ok, "failed": failed}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Download the training archive of ensemble rainfall forecasts")
    p.add_argument("model", choices=sorted(STORES))
    p.add_argument("--end", default=None, help="last run date, YYYY-MM-DD (default: today)")
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--part", default="1/1", help="i/n: split the list so parts can run at the same time")
    a = p.parse_args()
    end = datetime.strptime(a.end, "%Y-%m-%d").date() if a.end else date.today()
    i, n = (int(x) for x in a.part.split("/"))
    todo = training_inits(a.model, min(end, latest_init(a.model)))[i - 1::n]
    print(prefetch(a.model, todo, a.workers))
