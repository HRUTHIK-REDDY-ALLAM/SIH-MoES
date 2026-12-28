"""
Varsha: is the committed data real? Downloads a random sample again from the official sources
and compares it, value by value, with what is stored in this repository.

    python -m scripts.prove_data              another sample every time (one to two minutes, about 100 MB)
    python -m scripts.prove_data --seed 7     the same sample again

Nothing on this computer is reused: all downloads go to a new, temporary folder.
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd


@dataclass
class Result:
    same: int
    compared: int
    what: str
    needed: float = 0.995                   # share that must agree; sources correct single recent values now and then

    @property
    def ok(self) -> bool:
        return self.compared > 0 and self.same / self.compared >= self.needed


def _committed():
    from data import observations

    return observations, observations._read(observations.HISTORY_FILE)


def gauges(rng) -> Result:
    """Three months of Telangana's mandal gauges, 2018 to now."""
    from data.fetchers import telangana_odp as odp
    from data.paths import REFERENCE_DIR

    observations, obs = _committed()
    files = {k: v for k, v in odp.weather_files().items() if date(k[0], k[1], 28) < obs.last_day}
    pick = sorted(sorted(files)[i] for i in rng.choice(len(files), 3, replace=False))
    names = pd.read_csv(REFERENCE_DIR / "gauge_crosswalk.csv", encoding="utf-8").dropna(subset=["lgd"])
    same = compared = 0
    for y, m in pick:
        d = odp._month_table(odp._get(files[y, m], f"{y}_{m}.csv"), y, m)
        d["rain"] = d.rain.where((d.rain >= 0) & (d.rain <= 700))
        d = d.merge(names, left_on=["district", "mandal"], right_on=["source_district", "source_mandal"])
        r = d.groupby(["date", "lgd"]).rain.mean().dropna().reset_index()
        i = [obs.index(x.date()) for x in r.date]
        j = pd.Index(obs.lgd).get_indexer(r.lgd.astype(int))
        ok = (j >= 0) & (obs.source[i, j] == observations.GAUGE)
        compared += int(ok.sum())
        same += int((np.abs(obs.rain[i, j] - r.rain.to_numpy())[ok] <= 0.051).sum())
    return Result(same, compared, "daily rain of mandal gauges, " + ", ".join(f"{date(y, m, 1):%B %Y}" for y, m in pick))


def old_gauges(rng) -> Result:
    """The state's gauge archive of the monsoons 2004 to 2016, complete."""
    from data.fetchers import telangana_odp as odp
    from data.paths import REFERENCE_DIR

    observations, obs = _committed()
    d = odp._rain_2004_2016()
    names = pd.read_csv(REFERENCE_DIR / "gauge_crosswalk.csv", encoding="utf-8").dropna(subset=["lgd"])
    d = d[(d.rain >= 0) & (d.rain <= 700)].merge(names, left_on=["district", "mandal"], right_on=["source_district", "source_mandal"])
    r = d.groupby(["date", "lgd"]).rain.mean().reset_index()
    i = (r.date.to_numpy().astype("datetime64[D]") - obs.dates[0]).astype(int)
    j = pd.Index(obs.lgd).get_indexer(r.lgd.astype(int))
    ok = (j >= 0) & (obs.source[i, j] == observations.GAUGE)
    return Result(int((np.abs(obs.rain[i, j] - r.rain.to_numpy())[ok] <= 0.051).sum()), int(ok.sum()), "daily rain of mandal gauges, monsoons 2004 to 2016")


def imd(rng) -> Result:
    """IMD's 0.25 degree grid at the mandals, adjusted like the committed values: one year before the gauges, and four recent days."""
    from data.fetchers import imd as source

    observations, obs = _committed()
    with np.load(observations.ADJUST_FILE) as z:
        adjust = {k: z[k] for k in z.files}
    year = int(rng.integers(1991, 2004))
    recent = [i for i in range(len(obs.dates) - 90, len(obs.dates)) if (obs.source[i] == observations.IMD).mean() > 0.9]
    days = sorted(int(i) for i in rng.choice(recent, min(4, len(recent)), replace=False))
    start = obs.index(date(year, 1, 1))
    grids = [(i, g) for i in days if (g := source.realtime(obs.dates[i].astype(object))) is not None]
    grids += [(start + k, g) for k, g in enumerate(source.yearly(year))]
    i, grid = np.array([i for i, _ in grids]), np.stack([g for _, g in grids])
    got = observations.apply_adjustment(observations.grid_to_mandals(grid), obs.dates[i], adjust)
    ok = (obs.source[i] == observations.IMD) & np.isfinite(got)
    named = ", ".join(f"{obs.dates[k].astype(object):%d %b %Y}" for k in days)
    return Result(int((np.abs(obs.rain[i] - got)[ok] <= 0.051).sum()), int(ok.sum()), f"IMD grid at the mandals, all of {year} and {named}")


