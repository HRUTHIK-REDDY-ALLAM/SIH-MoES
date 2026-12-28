"""
Varsha: issue dates of the last monsoon, rebuilt exactly as they would have been published.

Everything comes from the out-of-sample hindcast (data/processed/hindcast.npz): the season shown was
never used to train the trees, the rain maps or the blend. The dates follow a fixed rule, the first
forecast on or after 10 June, 1 July, 5 August and 10 September, and not how well a forecast did.

    python -m models.past       after training: explain those forecasts with trees that never saw the season
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from functools import lru_cache

import numpy as np

from data import drivers, observations
from data.fetchers import s2s_ensembles as s2s
from data.observations import Observations, mandals
from data.paths import MODEL_DIR, PROCESSED_DIR
from impact import sowing, water_balance as wb
from models import statistical as st
from models.climatology import Climatology
from models.finalise import EVENTS, KEEP_Q, MONSOON
from models.forecast import Forecast, onset_status
from models.regime import SPELLS, RegimeHMM, StateNormals, daily_flags, observed_spells, usual_outlook

STAGES = ((6, 10), (7, 1), (8, 5), (9, 10))
EXPLAINED = ("dry", "heavy", "onset")
WHY = PROCESSED_DIR / "past_why.npz"


@lru_cache(maxsize=1)
def _hindcast() -> dict[str, np.ndarray]:
    with np.load(PROCESSED_DIR / "hindcast.npz") as z:
        return {k: z[k] for k in z.files}


def dates() -> list[date]:
    issues = [date.fromisoformat(s) for s in _hindcast()["issues"]]
    year = issues[-1].year
    return [next(d for d in issues if d >= date(year, m, k)) for m, k in STAGES]


def _share(a: np.ndarray) -> np.ndarray:
    return np.where(a == 255, np.nan, a / 100.0)


def make(issue: date, obs: Observations, clim: Climatology) -> Forecast:
    """The forecast of a past date. Needs no download."""
    h = _hindcast()
    n = h["issues"].tolist().index(issue.isoformat())
    i, known, normals = obs.index(issue), obs.until(issue), StateNormals(obs)
    c = st.climatology_for(clim, issue, exclude=issue.year)
    p = {k: _share(h[f"p_{k}"][n]) for k in EVENTS if k in c and (h[f"p_{k}"][n] != 255).any()}

    usual = usual_outlook(daily_flags(obs, normals), obs, issue, exclude=issue.year)
    hmm = json.loads((MODEL_DIR / "regime_hmm.json").read_text())
    spells = observed_spells(known, normals, issue.year)
    regime = {"dates": [(issue + timedelta(days=k + 1)).isoformat() for k in range(28)],
              "p_active": _share(h["regime_active"][n]), "p_break": _share(h["regime_break"][n]),
              "usual_active": usual["active"], "usual_break": usual["breaks"],
              "p_break_spell": dict(zip(SPELLS, _share(h["regime_spell"][n]))), "usual_break_spell": dict(zip(SPELLS, usual["spell"])),
              "observed": {k: spells[k] for k in ("active", "break")}, "typical_days": hmm["typical_days"]}

    soils = wb.crop_params()["soils"]
    eto = wb.usual_eto(issue - timedelta(days=119), 120, mandals().lat.to_numpy())
    sow = sowing.in_season(issue)
    with np.load(WHY) as z:
        runs = json.loads(str(z["runs"]))[issue.isoformat()]
        why = {k: {g: z[f"{issue.isoformat()}|{k}|{g}"] for g in st.GROUPS if f"{issue.isoformat()}|{k}|{g}" in z.files} for k in EXPLAINED if k in p}
    return Forecast(
        issue=issue, season=MONSOON, runs={m: date.fromisoformat(d) for m, d in runs.items()}, p=p, usual={k: c[k] for k in p},
        rain=h["q"][n].astype(float), rain_usual=c["quantiles"][:, KEEP_Q], longest=h["longest"][n].astype(float), longest_usual=c["longest"],
        rain14=sowing.sowing_rain(obs, issue), topsoil={s: sowing.topsoil(obs, issue, s) for s in soils},
        root_zone={s: wb.soil_moisture(obs.rain[i - 119:i + 1], eto, v["fc"], v["wp"], depth_m=0.9, kc=0.8) for s, v in soils.items()},
        onset=onset_status(obs, clim, issue), survival=_share(h["survival"][n]) if sow else None,
        survival_usual=_share(h["survival_usual"][n]) if sow else None, regime=regime,
        break_now=RegimeHMM.from_dict(hmm).break_probability(obs.rain[i - 59:i + 1]), why=why, drivers=drivers.known_at(issue),
        sources=[{"id": "observations", "name": "Mandal rainfall", "date": issue.isoformat(), "ok": True},
                 *({"id": m, "name": s2s.STORES[m]["name"], "date": d, "ok": True} for m, d in runs.items())])


def explain() -> None:
    """Fit the trees once more without the shown season and keep what moved the forecasts of the shown dates."""
    from concurrent.futures import ThreadPoolExecutor

    from data.paths import cache_dir
    from models.train import ECMWF_AGE, TRAIN_FROM, archived

    obs = observations.load(include_recent=False)
    clim, days = Climatology(obs), dates()
    with np.load(cache_dir("train") / "stat_table.npz") as z:
        X, years = z["X"], z["years"]
        table = {k: (z[f"y_{k}"], z[f"b_{k}"]) for k in EXPLAINED}
    blocks = {d: st.feature_block(obs, clim, d) for d in days}

    def one(event: str) -> dict[str, np.ndarray]:
        y, b = table[event]
        ok = np.isfinite(y) & ((years != days[0].year) & (years >= TRAIN_FROM.get(event, 0)))[:, None, None]
        booster = st.fit(event, X[ok], y[ok], b[ok], threads=4)
        out = {}
        for d in days:
            if event in st.climatology_for(clim, d, exclude=d.year):
                out |= {f"{d.isoformat()}|{event}|{g}": v.astype(np.float32) for g, v in st.contributions(booster, blocks[d]).items()}
        return out

    with ThreadPoolExecutor(3) as pool:
        parts = list(pool.map(one, EXPLAINED))
    runs = {d.isoformat(): {"gefs": d.isoformat()} for d in days}
    for d in days:
        old = [r for r in archived("ecmwf") if ECMWF_AGE[0] <= (d - r).days <= ECMWF_AGE[1]]
        if old:
            runs[d.isoformat()]["ecmwf"] = old[-1].isoformat()
    np.savez_compressed(WHY, runs=json.dumps(runs), **{k: np.round(v, 2) for part in parts for k, v in part.items()})
    print("explained", ", ".join(runs), f"-> {WHY.name}, {WHY.stat().st_size // 1024} KB")


if __name__ == "__main__":
    explain()
