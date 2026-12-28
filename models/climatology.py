"""
Varsha: climatology, the honest baseline every forecast must beat.

For each mandal and calendar day: how often each weekly event happened in past
years, and the spread of weekly rain. Estimates pool a 21-day window, all years
and nearby mandals (Gaussian weights, 20 km), because one gauge alone is noisy.

Weekly events use the gauge era (2004 on): the older gridded data smooths local
cloudbursts, and tests on 2021-2026 showed the gauge-era baseline is the harder
one to beat. The onset, one value per year, uses every year since 1991.

`exclude=year` removes a year, so hindcasts never see the season they predict.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from data.observations import Observations, mandals
from models import events as ev

HALF_WINDOW = 10
SPACE_KM = 20.0
QUANTILES = np.array([0.05, 0.10, 0.25, 1 / 3, 0.50, 2 / 3, 0.75, 0.90, 0.95])
EVENTS = ("dry", "long_dry", "heavy", "very_heavy")
SPELL_LEVELS = np.array([0.1, 0.5, 0.9])


def distance_km() -> np.ndarray:
    m = mandals()
    lat, lon = np.radians(m.lat.to_numpy()), np.radians(m.lon.to_numpy())
    x, y = lon * np.cos(lat.mean()) * 6371.0, lat * 6371.0
    return np.hypot(x[:, None] - x[None], y[:, None] - y[None])


def neighbour_weights(scale_km: float = SPACE_KM) -> np.ndarray:
    w = np.exp(-0.5 * (distance_km() / scale_km) ** 2)
    w[w < 0.02] = 0
    return (w / w.sum(axis=1, keepdims=True)).astype(np.float32)


class Climatology:
    def __init__(self, obs: Observations, first_year: int = 2004, onset_from: int = 1991):
        self.obs = obs
        dates = pd.DatetimeIndex(obs.dates)
        self.years = np.arange(first_year, int(dates[-1].year) + 1)
        self.onset_years = np.arange(onset_from, int(dates[-1].year) + 1)
        self.threshold = ev.usual_wet_spell(obs.rain, dates.month.to_numpy(), dates.year.to_numpy())
        self.W = neighbour_weights()
        run = ev.dry_run_length(obs.rain)
        in_spell = (run >= ev.SPELL_DAYS).astype(np.float32)
        n = len(obs.rain)
        spell_days = np.nan_to_num(ev.forward_sum(in_spell, 7), nan=0)
        peak = np.full(obs.rain.shape, 0, np.float32)
        for k in range(7):
            peak[:n - 7] = np.maximum(peak[:n - 7], obs.rain[k:n - 7 + k])
        dry = spell_days >= ev.SPELL_WEEK_DAYS
        week = {"dry": dry, "long_dry": np.concatenate([dry[:-7] & dry[7:], dry[-7:]]), "heavy": peak >= ev.HEAVY,
                "very_heavy": peak >= ev.VERY_HEAVY}
        total = ev.forward_sum(obs.rain, 7)
        valid_until = n - 21                                       # a spell near the end is not finished yet
        # by_year[event][year, day of year (0-364), mandal]; the last days of a year borrow from the next.
        self._starts = {y: obs.index(date(int(y), 1, 1)) for y in self.years}
        shape = (len(self.years), 365, obs.rain.shape[1])
        self._hit = {k: np.zeros(shape, bool) for k in EVENTS}
        self._cnt = np.zeros((len(self.years), 365), np.float32)
        self._total = np.full(shape, np.nan, np.float32)
        for i, y in enumerate(self.years):
            a = self._starts[y]
            m = max(0, min(365, valid_until - a))
            if m <= 0:
                continue
            for k in EVENTS:
                self._hit[k][i, :m] = week[k][a:a + m]
            self._total[i, :m] = total[a:a + m]
            self._cnt[i, :m] = 1
        self._prob_cache: dict = {}
        self._quant_cache: dict = {}
        self._first = None

    # --- weekly events ---------------------------------------------------------

    @staticmethod
    def _smooth_doy(a: np.ndarray) -> np.ndarray:
        """Circular moving sum over the 21-day window along axis 0."""
        k = HALF_WINDOW
        b = np.concatenate([a[-k:], a, a[:k]])
        c = np.concatenate([np.zeros((1, *a.shape[1:]), a.dtype), np.cumsum(b, axis=0, dtype=np.float64)])
        return c[2 * k + 1:] - c[:-(2 * k + 1)]

    def weekly_probability(self, event: str, exclude: int | None = None) -> np.ndarray:
        """[365, mandal] chance of the event in the 7 days starting on each calendar day."""
        key = (event, exclude)
        if key not in self._prob_cache:
            keep = self.years != (exclude if exclude is not None else -1)
            num = self._smooth_doy(self._hit[event][keep].sum(axis=0, dtype=np.float32))
            den = self._smooth_doy(self._cnt[keep].sum(axis=0)[:, None])
            p = (num / np.maximum(den, 1)).astype(np.float32) @ self.W.T
            n_eff = den / 4.0                                      # neighbouring days are not independent
            state = p.mean(axis=1, keepdims=True)
            p = (p * n_eff + state * 5) / (n_eff + 5)              # shrink a little to the state mean
            self._prob_cache[key] = np.clip(p, 0.0005, 0.9995).astype(np.float32)
        return self._prob_cache[key]

    def weekly_quantiles(self, doy: int, exclude: int | None = None) -> np.ndarray:
        """[len(QUANTILES), mandal] of the 7-day rain total starting on calendar day index doy (0-364)."""
        doy = int(doy) // 5 * 5
        key = (doy, exclude)
        if key not in self._quant_cache:
            keep = self.years != (exclude if exclude is not None else -1)
            rows = np.arange(doy - HALF_WINDOW, doy + HALF_WINDOW + 1, 2) % 365
            x = self._total[keep][:, rows].reshape(-1, self._total.shape[2])
            x = x[np.isfinite(x).all(axis=1)]
            q = np.quantile(x, QUANTILES, axis=0).astype(np.float32)
            self._quant_cache[key] = np.maximum.accumulate(q @ self.W.T, axis=0)
        return self._quant_cache[key]

    def longest_spell(self, issue: date, exclude: int | None = None) -> np.ndarray:
        """[P10 P50 P90, mandal] of the longest dry run in the 28 days after this calendar date."""
        doy = min((issue + timedelta(days=1)).timetuple().tm_yday, 365) - 1
        x = []
        for y in self.years:
            if y == exclude:
                continue
            for k in range(-9, 10, 3):
                i = self._starts[y] + doy + k
                if i >= 0 and i + 28 <= len(self.obs.rain):
                    x.append(ev.longest_dry_run(self.obs.rain, i))
        return (np.quantile(np.stack(x).astype(np.float32), SPELL_LEVELS, axis=0) @ self.W.T).astype(np.float32)

    # --- onset -------------------------------------------------------------------

    def onset_table(self) -> dict:
        """Per year and mandal: first wet spell and sustained onset (days after 15 May, -1 = none)."""
        if self._first is None:
            f, s, false, years = [], [], [], []
            for y in self.onset_years:
                a, b = ev.onset_search(int(y))
                i, j = self.obs.index(a), self.obs.index(b) + 45
                if j > len(self.obs.rain):
                    continue
                r = ev.season_onset(self.obs.rain[i:j], self.threshold)
                f.append(r["first"]), s.append(r["sustained"]), false.append(r["false_start"]), years.append(int(y))
            self._first = {"first": np.stack(f), "sustained": np.stack(s), "false_start": np.stack(false),
                           "years": np.array(years)}
        return self._first

    def onset_probability(self, issue: date, exclude: int | None = None, kind: str = "first") -> np.ndarray:
        """[week, mandal] chance that the onset comes by the end of week 1-4, given it has not come by `issue`."""
        t = self.onset_table()
        keep = t["years"] != (exclude if exclude is not None else -1)
        o = np.where(t[kind] < 0, 400, t[kind])[keep].astype(np.float32)
        d0 = (issue - ev.onset_search(issue.year)[0]).days
        spread = 3.0                                               # days; smooths the 35-year sample

        def still_waiting(day):
            z = np.clip((o - day - 0.5) / spread, -8, 8)
            return (1 / (1 + np.exp(-1.7 * z))).mean(axis=0) @ self.W.T

        s0 = np.maximum(still_waiting(d0), 1e-3)
        return np.stack([np.clip(1 - still_waiting(d0 + 7 * w) / s0, 0.001, 0.999) for w in range(1, ev.WEEKS + 1)])

    def false_start_rate(self, exclude: int | None = None) -> np.ndarray:
        t = self.onset_table()
        keep = t["years"] != (exclude if exclude is not None else -1)
        return t["false_start"][keep].mean(axis=0) @ self.W.T

    # --- everything for one forecast ----------------------------------------------

    def for_issue(self, issue: date, exclude: int | None = None) -> dict:
        starts = [issue + timedelta(days=7 * w + 1) for w in range(ev.WEEKS)]
        doy = [min(s.timetuple().tm_yday, 365) - 1 for s in starts]
        out = {k: np.stack([self.weekly_probability(k, exclude)[d] for d in doy]) for k in EVENTS}
        out["quantiles"] = np.stack([self.weekly_quantiles(d, exclude) for d in doy])      # [week, q, mandal]
        out["longest"] = self.longest_spell(issue, exclude)                                 # [q, mandal]
        a, b = ev.onset_search(issue.year)
        if a - timedelta(days=28) <= issue < b:
            out["onset"] = self.onset_probability(issue, exclude)
        return out