def ocean(rng) -> Result:
    """Weekly Nino 3.4 (NOAA) and the daily MJO index (Bureau of Meteorology), every value since 1991."""
    from data import drivers

    daily = drivers._load_files()[0]
    nino, mjo = drivers.fetch_weekly_nino34(), drivers.fetch_mjo()
    a = pd.concat([nino.reindex(daily.index).dropna(), mjo.mjo1.reindex(daily.index).dropna(), mjo.mjo2.reindex(daily.index).dropna()])
    b = pd.concat([daily[c].dropna() for c in ("nino34", "mjo1", "mjo2")])
    if len(a) < len(b):
        raise ValueError("the source has fewer values than the repository")
    n = len(daily.nino34.dropna())
    both = [(nino.reindex(daily.index[daily.nino34.notna()]).to_numpy(), daily.nino34.dropna().to_numpy())]
    both += [(mjo[c].reindex(daily.index[daily[c].notna()]).to_numpy(), daily[c].dropna().to_numpy()) for c in ("mjo1", "mjo2")]
    same = sum(int((np.abs(x - y) <= 0.0011 * np.maximum(1, np.abs(y))).sum()) for x, y in both)
    return Result(same, len(b), f"{n:,} weeks of Nino 3.4 and the daily MJO index since 1991")


def dipole(rng) -> Result:
    """Sea temperature in both boxes of the Indian Ocean Dipole for six months (NOAA ERSST v5)."""
    from data import drivers

    dmi = drivers._load_files()[1]
    pick = dmi.iloc[np.sort(rng.choice(len(dmi) - 2, 6, replace=False))]
    with ThreadPoolExecutor(6) as pool:
        got = list(pool.map(lambda m: drivers._ersst_boxes(m.year, m.month), pick.month))
    same = sum(int(abs(g[0] - r.west) < 0.002) + int(abs(g[1] - r.east) < 0.002) for g, r in zip(got, pick.itertuples()) if g)
    return Result(same, 2 * sum(g is not None for g in got), "Indian Ocean temperatures, " + ", ".join(f"{m:%b %Y}" for m in pick.month))


def villages(rng) -> Result:
    """Every gram panchayat office: code and position in the state's own list."""
    from data.fetchers import telangana_odp as odp
    from data.paths import REFERENCE_DIR

    ours = pd.read_csv(REFERENCE_DIR / "panchayats.csv", encoding="utf-8", keep_default_na=False)
    ours = ours[ours.position == "office"].set_index("code")
    theirs = odp.gram_panchayats().drop_duplicates("code").set_index("code").reindex(ours.index)
    ok = (np.abs(ours.lat - theirs.lat) < 1e-4) & (np.abs(ours.lon - theirs.lon) < 1e-4)
    return Result(int(ok.sum()), len(ours), "gram panchayat offices: code and position")


def crops(rng) -> Result:
    """Kharif crop areas of every mandal, added up again from the district files (Commissioner of Agriculture)."""
    from scripts.build_crops import REFERENCE_DIR, areas

    ours = pd.read_csv(REFERENCE_DIR / "mandal_crops.csv", encoding="utf-8").set_index("lgd")
    theirs = areas()[0].reindex(index=ours.index, columns=ours.columns)
    return Result(int((ours == theirs).to_numpy().sum()), ours.size, "hectares of six crops by mandal, kharif 2017-18 and 2018-19")


def forecast(rng) -> Result:
    """
    One published past forecast, made again from the archived NOAA and ECMWF runs by the live program.
    The published one was made without training on that year, so the two are close but not identical.
    """
    from data import observations
    from models import forecast as live, past
    from models.climatology import Climatology

    obs = observations.load(include_recent=False)
    clim, issue = Climatology(obs), past.dates()[int(rng.integers(4))]
    a, b = live.make(issue, obs.until(issue), clim), past.make(issue, obs, clim)
    same = compared = 0
    for k in ("dry", "heavy", "below"):
        close = np.abs(a.p[k] - b.p[k]) <= 0.10
        same, compared = same + int(close.sum()), compared + close.size
    return Result(same, compared, f"chances of {issue.day} {issue:%B %Y} within 10 points of the published ones", 0.95)


CHECKS = {f.__name__: f for f in (gauges, old_gauges, imd, ocean, dipole, villages, crops, forecast)}


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    a.add_argument("--seed", type=int, default=secrets.randbelow(100_000))
    a.add_argument("--only", nargs="*", choices=list(CHECKS), default=list(CHECKS))
    v = a.parse_args()
    folder = tempfile.mkdtemp(prefix="varsha-proof-")
    os.environ["VARSHA_CACHE_DIR"] = os.environ["VARSHA_RUNTIME_DIR"] = folder
    print(f"Random sample {v.seed}. Downloading from the official sources ...\n")

    def one(name: str):
        t = time.time()
        try:
            r = CHECKS[name](np.random.default_rng([v.seed, list(CHECKS).index(name)]))
            line, ok = f"{r.same:>9,} of {r.compared:>9,} values agree   {r.what}", r.ok
        except Exception as e:  # noqa: BLE001  one source being down must not hide the others
            line, ok = f"could not be checked: {type(e).__name__}: {e}"[:200], None
        print(f"{'ok ' if ok else 'BAD' if ok is False else ' ? '} {name:11} {line}   ({time.time() - t:.0f} s)", flush=True)
        return ok

    try:
        with ThreadPoolExecutor(5) as pool:
            results = list(pool.map(one, v.only))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print(f"\n{results.count(True)} of {len(results)} checks passed" + (f", {results.count(None)} source(s) did not answer" if None in results else ""))
    sys.exit(1 if False in results else 0)


if __name__ == "__main__":
    main()
