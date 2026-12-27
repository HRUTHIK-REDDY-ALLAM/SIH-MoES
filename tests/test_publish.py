"""The published files: do they agree with each other, and with what the website and the README say about them?"""

import json
from datetime import date, timedelta

import numpy as np
import pytest


@pytest.fixture(scope="module")
def files(published):
    read = lambda name: json.loads((published / name).read_text(encoding="utf-8"), parse_constant=lambda c: pytest.fail(f"{c} in {name}"))  # noqa: E731
    return {n: read(f"{n}.json") for n in ("latest", "map", "search", "advice", "skill")} | {
        "mandal": [read(f"mandal/{p.name}") for p in sorted((published / "mandal").glob("*.json"))], "read": read}


def test_overview(files):
    a = files["latest"]
    assert a["issue"] == "2026-07-02" and a["season"] == "monsoon" and a["counts"] == {"mandals": 588, "villages": 12769}
    weeks = [(date.fromisoformat(w["start"]), date.fromisoformat(w["end"])) for w in a["weeks"]]
    assert weeks == [(date(2026, 7, 3) + timedelta(days=7 * k), date(2026, 7, 9) + timedelta(days=7 * k)) for k in range(4)]
    assert {s["id"] for s in a["sources"]} == {"observations", "gefs", "ecmwf"} and all(s["ok"] and s["date"] <= a["issue"] for s in a["sources"])
    assert set(a["layers"]) <= set(files["map"]["values"]) and a["layers"][0] == "onset"
    assert sum(a["onset"].values()) == 588


def test_every_planetary_driver_of_the_problem_statement_is_there(files):
    d = files["latest"]["drivers"]
    assert d["nino34"]["value"] and d["dmi"]["value"] and 1 <= d["mjo"]["phase"] <= 8 and d["region"]["llj"]
    why = files["latest"]["why"]
    assert set(why) == {"dry", "heavy", "onset"} and all(len(v) == 4 for e in why.values() for v in e.values())


def test_the_map_and_the_mandal_pages_say_the_same(files):
    m, order = files["map"], {lgd: j for j, lgd in enumerate(files["map"]["lgd"])}
    assert files["search"]["mandals"][5][0] == m["lgd"][5] == files["skill"]["lgd"][5]
    for x in files["mandal"]:
        j = order[x["lgd"]]
        for layer in ("dry", "heavy", "onset", "below"):
            assert [w[j] for w in m["values"][layer]] == x["here"]["p"][layer], (x["name"], layer)
        assert [w[j] for w in m["values"]["rain"]] == [w[1] for w in x["here"]["rain"]] and [w[j] for w in m["values"]["wet"]] == x["wet"]


def test_chances_are_possible(files):
    for x in files["mandal"]:
        for here in (x["here"], *x["villages"]):
            p = here["p"]
            assert all(v is None or 0 <= v <= 100 for e in (*p.values(), *here["usual"].values()) for v in e)
            if p["onset"][0] is not None:
                assert p["onset"] == sorted(p["onset"])                               # once arrived, always arrived
            assert all(lo <= mid <= hi for lo, mid, hi in here["rain"]) and here["longest"] == sorted(here["longest"]) and here["longest"][2] <= 28
            assert all(0 <= w <= 100 for w in here["water"])
        p = x["here"]["p"]
        assert all(a <= b for a, b in zip(p["long_dry"], p["dry"])) and all(a <= b for a, b in zip(p["very_heavy"], p["heavy"]))


def test_villages_have_their_own_numbers(files):
    """Village values follow the surrounding mandals, so they differ inside a mandal but never leave the range of the state."""
    x = [m for m in files["mandal"] if m["villages"]]
    different = np.mean([len({(tuple(v["p"]["dry"]), v["rain14"]) for v in m["villages"]}) > 1 for m in x])
    assert different > 0.9
    low, high = (f(m["here"]["p"]["dry"][0] for m in x) for f in (min, max))
    assert all(low <= v["p"]["dry"][0] <= high for m in x for v in m["villages"])


def test_the_recent_rain_is_the_record(files, obs):
    k = obs.index(date(2026, 7, 2))
    for x in files["mandal"][::40]:
        j = obs.column(x["lgd"])
        assert x["recent"]["start"] == "2026-05-04" and len(x["recent"]["mm"]) == 60
        assert np.allclose(x["recent"]["mm"], obs.rain[k - 59:k + 1, j], atol=0.051)
        assert x["here"]["rain14"] == pytest.approx(obs.rain[k - 13:k + 1, j].sum(), abs=0.51)


