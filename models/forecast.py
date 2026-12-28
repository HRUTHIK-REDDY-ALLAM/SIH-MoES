"""
Varsha: the live forecast. Same steps, same code and same weights as the
verified hindcasts, applied to today's observations and newest ensemble runs.

`make()` returns a Forecast with everything the website, the advisories and the
messages need. Nothing here falls back to invented values: if an input is
missing the blend uses the variant trained without it, and `sources` says so.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np

from data import drivers, observations
from data.fetchers import s2s_ensembles as s2s
from data.observations import Observations, mandals
from data.paths import MODEL_DIR
from impact import sowing, water_balance as wb
from models import blend, dynamical, events as ev, statistical as st
from models.climatology import Climatology
from models.finalise import BORROW, EVENTS, KEEP_Q, MONSOON, SURVIVAL, best_variant, borrow_shift, season_of
from models.regime import SPELLS, RegimeHMM, StateNormals, calibrate, daily_flags, ensemble_outlook, observed_spells, usual_outlook

log = logging.getLogger("varsha.forecast")
MIN_AGE = {"gefs": 0, "ecmwf": 6}                  # days between model run and issue date, as in training
MAX_AGE = {"gefs": 3, "ecmwf": 11}                 # (the open ECMWF feed runs about six days behind)


@dataclass
class Forecast:
    issue: date
    season: str
    runs: dict[str, date]                          # ensemble runs used
    p: dict[str, np.ndarray]                       # event -> [week, mandal] probability
    usual: dict[str, np.ndarray]                   # event -> [week, mandal] climatological chance
    rain: np.ndarray                               # [week, P10 P50 P90, mandal] mm
    rain_usual: np.ndarray                         # [week, P10 P50 P90, mandal] mm
    longest: np.ndarray                            # [P10 P50 P90, mandal] days
    longest_usual: np.ndarray
    rain14: np.ndarray                             # [mandal] mm in the last 14 days
    topsoil: dict[str, np.ndarray]                 # soil type -> [mandal] share of capacity
    root_zone: dict[str, np.ndarray]
    onset: dict[str, np.ndarray]                   # status, first, sustained (day numbers since 15 May)
    survival: np.ndarray | None = None             # [crop x soil, mandal]
    survival_usual: np.ndarray | None = None
    regime: dict | None = None
    break_now: np.ndarray | None = None            # [mandal] chance that a break is under way
    why: dict[str, dict[str, np.ndarray]] = field(default_factory=dict)      # event -> driver group -> [week, mandal] log-odds
    drivers: dict = field(default_factory=dict)
    sources: list[dict] = field(default_factory=list)


ONSET_STATUS = ("before_season", "waiting", "arrived", "failed", "established")


def onset_status(obs: Observations, clim: Climatology, issue: date) -> dict[str, np.ndarray]:
    """
    Where each mandal stands on the issue date, from observed rain only.

    before_season  before 15 May                 waiting      no onset wet spell yet
    arrived        first wet spell came, less than 30 days ago, rains have held so far
    failed         a dry stretch followed the first wet spell and no lasting one has come since
    established    a wet spell came and the rains held for 30 days
    `first` and `lasting` are days after 15 May, -1 when not reached.
    """
    a, b = ev.onset_search(issue.year)
    M = len(obs.lgd)
    first, lasting = np.full(M, -1), np.full(M, -1)
    if issue < a:
        return {"status": np.zeros(M, int), "first": first, "lasting": lasting}
    i = obs.index(a)
    n_search = (b - a).days + 1
    r = obs.rain[i:min(obs.index(issue) + 1, i + n_search + 45)]
    start = ev.wet_spell_starts(r, clim.threshold)
    start[n_search:] = False
    fails = ev.rains_fail_after(r)
    first = np.where(start.any(axis=0), start.argmax(axis=0), -1)
    good = start & ~fails
    lasting = np.where(good.any(axis=0), good.argmax(axis=0), -1)
    age = len(r) - 1 - lasting
    status = np.where(first < 0, 1, np.where(lasting < 0, 3, np.where(age >= ev.FALSE_WINDOW, 4, 2)))
    return {"status": status, "first": first, "lasting": lasting}


def _run(model: str, issue: date) -> tuple[date, np.ndarray] | None:
    """Newest complete run that is young enough, as gauge-scale member paths from issue + 1 on."""
    ens = s2s.load_latest(model, on_or_before=issue - timedelta(days=MIN_AGE[model]), max_age_days=MAX_AGE[model] - MIN_AGE[model] + 1)
    age = (issue - ens.init).days
    if age > MAX_AGE[model]:
        raise RuntimeError(f"newest run is {age} days old")
    paths = dynamical.member_paths(model, ens.init, dynamical.QuantileMap.load(model))[age:]
    if len(paths) < 7 * ev.WEEKS:
        raise RuntimeError(f"run of {ens.init} covers only {len(paths)} days")
    return ens.init, paths


def _boosters() -> dict:
    import lightgbm as lgb

    return {k: lgb.Booster(model_file=str(MODEL_DIR / f"{k}.lgb.txt")) for k in st.EVENTS}


def make(issue: date | None = None, obs: Observations | None = None, clim: Climatology | None = None) -> Forecast:
    obs = obs or observations.load()
    issue = issue or obs.last_day
    clim = clim or Climatology(obs)
    season = season_of(issue)
    weights = json.loads((MODEL_DIR / "blend.json").read_text())
    M = len(obs.lgd)

    sources = [{"id": "observations", "name": "Mandal rainfall", "date": issue.isoformat(), "ok": True}]
    paths, runs = {}, {}
    for model in ("gefs", "ecmwf"):
        try:
            runs[model], paths[model] = _run(model, issue)
            sources.append({"id": model, "name": s2s.STORES[model]["name"], "date": runs[model].isoformat(), "ok": True})
        except Exception as e:  # noqa: BLE001  a missing model is reported and the blend trained without it is used
            log.warning("%s not used: %r", model, e)
            sources.append({"id": model, "name": s2s.STORES[model]["name"], "date": None, "ok": False, "note": str(e)[:160]})

    c = st.climatology_for(clim, issue, exclude=issue.year)
    terciles = c["quantiles"][:, [3, 5]]
    waiting = st.onset_waiting(obs, clim, issue)
    feats = {m: dynamical.features(p, obs, issue, clim.threshold, terciles, waiting) for m, p in paths.items()}

    ml, why = {}, {}
    if season == MONSOON and st.in_season(issue):
        X = st.feature_block(obs, clim, issue)
        for k, booster in _boosters().items():
            if k in c:
                ml[k] = st.predict(booster, X, st.logit(c[k]))
                if k in ("dry", "heavy", "onset"):
                    why[k] = st.contributions(booster, X)
        for rare, parent in BORROW.items():
            ml[rare] = borrow_shift(c[rare], c[parent], ml[parent])
    elif season == MONSOON:                                         # first and last days of the season: no opinion
        ml = {k: c[k] for k in EVENTS if k in c}

    have = set(paths) | ({"ml"} if season == MONSOON else set())
    use = best_variant(season, have)
    if not use:
        raise RuntimeError("no ensemble run is available, so there is no forecast today")
    tag = f"{season}:{'+'.join(use)}"
    p: dict[str, np.ndarray] = {}
    for k in EVENTS:
        if k not in c:
            continue
        parts = {"ml": ml.get(k), **{m: f.get(k) for m, f in feats.items()}}
        p[k] = np.empty((ev.WEEKS, M), np.float32)
        for w in range(ev.WEEKS):
            b = weights["events"].get(tag, {}).get(k, {}).get(str(w + 1))
            if b is None:
                p[k][w] = c[k][w]
            else:
                p[k][w] = blend.apply(np.array(b), *blend.design(c[k][w], {s: parts[s][w] for s in use}, use))
    p["very_heavy"] = np.minimum(p["very_heavy"], p["heavy"])
    p["long_dry"] = np.minimum(p["long_dry"], p["dry"])
    if "onset" in p:
        p["onset"] = np.where(waiting, np.maximum.accumulate(p["onset"], axis=0), np.nan)

    ens = tuple(s for s in use if s != "ml")
    q = np.stack([blend.apply_quantile_weights(c["quantiles"][w], {s: feats[s]["quantiles"][w] for s in ens},
                                               weights["quantiles"].get(tag, {}).get(str(w + 1), {})) for w in range(ev.WEEKS)])
    longest = blend.apply_quantile_weights(c["longest"], {s: feats[s]["longest"] for s in ens},
                                           weights["longest"].get(tag, {}))

    normals, known = StateNormals(obs), obs.until(issue)
    raw = ensemble_outlook([paths[m] for m in ens], known, normals, issue) if ens else None
    regime, break_now = None, None
    if raw is not None:
        usual = usual_outlook(daily_flags(obs, normals), obs, issue, exclude=issue.year)
        o = calibrate(raw, usual, weights["regime"])
        regime = {"dates": [(issue + timedelta(days=k + 1)).isoformat() for k in range(28)],
                  "p_active": o["active"], "p_break": o["breaks"], "usual_active": usual["active"], "usual_break": usual["breaks"],
                  "p_break_spell": dict(zip(SPELLS, o["spell"])), "usual_break_spell": dict(zip(SPELLS, usual["spell"]))}
    i = obs.index(issue)
    if date(issue.year, 6, 5) <= issue <= date(issue.year, 9, 30):
        hmm = json.loads((MODEL_DIR / "regime_hmm.json").read_text())
        break_now = RegimeHMM.from_dict(hmm).break_probability(obs.rain[i - 59:i + 1])
        spells = observed_spells(known, normals, issue.year)
        regime = {**(regime or {}), "observed": {k: spells[k] for k in ("active", "break")}, "typical_days": hmm["typical_days"]}

    lat = mandals().lat.to_numpy()
    soils = wb.crop_params()["soils"]
    eto = wb.usual_eto(issue - timedelta(days=119), 120, lat)
    root = {s: wb.soil_moisture(obs.rain[i - 119:i + 1], eto, v["fc"], v["wp"], depth_m=0.9, kc=0.8) for s, v in soils.items()}

    out = Forecast(
        issue=issue, season=season, runs=runs, p=p, usual={k: c[k] for k in p}, rain=q[:, KEEP_Q],
        rain_usual=c["quantiles"][:, KEEP_Q], longest=longest, longest_usual=c["longest"],
        rain14=sowing.sowing_rain(obs, issue), topsoil={s: sowing.topsoil(obs, issue, s) for s in soils}, root_zone=root,
        onset=onset_status(obs, clim, issue), regime=regime, break_now=break_now, why=why,
        drivers=drivers.known_at(issue), sources=sources)
    if sowing.in_season(issue):
        out.survival = out.survival_usual = sowing.survival_usual(obs, issue, exclude=issue.year)
        su = next((v for v in SURVIVAL if set(v) <= set(ens)), None)
        if su:                                                      # without any ensemble run it stays at the usual value
            T = {m: sowing.survival_share(paths[m], obs, issue) for m in su}
            b = np.array(weights["survival"]["+".join(su)])
            out.survival = blend.apply(b, *blend.design(out.survival_usual, T, su))
    return out


# --- Villages ----------------------------------------------------------------------------

PANCHAYAT_KM, NEIGHBOURS = 8.0, 6


def panchayat_weights(lat: np.ndarray, lon: np.ndarray, own: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Village values are a distance-weighted mean of the surrounding mandal values (Gaussian, 8 km).
    scripts/check_villages.py shows on independent gauges that this beats using the mandal value.

    own  column of the village's own mandal, always included
    Returns (columns [village, k], weights [village, k]).
    """
    m = mandals()
    k0 = np.cos(np.radians(m.lat.mean())) * 111.32
    d = np.hypot((lon[:, None] - m.lon.to_numpy()[None]) * k0, (lat[:, None] - m.lat.to_numpy()[None]) * 110.57)
    # Distances beyond the nearest mandal centre decide the weights, so remote villages still get some.
    near = d.min(axis=1, keepdims=True)
    w = np.exp(-0.5 * ((d - near) * (d + near)) / PANCHAYAT_KM ** 2)
    rows = np.arange(len(lat))
    w[rows, own] = np.maximum(w[rows, own], 0.2)
    cols = np.argpartition(-w, NEIGHBOURS, axis=1)[:, :NEIGHBOURS]
    ww = np.take_along_axis(w, cols, axis=1)
    return cols, ww / ww.sum(axis=1, keepdims=True)


def at_villages(values: np.ndarray, cols: np.ndarray, w: np.ndarray, probability: bool = True) -> np.ndarray:
    """[..., mandal] -> [..., village]; probabilities are averaged in log-odds, rain amounts directly."""
    if not probability:
        return (values[..., cols] * w).sum(axis=-1)
    z = blend.logit(values)[..., cols]
    ok = np.isfinite(z)
    ww = np.where(ok, w, 0)
    z = np.where(ok, z, 0)
    with np.errstate(invalid="ignore", divide="ignore"):
        return 1 / (1 + np.exp(-(z * ww).sum(axis=-1) / ww.sum(axis=-1)))

