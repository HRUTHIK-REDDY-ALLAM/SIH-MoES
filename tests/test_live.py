"""pytest -m network: today's forecast from today's data, and the committed data against the official sources."""

import json
from datetime import date

import numpy as np
import pytest

pytestmark = pytest.mark.network


@pytest.fixture(scope="module")
def today(tmp_path_factory):
    """The complete daily run, from the downloads to the published files."""
    from backend import daily

    out = tmp_path_factory.mktemp("today")
    status = daily.run(out=out)
    return status, {n: json.loads((out / f"{n}.json").read_text(encoding="utf-8")) for n in ("latest", "map", "mandal/5226")}


def test_the_daily_run_works_today(today):
    from backend import daily

    status, files = today
    assert status["ok"] and all(s["ok"] for s in status["steps"]), status
    assert files["latest"]["issue"] == status["issue"] == files["mandal/5226"]["issue"]
    # The date of a forecast is the last day with measured rain; IMD posts a day's grid by the evening, sometimes later.
    assert 0 <= (daily.today() - date.fromisoformat(status["issue"])).days <= 3
    assert files["latest"]["counts"] == {"mandals": 588, "villages": 12769} and len(files["map"]["lgd"]) == 588


def test_every_input_is_recent(today):
    _, files = today
    issue = date.fromisoformat(files["latest"]["issue"])
    old = lambda d: (issue - date.fromisoformat(d)).days  # noqa: E731
    age = {s["id"]: old(s["date"]) for s in files["latest"]["sources"]}
    assert age["observations"] <= 5 and age["gefs"] <= 3 and age["ecmwf"] <= 11, age
    d = files["latest"]["drivers"]
    assert old(d["nino34"]["date"]) <= 21 and old(d["mjo"]["date"]) <= 21 and old(d["region"]["date"]) <= 7, d


@pytest.mark.parametrize("down", [{"ecmwf"}, {"gefs"}, {"gefs", "ecmwf"}])
def test_forecast_models_can_be_down(today, down, monkeypatch, tmp_path):
    """A monsoon forecast without one or both weather models, and without winds and moisture, still answers every question."""
    from backend import publish
    from data import drivers, observations
    from models import forecast
    from models.climatology import Climatology

    fetch, known = forecast._run, drivers.known_at

    def run(model, issue):
        if model in down:
            raise RuntimeError("HTTP 503")
        return fetch(model, issue)
    monkeypatch.setattr(forecast, "_run", run)
    monkeypatch.setattr(drivers, "known_at", lambda day: known(day) | {"region_date": None} | {c + x: np.nan for c in drivers.REGION for x in ("", "_trend")})
    obs, issue = observations.load(), date(2026, 7, 2)
    clim = Climatology(obs)
    a = publish.publish_live(forecast.make(issue, obs.until(issue), clim), obs, clim, tmp_path)
    assert {s["id"] for s in a["sources"] if not s["ok"]} == down and a["drivers"]["region"] is None
    assert set(a["why"]["dry"]) == {"ENSO", "IOD", "MJO", "Recent local rain", "Season and place"}
    m = json.loads((tmp_path / "mandal" / "5226.json").read_text(encoding="utf-8"))
    assert all(0 <= v <= 100 for v in m["here"]["survival"]) and m["here"]["p"]["dry"][0] is not None and len(m["villages"]) > 5


def test_mjo_phase_is_the_bureaus_own(today):
    """We compute the phase from RMM1 and RMM2; the Bureau of Meteorology prints it in the same file."""
    from data import drivers

    rows = [ln.split() for ln in drivers._text(drivers.RMM_URL).splitlines()[2:]]
    x = np.array([[float(v) for v in r[3:6]] for r in rows if len(r) >= 6 and abs(float(r[3])) < 20])
    clear = np.hypot(x[:, 0], x[:, 1]) > 0.05                           # next to the centre, rounding decides the phase
    assert len(x) > 15_000 and (drivers.mjo_phase(x[:, 0], x[:, 1]) == x[:, 2])[clear].mean() > 0.999


@pytest.mark.parametrize("name", ["gauges", "old_gauges", "imd", "ocean", "dipole", "villages", "crops", "forecast"])
def test_committed_data_is_the_official_data(name, capsys):
    from scripts.prove_data import CHECKS

    r = CHECKS[name](np.random.default_rng())
    with capsys.disabled():
        print(f"\n  {r.same:,} of {r.compared:,} agree: {r.what}", end="")
    assert r.ok, r
