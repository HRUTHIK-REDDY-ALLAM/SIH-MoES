"""The definitions behind every probability, on short rain series that can be checked by eye."""

import numpy as np
import pytest

from models import events as ev


def rain(text: str) -> np.ndarray:
    return np.array([float(x) for x in text.split()])


def days(n: int, mm: float = 0.0) -> list[float]:
    return [mm] * n


def test_a_day_is_dry_below_2_5_mm():
    assert ev.dry_run_length(rain("0 2.4 2.5 0 0 0 9")).tolist() == [2, 2, 0, 3, 3, 3, 0]


def test_week_1_starts_the_day_after_the_issue_date():
    assert ev.week_slice(30, 1) == slice(30, 37)
    assert ev.week_slice(30, 4) == slice(51, 58)


@pytest.mark.parametrize("wet_day, expected", [
    (None, [1, 1, 1, 1]),
    (33, [0, 1, 1, 1]),         # rain on day 4 of week 1 leaves only 3 days of the next spell in week 1 ...
    (31, [1, 1, 1, 1]),         # ... rain on its 2nd day leaves 5
])
def test_dry_spell_week(wet_day, expected):
    r = np.array([5.0] * 30 + days(35))
    if wet_day:
        r[wet_day] = 10
    assert ev.weekly_events(r, 30)["dry"].astype(int).tolist() == expected


def test_six_dry_days_are_not_a_dry_spell():
    r = np.array(([5.0] + days(6)) * 10)[:65]
    assert not ev.weekly_events(r, 30)["dry"].any()


def test_a_spell_already_under_way_counts():
    r = np.array([5.0] * 25 + days(5) + days(5) + [5.0] * 30)         # 5 dry days before the forecast and 5 in week 1
    assert ev.weekly_events(r, 30)["dry"].tolist() == [True, False, False, False]


def test_long_dry_spell_needs_two_weeks_in_a_row():
    r = np.array([5.0] * 30 + days(14) + [5.0] * 21)
    e = ev.weekly_events(r, 30)
    assert e["dry"].tolist() == [True, True, False, False]
    assert e["long_dry"].tolist() == [True, False, False, False]


def test_heavy_rain_uses_the_imd_limits():
    r = np.array([5.0] * 65)
    r[36], r[37], r[50] = 64.4, 64.5, 115.6                           # last day of week 1, first day of week 2, week 3
    e = ev.weekly_events(r, 30)
    assert e["heavy"].tolist() == [False, True, True, False]
    assert e["very_heavy"].tolist() == [False, False, True, False]
    assert e["total"][0] == pytest.approx(6 * 5 + 64.4)


def test_onset_needs_a_wet_first_day_and_the_usual_five_day_total():
    r = np.array([0.5, 10, 10, 10, 10, 10] + days(5) + [3.0] * 60)
    assert ev.season_onset(r[:, None], np.array([50.0]))["first"][0] == 1
    assert ev.season_onset(r[:, None], np.array([51.0]))["first"][0] == -1


def test_a_false_start_is_followed_by_ten_dry_days():
    wet = [12.0] * 5
    held = np.array(wet + [3.0] * 60)
    failed = np.array(wet + days(10) + wet + [3.0] * 60)
    late = np.array(wet + [3.0] * 26 + days(12) + [3.0] * 40)         # the dry stretch ends after the 30 days
    for r, first, sustained in ((held, 0, 0), (failed, 0, 15), (late, 0, 0)):
        s = ev.season_onset(r[:, None], np.array([55.0]))
        assert (s["first"][0], s["sustained"][0], bool(s["false_start"][0])) == (first, sustained, first != sustained)


def test_onset_by_week_only_grows():
    r = np.array([0.0] * 10 + [15.0] * 5 + [0.0] * 30)
    assert ev.onset_by_week(r[:, None], 0, np.array([60.0]))[:, 0].tolist() == [False, True, True, True]


def test_longest_dry_run():
    assert ev.longest_dry_run(np.array([5.0] * 3 + days(6) + [5.0] + days(9) + [5.0] * 20), 0) == 9
    assert ev.longest_dry_run(np.array(days(40)), 0) == 28


def test_active_and_break_days():
    normal, sd = np.full(20, 8.0), np.full(20, 4.0)
    r = np.array([13, 13, 13, 5, 13, 13] + [2.0] * 5 + [5] + [2.0] * 4 + [5] * 4, float)
    assert ev.active_break(r, normal, sd).tolist() == [1, 1, 1, 0, 0, 0] + [-1] * 5 + [0] * 9      # 2 wet days or 4 dry ones do not count
    assert ev.spells(ev.active_break(r, normal, sd) == -1) == [(6, 5)]


def test_onset_threshold_of_every_mandal(clim):
    """The usual five-day wet spell: 28 to 77 mm, as the website says."""
    assert clim.threshold.min() >= 27.5 and clim.threshold.max() <= 77.5
    assert len(clim.threshold) == 588
