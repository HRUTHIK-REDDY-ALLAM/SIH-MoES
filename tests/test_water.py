"""Soil water and the sowing question, against FAO-56 and plain reasoning."""

from datetime import date

import numpy as np
import pytest

from impact import sowing, water_balance as wb


def test_evapotranspiration_matches_fao56():
    """FAO-56 example 8: at 20 degrees south on 3 September, Ra is 32.2 MJ per square metre and day."""
    et0 = wb.hargreaves(20.0, 30.0, 246, -20.0)
    ra = et0 / (0.0023 * (25 + 17.8) * np.sqrt(10) * 0.408)
    assert ra == pytest.approx(32.2, abs=0.15)


def test_usual_evapotranspiration_of_telangana():
    from data.observations import mandals

    lat = mandals().lat.to_numpy()
    may, august = (wb.usual_eto(date(2026, m, 1), 30, lat).mean() for m in (5, 8))
    assert 5.5 < may < 8 and 3.5 < august < 5.5


def test_the_soil_holds_neither_less_than_nothing_nor_more_than_it_can():
    eto = np.full((100, 1), 6.0)
    assert wb.soil_moisture(np.zeros((100, 1)), eto, 0.23, 0.11)[0] == 0
    assert 0.85 < wb.soil_moisture(np.full((100, 1), 80.0), eto, 0.23, 0.11)[0] <= 1
    wet, wetter = (wb.soil_moisture(np.full((100, 1), x), eto, 0.38, 0.21)[0] for x in (3.0, 5.0))
    assert wet < wetter


@pytest.mark.parametrize("soil", wb.SOILS)
@pytest.mark.parametrize("crop", wb.RAINFED)
def test_seedlings(crop, soil):
    eto, full = np.full((40, 1), 5.0), np.array([1.0])
    dry, showers = np.zeros((40, 1)), np.full((40, 1), 6.0)
    assert wb.seedlings_survive(showers, eto, full, crop, soil)[0]
    long_stage = wb.crop_params()["crops"][crop]["stages"]["initial"] >= 30
    if long_stage:
        assert not wb.seedlings_survive(dry, eto, full, crop, soil)[0]
    assert not wb.seedlings_survive(dry, eto, np.array([0.1]), crop, soil)[0]


@pytest.mark.parametrize("soil, low, high", [("light", 14, 20), ("heavy", 18, 25)])
def test_a_full_soil_carries_seedlings_through_two_to_three_dry_weeks(soil, low, high):
    """With the usual evaporation of late June in every mandal. ICAR-CRIDA plans link 15 to 20 dry days with poor crop stand."""
    from data.observations import mandals

    eto = wb.usual_eto(date(2026, 6, 25), 40, mandals().lat.to_numpy())

    def alive(gap):
        rain = np.zeros_like(eto)
        rain[gap:] = 30.0
        return wb.seedlings_survive(rain, eto, np.ones(eto.shape[1]), "cotton", soil)

    assert alive(low).all()
    assert not alive(high).any()


def test_crop_stages():
    assert [wb.crop_stage("cotton", d) for d in (-1, 0, 29, 30, 79, 80, 139, 140, 184, 185)] == [
        "not_sown", "initial", "initial", "development", "development", "mid", "mid", "late", "late", "harvested"]


def test_survival_can_be_checked_afterwards(obs):
    """On 2 July 2026 seedlings met the break of 6 to 16 July. The rule must be able to say yes and no."""
    seen = sowing.survival_seen(obs, date(2026, 7, 2))
    assert seen.shape == (len(sowing.COMBOS), 588)
    assert 0.2 < seen.mean() < 0.98
    assert sowing.survival_seen(obs, obs.last_day) is None
