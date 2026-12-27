"""
The published skill is calculated again from the committed forecasts and rain, with separate and simpler code.
If somebody edits a number by hand, one of these tests fails.
"""

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from data.paths import MODEL_DIR, PROCESSED_DIR


@pytest.fixture(scope="module")
def hindcast():
    with np.load(PROCESSED_DIR / "hindcast.npz") as z:
        return {k: z[k] for k in z.files}


@pytest.fixture(scope="module")
def skill():
    return json.loads((MODEL_DIR / "skill_report.json").read_text())


@pytest.fixture(scope="module")
def issues(hindcast):
    return [date.fromisoformat(s) for s in hindcast["issues"]]


def share(a):
    return np.where(a == 255, np.nan, a / 100.0)


def flag(a):
    return np.where(a == 255, np.nan, a.astype(float))


@pytest.mark.parametrize("week", [1, 2, 3, 4])
@pytest.mark.parametrize("event", ["dry", "heavy", "onset"])
def test_brier_skill_and_ranking(hindcast, skill, issues, event, week):
    months = {"onset": (5, 6, 7)}.get(event, (6, 7, 8, 9))
    rows = [i for i, d in enumerate(issues) if d.month in months]
    p, usual, y = (f(hindcast[f"{k}_{event}"])[rows, week - 1].ravel() for f, k in ((share, "p"), (share, "c"), (flag, "y")))
    ok = np.isfinite(p) & np.isfinite(y)
    p, usual, y = p[ok], usual[ok], y[ok]
    said = skill["events"][event][str(week)]
    assert 1 - np.mean((p - y) ** 2) / np.mean((usual - y) ** 2) == pytest.approx(said["bss"], abs=0.004)
    rank = pd.Series(p).rank().to_numpy()
    n1, n0 = y.sum(), (1 - y).sum()
    assert (rank[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0) == pytest.approx(said["auc"], abs=0.004)
    assert y.mean() == pytest.approx(said["base_rate"], abs=0.001)


@pytest.mark.parametrize("event", ["dry", "heavy", "onset", "below", "above"])
def test_said_and_seen_agree(skill, event):
    """A chance of 30 % comes true about 30 % of the time: over all classes the gap is small in every week."""
    for week, s in skill["events"][event].items():
        n = sum(r["count"] for r in s["reliability"])
        assert sum(r["count"] * abs(r["forecast"] - r["observed"]) for r in s["reliability"]) / n < 0.08, (event, week)


def test_every_season_counts(skill, issues):
    assert skill["seasons"] == [2021, 2022, 2023, 2024, 2025, 2026]
    assert skill["forecasts"] == sum(6 <= d.month <= 9 for d in issues) == 209
    assert skill["events"]["dry"]["1"]["bss_low"] > 0                                    # better than the usual chance, beyond doubt


# --- What "came true" means, from the rain itself ----------------------------------------------------------------

def run_around(rain, t):
    """Length of the run of days under 2.5 mm that day t is part of."""
    if rain[t] >= 2.5:
        return 0
    a = b = t
    while rain[a - 1] < 2.5:
        a -= 1
    while b + 1 < len(rain) and rain[b + 1] < 2.5:
        b += 1
    return b - a + 1


def test_the_outcomes_come_from_the_rain_record(hindcast, issues, obs, clim):
    pick = np.random.default_rng(26086)
    checked = {"dry": 0, "heavy": 0, "onset": 0}
    for _ in range(1500):
        i, w, j = int(pick.integers(len(issues))), int(pick.integers(4)), int(pick.integers(588))
        rain, first = obs.rain[:, j], obs.index(issues[i]) + 1
        week = range(first + 7 * w, first + 7 * w + 7)
        if (y := hindcast["y_dry"][i, w, j]) != 255:
            assert y == (sum(run_around(rain, t) >= 7 for t in week) >= 5)
            checked["dry"] += 1
        if (y := hindcast["y_heavy"][i, w, j]) != 255:
            assert y == any(rain[t] >= 64.5 for t in week)
            checked["heavy"] += 1
        if (y := hindcast["y_onset"][i, w, j]) != 255:
            may15 = obs.index(date(issues[i].year, 5, 15))                             # an earlier storm is not the monsoon
            came = any(rain[t] >= 1 and rain[t:t + 5].sum() >= clim.threshold[j] for t in range(max(first, may15), week[-1] + 1))
            assert y == came
            checked["onset"] += 1
    assert min(checked.values()) > 200, checked


def test_the_advice_record_is_reproducible():
    """How often each advice was right (shown next to it on the website)."""
    from impact import advisory_engine as ae, sowing
    from models.track_record import hindcast_states

    states, seen, _ = hindcast_states()
    use = [i for i, (s, o) in enumerate(zip(states, seen)) if np.isfinite(s.dry[0, 0]) and np.isfinite(o["dry"][0, 0])
           and (s.survival is not None or not sowing.in_season(s.issue))]
    record = json.loads((PROCESSED_DIR / "advice_record.json").read_text())
    assert len(use) == record["forecasts"]
    again = ae.track_record([states[i] for i in use], [seen[i] for i in use])
    assert again == record["rules"]
    assert again["sow_now"]["right"] > again["sow_now"]["usual"]
