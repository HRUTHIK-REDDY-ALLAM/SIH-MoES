"""
Varsha: active and break spells of the monsoon over Telangana.

Two views of the same thing:
  * spells of the state-mean rain, June to September. Active: more than one
    standard deviation above normal for 3+ days (Rajeevan et al. 2010). Break:
    below 2.5 mm a day, less than one rainy day, for 5+ days;
  * a two-state hidden Markov model of the 7-day rain, which gives the odds that
    a break is under way right now and how long spells usually last.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from data.observations import Observations
from models import blend, events as ev

LOG2PI = np.log(2 * np.pi)


def state_mean(rain: np.ndarray) -> np.ndarray:
    return rain.mean(axis=-1)


class StateNormals:
    """Daily normal and standard deviation of state-mean rain (1991-2020, smoothed over 21 days)."""

    def __init__(self, obs: Observations):
        s = state_mean(obs.rain)
        d = pd.DatetimeIndex(obs.dates)
        ok = (d.year >= 1991) & (d.year <= 2020) & (d.day_of_year <= 365)
        t = pd.Series(s[ok]).groupby(d.day_of_year[ok].to_numpy())
        mean, var = t.mean().to_numpy(), t.var().to_numpy()
        self.mean, self.sd = self._smooth(mean), np.sqrt(self._smooth(var))

    @staticmethod
    def _smooth(a: np.ndarray, half: int = 10) -> np.ndarray:
        b = np.concatenate([a[-half:], a, a[:half]])
        return np.convolve(b, np.ones(2 * half + 1) / (2 * half + 1), mode="valid")

    def at(self, days: list[date]) -> tuple[np.ndarray, np.ndarray]:
        k = [min(d.timetuple().tm_yday, 365) - 1 for d in days]
        return self.mean[k], self.sd[k]


def season_days(year: int) -> list[date]:
    a = date(year, 6, 1)
    return [a + timedelta(days=i) for i in range(122)]


def observed_spells(obs: Observations, normals: StateNormals, year: int) -> dict:
    """Active and break spells of one June-September season, as far as it has been observed."""
    days = [d for d in season_days(year) if d <= obs.last_day]
    if not days:
        return {"active": [], "break": [], "days": []}
    i = obs.index(days[0])
    s = state_mean(obs.rain[i:i + len(days)])
    mean, sd = normals.at(days)
    f = ev.active_break(s, mean, sd)
    pack = lambda sign: [{"start": days[a].isoformat(), "end": days[a + n - 1].isoformat(), "days": n}  # noqa: E731
                         for a, n in ev.spells(f == sign)]
    return {"active": pack(1), "break": pack(-1),
            "days": [{"date": d.isoformat(), "rain": round(float(r), 1), "normal": round(float(m), 1), "state": int(k)}
                     for d, r, m, k in zip(days, s, mean, f)]}


def daily_flags(obs: Observations, normals: StateNormals) -> np.ndarray:
    """+1 active, -1 break, 0 neither for every day on record (June to September; 0 otherwise)."""
    days = [d.astype(object) for d in obs.dates]
    mean, sd = normals.at(days)
    f = ev.active_break(state_mean(obs.rain), mean, sd)
    return np.where([6 <= d.month <= 9 for d in days], f, 0).astype(np.int8)


SPELLS = (5, 7, 10, 14)                 # break lengths, days
PAST = 10                                # observed days joined to the forecast, so a running break keeps its age


def _in_season(days: list[date]) -> np.ndarray:
    return np.array([6 <= d.month <= 9 for d in days])


def ensemble_outlook(paths: list[np.ndarray], obs: Observations, normals: StateNormals, issue: date) -> dict | None:
    """
    Raw share of members, from gauge-scale paths [day, member, mandal]; every model counts the same.
    active, breaks  [28] state-wide regime on each of the next 28 days
    spell           [SPELLS] a break of at least that many days, ongoing or starting in the next 28 days
    """
    days = [issue + timedelta(days=k + 1 - PAST) for k in range(28 + PAST)]
    season = _in_season(days)
    if not season[PAST:].any():
        return None
    mean, sd = normals.at(days)
    i = obs.index(issue)
    past = state_mean(obs.rain[i - PAST + 1:i + 1])
    sims = np.concatenate([state_mean(p[:28]) for p in paths], axis=1)                    # [day, member]
    f = ev.active_break(np.concatenate([np.broadcast_to(past[:, None], (PAST, sims.shape[1])), sims]), mean, sd)
    f = np.where(season[:, None], f, 0)
    w = np.concatenate([np.full(p.shape[1], 1 / (len(paths) * p.shape[1])) for p in paths])
    longest = _longest_ahead(f)
    return {"active": (f[PAST:] == 1) @ w, "breaks": (f[PAST:] == -1) @ w,
            "spell": np.array([w[longest >= k].sum() for k in SPELLS])}


def _longest_ahead(f: np.ndarray) -> np.ndarray:
    """Longest break that touches the forecast days; f [PAST + 28, member]."""
    run = ev._runs(f == -1)
    return run[PAST:].max(axis=0)


def usual_outlook(flags: np.ndarray, obs: Observations, issue: date, exclude: int | None, first_year: int = 2004) -> dict:
    """The same three numbers from past years around this calendar date."""
    a, b, sp, n = np.zeros(28), np.zeros(28), np.zeros(len(SPELLS)), 0
    season = _in_season([issue + timedelta(days=k + 1 - PAST) for k in range(28 + PAST)])
    for y in range(first_year, obs.last_day.year + 1):
        if y == exclude:
            continue
        i = obs.index(date(y, issue.month, min(issue.day, 28))) + 1
        for shift in range(-9, 10, 3):
            j = i + shift
            if j + 28 > len(flags):
                continue
            f = np.where(season, flags[j - PAST:j + 28], 0)
            a, b, n = a + (f[PAST:] == 1), b + (f[PAST:] == -1), n + 1
            sp += [_longest_ahead(f[:, None])[0] >= k for k in SPELLS]
    return {"active": a / n, "breaks": b / n, "spell": sp / n}


def seen_outlook(flags: np.ndarray, obs: Observations, issue: date) -> dict | None:
    """What really happened after this date, or None while the 28 days are not over."""
    i = obs.index(issue) + 1
    if i + 28 + 4 > len(flags):
        return None
    f = np.where(_in_season([issue + timedelta(days=k + 1 - PAST) for k in range(28 + PAST)]), flags[i - PAST:i + 28], 0)
    longest = _longest_ahead(f[:, None])[0]
    return {"active": (f[PAST:] == 1).astype(float), "breaks": (f[PAST:] == -1).astype(float),
            "spell": np.array([float(longest >= k) for k in SPELLS])}


def calibrate(raw: dict, usual: dict, weights: dict) -> dict:
    """Ensemble shares pulled towards the usual chance, as far as past seasons say they should be."""
    out = {}
    for name in ("active", "breaks", "spell"):
        out[name] = np.empty(len(raw[name]))
        for k in range(len(raw[name])):
            b = weights[name][k // 7 if name != "spell" else k]
            out[name][k] = blend.apply(np.array(b), *blend.design(usual[name][k:k + 1], {"gefs": raw[name][k:k + 1]}, ("gefs",)))[0]
    out["spell"] = np.minimum.accumulate(out["spell"])                        # a longer break is never more likely
    return out


# --- Hidden Markov model --------------------------------------------------------

def _signal(rain: np.ndarray, window: int = 7) -> np.ndarray:
    """log(1 + trailing 7-day mean rain), time on axis 0."""
    c = np.concatenate([np.zeros((1, *rain.shape[1:])), np.cumsum(rain, axis=0)])
    t = np.arange(1, len(rain) + 1)
    lo = np.maximum(t - window, 0)
    n = (t - lo).reshape(-1, *([1] * (rain.ndim - 1)))
    return np.log1p((c[t] - c[lo]) / n)


class RegimeHMM:
    """Two Gaussian states, 0 = break and 1 = active, fitted by Baum-Welch in plain numpy."""

    def __init__(self, means, variances, trans, start):
        self.means, self.vars = np.asarray(means, float), np.asarray(variances, float)
        self.A, self.pi = np.asarray(trans, float), np.asarray(start, float)

    def _emission(self, x):
        x = x[..., None]
        return np.exp(-0.5 * (LOG2PI + np.log(self.vars) + (x - self.means) ** 2 / self.vars)) + 1e-300

    @classmethod
    def fit(cls, obs: Observations, years, iterations: int = 60) -> RegimeHMM:
        cols = np.arange(0, obs.rain.shape[1], 6)
        X = np.hstack([_signal(obs.rain[obs.index(date(y, 6, 5)):obs.index(date(y, 10, 5)), cols]) for y in years])
        T, N = X.shape
        m = cls(np.quantile(X, [0.25, 0.8]), [X.var() / 2] * 2, [[0.9, 0.1], [0.1, 0.9]], [0.5, 0.5])
        previous = -np.inf
        for _ in range(iterations):
            B = m._emission(X)
            alpha, beta, c = np.zeros((T, N, 2)), np.ones((T, N, 2)), np.zeros((T, N))
            alpha[0] = m.pi * B[0]
            c[0] = alpha[0].sum(axis=1)
            alpha[0] /= c[0][:, None]
            for t in range(1, T):
                alpha[t] = (alpha[t - 1] @ m.A) * B[t]
                c[t] = alpha[t].sum(axis=1)
                alpha[t] /= c[t][:, None]
            for t in range(T - 2, -1, -1):
                beta[t] = ((B[t + 1] * beta[t + 1]) @ m.A.T) / c[t + 1][:, None]
            g = alpha * beta
            g /= g.sum(axis=2, keepdims=True)
            xi = (alpha[:-1, :, :, None] * m.A * (B[1:] * beta[1:])[:, :, None, :]) / c[1:, :, None, None]
            n = g.sum(axis=(0, 1))
            m.means = (g * X[..., None]).sum(axis=(0, 1)) / n
            m.vars = np.maximum((g * X[..., None] ** 2).sum(axis=(0, 1)) / n - m.means ** 2, 0.05)
            a = xi.sum(axis=(0, 1))
            m.A, m.pi = a / a.sum(axis=1, keepdims=True), g[0].mean(axis=0)
            ll = float(np.log(c).sum())
            if ll - previous < 1e-6 * abs(ll):
                break
            previous = ll
        if m.means[0] > m.means[1]:
            o = [1, 0]
            m.means, m.vars, m.pi, m.A = m.means[o], m.vars[o], m.pi[o], m.A[np.ix_(o, o)]
        return m

    def break_probability(self, rain: np.ndarray) -> np.ndarray:
        """P(break state now | rain up to now) for each mandal; rain [day, mandal], last 60 days are enough."""
        B = self._emission(_signal(rain))
        a = self.pi * B[0]
        for t in range(len(rain)):
            a = (a @ self.A) * B[t] if t else a
            a = a / a.sum(axis=-1, keepdims=True)
        return a[..., 0]

    def typical_days(self) -> dict:
        return {"break": round(1 / max(1 - self.A[0, 0], 1e-6), 1), "active": round(1 / max(1 - self.A[1, 1], 1e-6), 1)}

    def to_dict(self) -> dict:
        return {"means": self.means.tolist(), "variances": self.vars.tolist(), "trans": self.A.tolist(),
                "start": self.pi.tolist()}

    @classmethod
    def from_dict(cls, d: dict) -> RegimeHMM:
        return cls(d["means"], d["variances"], d["trans"], d["start"])
