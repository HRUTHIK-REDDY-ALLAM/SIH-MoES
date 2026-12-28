"""
Varsha: the sowing question. If a farmer sows today, will the seedlings survive?

`survival_share` answers it for every rainfed crop, both soil types and every
mandal, from the ensemble members. `survival_seen` answers it afterwards from the
rain that really fell, which is how the forecast is checked.

Layout everywhere: row = crop x soil in the order of COMBOS, column = mandal.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np

from data.observations import Observations, mandals
from impact import water_balance as wb

COMBOS = [(c, s) for c in wb.RAINFED for s in wb.SOILS]
DAYS = max(wb.crop_params()["crops"][c]["stages"]["initial"] for c in wb.RAINFED)
FIRST, LAST = (6, 1), (7, 31)                        # dates for which the question makes sense
SOWING_DAYS = wb.crop_params()["sowing_rain_days"]
SOW_AT = wb.crop_params()["sow_at_survival"]


def in_season(d: date) -> bool:
    return date(d.year, *FIRST) <= d <= date(d.year, *LAST)


def sowing_rain(obs: Observations, issue: date) -> np.ndarray:
    """Rain of the last 14 days, mm."""
    i = obs.index(issue)
    return obs.rain[i - SOWING_DAYS + 1:i + 1].sum(axis=0)


def topsoil(obs: Observations, issue: date, soil: str) -> np.ndarray:
    """Share of the topsoil's capacity filled with water on the issue date."""
    i = obs.index(issue)
    n = 60
    lat = mandals().lat.to_numpy()
    s = wb.crop_params()["soils"][soil]
    return wb.soil_moisture(obs.rain[i - n + 1:i + 1], wb.usual_eto(issue - timedelta(days=n - 1), n, lat), s["fc"], s["wp"])


def _run(rain: np.ndarray, obs: Observations, issue: date) -> np.ndarray:
    eto = wb.usual_eto(issue + timedelta(days=1), DAYS, mandals().lat.to_numpy())
    start = {s: topsoil(obs, issue, s) for s in wb.SOILS}
    return np.stack([wb.seedlings_survive(rain, eto, start[s], c, s) for c, s in COMBOS])


def survival_share(paths: np.ndarray, obs: Observations, issue: date) -> np.ndarray:
    """[combo, mandal] share of members whose rain keeps the seedlings alive; paths [day, member, mandal]."""
    return _run(paths[:DAYS], obs, issue).mean(axis=1, dtype=np.float32)


def survival_usual(obs: Observations, issue: date, exclude: int | None = None, first_year: int = 2004) -> np.ndarray:
    """The same with the rain of past years after this calendar date (today's soil water, usual rain)."""
    past = []
    for y in range(first_year, obs.last_day.year + 1):
        i = obs.index(date(y, issue.month, min(issue.day, 28))) + 1
        if y != exclude and i + DAYS <= len(obs.rain):
            past.append(obs.rain[i:i + DAYS])
    return _run(np.stack(past, axis=1), obs, issue).mean(axis=1, dtype=np.float32)


def survival_seen(obs: Observations, issue: date) -> np.ndarray | None:
    """What really happened, or None while the 30 days are not over."""
    i = obs.index(issue) + 1
    if i + DAYS > len(obs.rain):
        return None
    return _run(obs.rain[i:i + DAYS, None], obs, issue)[:, 0]
