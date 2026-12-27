"""
Varsha: event definitions as code (thresholds in config/event_thresholds.yaml).

Every function takes rainfall with time on axis 0 and any trailing shape, so the
same code labels observations [day, mandal] and ensembles [day, member, mandal].

Day convention: a forecast issued on date D covers D+1, D+2, ...; week 1 is
D+1 to D+7. Rain on a date is the 24 h total reported that morning.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache

import numpy as np
import yaml

from data.paths import CONFIG_DIR


@lru_cache(maxsize=1)
def thresholds() -> dict:
    with open(CONFIG_DIR / "event_thresholds.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


_T = thresholds()
RAINY = _T["rainfall"]["rainy_day"]
HEAVY = _T["rainfall"]["heavy"]
VERY_HEAVY = _T["rainfall"]["very_heavy"]
WET_DAYS = _T["onset"]["wet_spell_days"]
FIRST_DAY_MM = _T["onset"]["first_day_mm"]
FALSE_WINDOW = _T["onset"]["false_start"]["window_days"]
FALSE_DRY_DAYS = _T["onset"]["false_start"]["dry_days"]
FALSE_MAX_MM = _T["onset"]["false_start"]["max_total_mm"]
SPELL_DAYS = _T["dry_spell"]["min_days"]
SPELL_WEEK_DAYS = _T["dry_spell"]["week_days"]
LONG_SPELL_DAYS = _T["dry_spell"]["long_days"]
WEEKS = _T["forecast"]["weeks"]


def onset_search(year: int) -> tuple[date, date]:
    o = _T["onset"]
    return date(year, *o["search_start"]), date(year, *o["search_end"])


def forward_sum(rain: np.ndarray, days: int) -> np.ndarray:
    """out[t] = rain[t] + ... + rain[t+days-1]; NaN where the window runs past the end."""
    c = np.concatenate([np.zeros((1, *rain.shape[1:])), np.cumsum(rain, axis=0, dtype=np.float64)])
    out = np.full(rain.shape, np.nan, dtype=np.float32)
    n = len(rain) - days + 1
    if n > 0:
        out[:n] = c[days:] - c[:-days]
    return out


def dry_run_length(rain: np.ndarray) -> np.ndarray:
    """For each day: length of the run of dry days (< 2.5 mm) it belongs to, 0 on a rainy day."""
    return _runs(rain < RAINY)


def usual_wet_spell(rain: np.ndarray, months: np.ndarray, years: np.ndarray) -> np.ndarray:
    """Mean total of 5-day wet spells, May-October 1991-2020, for each mandal (the onset threshold)."""
    s = forward_sum(rain, WET_DAYS)
    use = (months >= 5) & (months <= 10) & (years >= 1991) & (years <= 2020)
    ok = use[:, None] & (rain >= FIRST_DAY_MM) & np.isfinite(s)
    return (np.where(ok, s, 0).sum(axis=0) / np.maximum(ok.sum(axis=0), 1)).astype(np.float32)


def wet_spell_starts(rain: np.ndarray, threshold: np.ndarray) -> np.ndarray:
    """True where a wet spell that meets the onset criterion starts."""
    s = forward_sum(rain, WET_DAYS)
    return (rain >= FIRST_DAY_MM) & (np.nan_to_num(s, nan=-1.0) >= threshold)


def rains_fail_after(rain: np.ndarray) -> np.ndarray:
    """True on day t if a 10-day stretch with < 5 mm begins on t+1 ... and ends within 30 days."""
    dry10 = forward_sum(rain, FALSE_DRY_DAYS) < FALSE_MAX_MM          # NaN compares False
    n = FALSE_WINDOW - FALSE_DRY_DAYS + 1
    c = np.concatenate([np.zeros((1, *rain.shape[1:]), np.int32), np.cumsum(dry10, axis=0, dtype=np.int32)])
    t = np.arange(len(rain))
    lo, hi = np.minimum(t + 1, len(rain)), np.minimum(t + 1 + n, len(rain))
    return (c[hi] - c[lo]) > 0


def season_onset(rain: np.ndarray, threshold: np.ndarray) -> dict:
    """
    First wet spell and sustained onset for one season.

    rain starts on the first search day and runs at least 30 days past the last.
    Returns arrays of day offsets (-1 = never): `first`, `sustained`, and the
    flag `false_start` (the first wet spell was followed by failing rains).
    """
    start = wet_spell_starts(rain, threshold)
    good = start & ~rains_fail_after(rain)

    def first(flags):
        return np.where(flags.any(axis=0), flags.argmax(axis=0), -1)

    f, s = first(start), first(good)
    return {"first": f, "sustained": s, "false_start": (f >= 0) & (s != f)}


def week_slice(offset: int, week: int) -> slice:
    """Rows of week 1..4 when the first forecast day is row `offset`."""
    return slice(offset + 7 * (week - 1), offset + 7 * week)


def weekly_events(rain: np.ndarray, offset: int, run: np.ndarray | None = None) -> dict[str, np.ndarray]:
    """
    Events in weeks 1-4 of a forecast whose first day is row `offset`.
    `rain` should hold at least 30 earlier days (to see a spell already under way)
    and one week after week 4 (to see whether a spell reaches 7 days).

    Returns arrays [week, ...]: dry (dry-spell week), long_dry (that week and the
    next are both dry-spell weeks), heavy, very_heavy, total (mm).
    """
    run = dry_run_length(rain) if run is None else run
    in_spell = run >= SPELL_DAYS
    dry = [in_spell[week_slice(offset, w)].sum(axis=0) >= SPELL_WEEK_DAYS for w in range(1, WEEKS + 2)]
    out: dict[str, list] = {"dry": dry[:WEEKS], "long_dry": [a & b for a, b in zip(dry[:-1], dry[1:])],
                            "heavy": [], "very_heavy": [], "total": []}
    for w in range(1, WEEKS + 1):
        s = week_slice(offset, w)
        peak = rain[s].max(axis=0)
        out["heavy"].append(peak >= HEAVY)
        out["very_heavy"].append(peak >= VERY_HEAVY)
        out["total"].append(rain[s].sum(axis=0))
    return {k: np.stack(v) for k, v in out.items()}


def longest_dry_run(rain: np.ndarray, offset: int, days: int = 7 * WEEKS) -> np.ndarray:
    """Longest run of dry days (< 2.5 mm) inside the forecast window that starts at row `offset`."""
    dry = rain[offset:offset + days] < RAINY
    run = np.zeros(dry.shape[1:], np.int16)
    best = run.copy()
    for t in range(len(dry)):
        run = np.where(dry[t], run + 1, 0).astype(np.int16)
        np.maximum(best, run, out=best)
    return best


def onset_by_week(rain: np.ndarray, offset: int, threshold: np.ndarray) -> np.ndarray:
    """[week, ...] True if an onset wet spell starts between the first forecast day and the end of week w."""
    start = wet_spell_starts(rain, threshold)[offset:offset + 7 * WEEKS]
    cum = np.maximum.accumulate(start, axis=0)
    return np.stack([cum[min(7 * w, len(cum)) - 1] for w in range(1, WEEKS + 1)])


def active_break(state_rain: np.ndarray, normal: np.ndarray, sd: np.ndarray) -> np.ndarray:
    """State-wide regime per day: +1 active, -1 break, 0 neither. state_rain [day] or [day, member]."""
    r = _T["regime"]
    x = state_rain.reshape(len(state_rain), -1)
    z = (x - np.asarray(normal)[:, None]) / np.asarray(sd)[:, None]
    out = np.where(_runs(z > r["active_z"]) >= r["active_days"], 1, 0)
    out = np.where(_runs(x < r["break_mm"]) >= r["break_days"], -1, out)
    return out.reshape(state_rain.shape).astype(np.int8)


def _runs(flag: np.ndarray) -> np.ndarray:
    """Length of the run of True that each element belongs to (0 where False), time on axis 0."""
    out = np.zeros(flag.shape, np.int32)
    run = np.zeros(flag.shape[1:], np.int32)
    for t in range(len(flag)):
        run = np.where(flag[t], run + 1, 0)
        out[t] = run
    for t in range(len(flag) - 2, -1, -1):
        out[t] = np.where(flag[t] & flag[t + 1], out[t + 1], out[t])
    return out


def spells(flags: np.ndarray) -> list[tuple[int, int]]:
    """(start, length) of each True run in a 1-D flag array."""
    f = np.concatenate([[0], np.asarray(flags).astype(np.int8), [0]])
    d = np.diff(f)
    a, b = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
    return [(int(i), int(j - i)) for i, j in zip(a, b)]
