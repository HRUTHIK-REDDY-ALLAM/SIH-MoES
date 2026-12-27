"""The committed data is what it says it is: complete, in the right place, and showing what everybody remembers."""

import json

import numpy as np
import pandas as pd
import pytest

from data import drivers, observations
from data.paths import REFERENCE_DIR, ROOT


@pytest.fixture(scope="module")
def monsoon_rain(obs):
    """June to September rain of the state by year, percent of the 1991-2020 mean."""
    d = pd.DatetimeIndex(obs.dates)
    use = (d.month >= 6) & (d.month <= 9)
    total = pd.Series(obs.rain[use].mean(axis=1)).groupby(d.year[use]).sum()
    return 100 * total / total.loc[1991:2020].mean()


def test_every_mandal_has_rain_for_every_day_since_1991(obs):
    assert str(obs.dates[0]) == "1991-01-01" and str(obs.dates[-1]) >= "2026-12-20"
    assert (np.diff(obs.dates).astype(int) == 1).all()
    assert obs.rain.shape == (len(obs.dates), 588) and np.isfinite(obs.rain).all() and obs.rain.min() >= 0
    assert obs.lgd.tolist() == observations.mandals().lgd.tolist()
    assert set(np.unique(obs.source)) == {observations.GAUGE, observations.IMD}


def test_gauges_cover_every_monsoon_since_2004(obs):
    d = pd.DatetimeIndex(obs.dates)
    use = (d.year >= 2004) & (d.month >= 6) & (d.month <= 9)
    share = pd.Series((obs.source[use] == observations.GAUGE).mean(axis=1)).groupby(d.year[use]).mean()
    assert share.min() > 0.7, share.round(2).to_dict()


@pytest.mark.parametrize("year", [2002, 2009, 2014])
def test_drought_years(monsoon_rain, year):
    assert monsoon_rain[year] < 80


@pytest.mark.parametrize("year", [2010, 2013, 2016, 2020, 2021, 2022])
def test_wet_years(monsoon_rain, year):
    assert monsoon_rain[year] > 115


def test_the_record_rain_of_27_july_2023(obs):
    """The heaviest day in Telangana's record, at Chityal in Jayashankar Bhupalpally district."""
    day, mandal = np.unravel_index(obs.rain.argmax(), obs.rain.shape)
    m = observations.mandals().iloc[mandal]
    assert (str(obs.dates[day]), m["name"], m.district) == ("2023-07-27", "Chityal", "Jayashankar Bhupalpally")
    assert 600 < obs.rain[day, mandal] < 650 and obs.source[day, mandal] == observations.GAUGE


def test_ocean_and_atmosphere_show_the_known_events():
    daily, dmi, roni = drivers.load()
    nino = daily.nino34.dropna()
    for year in (1997, 2015, 2023):
        assert nino[str(year)].max() >= 2.0, f"El Nino of {year}"
    for year in (1998, 2010):
        assert nino[str(year)].min() <= -1.5, f"La Nina of {year}"
    dmi = pd.Series(dmi.dmi.to_numpy(), pd.DatetimeIndex(dmi.month))
    assert dmi.idxmax() == pd.Timestamp("2019-10-01")                 # the strongest positive dipole on record
    assert daily.index.is_monotonic_increasing and daily.index.is_unique
    assert daily.mjo_amp.dropna().between(0, 6).all()
    jet = daily.llj.dropna()
    assert jet[jet.index.month == 7].mean() > 8 > 2 > jet[jet.index.month == 1].mean()      # the monsoon wind blows in July, not in January


def test_nothing_is_used_before_it_was_published():
    from datetime import date

    k = drivers.known_at(date(2026, 7, 2))
    for key, lag in (("nino34_date", drivers.LAG["nino34"]), ("mjo_date", drivers.LAG["mjo"]), ("region_date", drivers.LAG["region"])):
        assert (date(2026, 7, 2) - k[key]).days >= lag, key
    assert k["roni_month"] < date(2026, 7, 1) and k["dmi_month"] < date(2026, 7, 1)


def test_mandals_and_their_map():
    m = observations.mandals()
    assert len(m) == 588 and m.lgd.is_unique and m.district.nunique() == 33
    assert m.lat.between(15.8, 19.95).all() and m.lon.between(77.2, 81.4).all()
    assert set(m.soil) == {"light", "heavy"} and m.name_te.str.contains("[\u0c00-\u0c7f]").all()
    assert m.clay.between(5, 65).all()
    for name, n in (("mandals", 588), ("districts", 33)):
        text = (ROOT / "frontend" / "public" / "geo" / f"{name}.json").read_text(encoding="utf-8")
        shapes = json.loads(text)
        assert n == len(shapes["features"] if "features" in shapes else shapes["shapes"] if "shapes" in shapes else next(iter(shapes["objects"].values()))["geometries"]), name


def test_gram_panchayats():
    m = observations.mandals().set_index("lgd")
    g = pd.read_csv(REFERENCE_DIR / "panchayats.csv", encoding="utf-8", keep_default_na=False)
    assert len(g) == 12769 and g.code.is_unique
    g = g[g.block_lgd.isin(m.index)]
    assert len(g) == 12769
    here = m.loc[g.block_lgd]
    km = np.hypot((g.lon.to_numpy() - here.lon.to_numpy()) * 105.5, (g.lat.to_numpy() - here.lat.to_numpy()) * 110.6)
    assert np.quantile(km, 0.99) < 25 and km.max() < 60
    assert g.position.str.startswith("office").mean() > 0.97          # the rest are marked on the website


def test_crop_areas_add_up_to_the_state():
    """Kharif 2017-18 and 2018-19 mean, lakh hectares: about 18 of cotton, 11 of paddy, 4 to 5 of maize."""
    c = pd.read_csv(REFERENCE_DIR / "mandal_crops.csv", encoding="utf-8").drop(columns="lgd").sum(numeric_only=True) / 1e5
    assert 17 < c.cotton < 20 and 9 < c.paddy < 13 and 3.5 < c.maize < 6
    assert c.idxmax() == "cotton"