def test_the_break_of_july_2026_was_announced(files, obs):
    """The forecast of 2 July (made without knowing 2026) against the rain that followed."""
    from models.regime import StateNormals, observed_spells

    seven, usual = files["latest"]["regime"]["break_spell"]["7"]
    assert seven >= 60 and usual <= 40
    came = [b for b in observed_spells(obs, StateNormals(obs), 2026)["break"] if b["start"] > "2026-07-02"][0]
    assert (came["start"], came["end"], came["days"]) == ("2026-07-06", "2026-07-16", 11)


def test_the_arrival_counts_reached_mandals_as_reached(files):
    p, usual = files["latest"]["state"]["onset"]["p"], files["latest"]["state"]["onset"]["usual"]
    reached = sum(v is None for v in files["map"]["values"]["onset"][0]) / 588
    assert p == sorted(p) and usual == sorted(usual) and p[0] >= round(100 * reached) and usual[0] > 50


def test_a_past_day_is_complete(files, published):
    there, here = files["read"]("past/2026-06-11/latest.json"), files["latest"]
    assert there["issue"] == "2026-06-11" and set(there) == set(here) and "2026-06-11" in here["past"]
    assert len(list((published / "past" / "2026-06-11" / "mandal").glob("*.json"))) == 588
    assert not (published / "past" / "2026-06-11" / "issued").exists() and (published / "issued" / "2026-07-02.json").exists()


def test_season_replays_hold_the_verified_forecasts(files):
    """Unpack one season the way the website does and compare with the hindcast."""
    from data.paths import PROCESSED_DIR

    chars = files["advice"]["chars"]
    r = files["read"]("replay/2026.json")
    with np.load(PROCESSED_DIR / "hindcast.npz") as h:
        rows = [i for i, d in enumerate(h["issues"]) if d.startswith("2026")]
        assert r["issues"] == h["issues"][rows].tolist()
        for layer in ("dry", "heavy", "below", "onset"):
            for a, i in enumerate(rows):
                for w in range(4):
                    shown = np.array([255 if c == "_" else 2 * chars.index(c) for c in r["p"][layer][a][w]])
                    real = h[f"p_{layer}"][i, w].astype(int)
                    assert (np.abs(shown - real)[real != 255] <= 1).all() and ((shown == 255) == (real == 255)).all()
                    seen = np.array([-1 if c == "_" else chars.index(c) >> w & 1 for c in r["seen"][layer][a]])
                    assert (seen == h[f"y_{layer}"][i, w])[seen >= 0].all()


def test_pages_stay_small_on_a_phone(files, published):
    import gzip

    sizes = {p.name: len(gzip.compress(p.read_bytes())) for p in [published / f"{n}.json" for n in ("latest", "map", "advice", "search")]}
    assert max(sizes.values()) < 160_000, sizes
    assert np.quantile([len(gzip.compress(p.read_bytes())) for p in list((published / "mandal").glob("*.json"))[::20]], 0.9) < 12_000


def test_the_dry_season_has_its_own_overview(obs, clim, tmp_path):
    """December: no monsoon layers, no advice to sow. The chances here are simply the usual ones, to test the publishing."""
    from backend import publish
    from data import drivers
    from impact import advisory_engine as ae, water_balance as wb
    from models import statistical as st
    from models.finalise import DRY, KEEP_Q
    from models.forecast import Forecast, onset_status

    issue = date(2026, 12, 20)
    c = st.climatology_for(clim, issue, exclude=2026)
    events = [k for k in ("dry", "long_dry", "heavy", "very_heavy", "below", "above") if k in c]
    q = c["quantiles"][:, KEEP_Q]
    f = Forecast(issue=issue, season=DRY, runs={}, p={k: c[k] for k in events}, usual={k: c[k] for k in events}, rain=q, rain_usual=q,
                 longest=c["longest"], longest_usual=c["longest"], rain14=np.zeros(588), topsoil={}, root_zone={s: np.full(588, 0.2) for s in wb.SOILS},
                 onset=onset_status(obs, clim, issue), drivers=drivers.known_at(issue), sources=[])
    a = publish.publish_live(f, obs, clim, tmp_path)
    assert a["season"] == "dry_season" and a["layers"] == ["wet", "rain", "heavy", "dry"] and a["regime"] is None and a["why"] == {}
    assert a["last_season"]["finished"] and a["last_season"]["year"] == 2026 and a["last_season"]["mandals_deficient"] > 100
    assert "06-01" < a["usual_onset"][5:] < "06-30" and a["usual_onset"].startswith("2027")
    m = json.loads((tmp_path / "mandal" / "5226.json").read_text(encoding="utf-8"))
    assert "survival" not in m["here"] and ae.RULES[publish.CHARS.index(m["here"]["main"][0])] == "off_season"
