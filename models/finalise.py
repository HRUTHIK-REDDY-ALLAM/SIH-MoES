"""
Varsha: last training step. Fit the blend, verify it, write what the live
system needs. Every number in the skill report comes from here.

Outputs
  artifacts/models/blend.json            blend and quantile weights (all seasons)
  artifacts/models/quantile_maps.npz     model-to-gauge rain maps
  artifacts/models/regime_hmm.json       active/break hidden Markov model
  artifacts/models/skill_report.json     verification on seasons the model never saw
  data/processed/hindcast.npz            the out-of-sample forecasts, for season replay
"""

from __future__ import annotations

import json
import warnings
from datetime import date, timedelta

import numpy as np

from data.observations import mandals
from data.paths import MODEL_DIR, PROCESSED_DIR, cache_dir
from impact import sowing, water_balance as wb
from models import blend, dynamical, events as ev, statistical as st, verify
from models.climatology import QUANTILES, SPELL_LEVELS
from models.regime import SPELLS, RegimeHMM, StateNormals, daily_flags, seen_outlook, usual_outlook

EVENTS = ("dry", "long_dry", "heavy", "very_heavy", "below", "above", "onset")
BORROW = {"very_heavy": "heavy", "long_dry": "dry"}    # too rare for trees of their own: reuse the shift of the parent event
MONSOON, DRY = "monsoon", "dry_season"
VARIANTS = {MONSOON: [("ml", "gefs", "ecmwf"), ("ml", "gefs"), ("ml", "ecmwf"), ("ml",)],
            DRY: [("gefs", "ecmwf"), ("gefs",), ("ecmwf",)]}
KEEP_Q = [1, 4, 7]                                    # P10, P50, P90
SURVIVAL = [("gefs", "ecmwf"), ("gefs",), ("ecmwf",)]


def season_of(d: date) -> str:
    return MONSOON if 5 <= d.month <= 10 else DRY


def best_variant(season: str, have: set[str]) -> tuple[str, ...]:
    return next((v for v in VARIANTS[season] if set(v) <= have), ())


def borrow_shift(clim_rare, clim_parent, ml_parent):
    """Move the rare event's climatological log-odds as far as the trees moved its parent event."""
    L = blend.logit(clim_rare, 1e-4) + blend.logit(ml_parent) - blend.logit(clim_parent)
    return (1 / (1 + np.exp(-L))).astype(np.float32)


def assemble():
    from models.train import context

    obs, clim, run = context()
    g, e = (np.load(cache_dir("train") / f"features_{m}.npz") for m in ("gefs", "ecmwf"))
    issues = [date.fromisoformat(s) for s in g["issues"]]
    e_at = {s: i for i, s in enumerate(e["issues"])}
    n, M = len(issues), len(obs.lgd)
    nan = lambda *s: np.full((n, ev.WEEKS, *s), np.nan, np.float32)  # noqa: E731
    D = {"issues": issues, "clim": {k: nan(M) for k in EVENTS}, "y": {k: nan(M) for k in EVENTS},
         "ml": {k: nan(M) for k in EVENTS}, "gefs": {k: g[k] for k in EVENTS},
         "ecmwf": {k: nan(M) for k in EVENTS}, "q_clim": nan(len(QUANTILES), M),
         "q_gefs": g["quantiles"], "q_ecmwf": nan(len(QUANTILES), M), "total": nan(M),
         "l_clim": np.full((n, 3, M), np.nan, np.float32), "l_gefs": g["longest"],
         "l_ecmwf": np.full((n, 3, M), np.nan, np.float32), "longest": np.full((n, M), np.nan, np.float32),
         "regime": {k: np.stack([g[k], np.stack([e[k][e_at[s]] if s in e_at else np.full(g[k].shape[1], np.nan, np.float32)
                                                 for s in g["issues"]])]) for k in ("active", "breaks", "spell")}}
    E = {k: e[k] for k in (*EVENTS, "quantiles", "longest")}
    ml = {}
    for k in st.EVENTS:
        f = np.load(cache_dir("train") / f"ml_{k}.npz")
        ml[k] = (dict(zip(f["issues"].tolist(), range(len(f["issues"])))), f["full"])
    for i, d in enumerate(issues):
        s = d.isoformat()
        c = st.climatology_for(clim, d, exclude=d.year)
        lab = st.labels(obs, clim, d, run, c["quantiles"][:, [3, 5]])
        D["q_clim"][i], D["l_clim"][i] = c["quantiles"], c["longest"]
        for k in EVENTS:
            if k in c:
                D["clim"][k][i] = c[k]
            if lab is not None and k in lab:
                D["y"][k][i] = np.where(lab["onset_valid"], lab[k], np.nan) if k == "onset" else lab[k]
            if s in e_at:
                D["ecmwf"][k][i] = E[k][e_at[s]]
            if k in ml and s in ml[k][0]:
                D["ml"][k][i] = ml[k][1][ml[k][0][s]]
        if s in e_at:
            D["q_ecmwf"][i], D["l_ecmwf"][i] = E["quantiles"][e_at[s]], E["longest"][e_at[s]]
        if lab is not None:
            D["total"][i], D["longest"][i] = lab["total"], lab["longest"]
    D["survival"] = survival_table(obs, issues, g, e, e_at)
    for rare, parent in BORROW.items():
        D["ml"][rare] = borrow_shift(D["clim"][rare], D["clim"][parent], D["ml"][parent])
    for k in EVENTS:                                              # outside the trees' season: no opinion
        D["ml"][k] = np.where(np.isfinite(D["ml"][k]), D["ml"][k], D["clim"][k])
    return obs, clim, D


def survival_table(obs, issues, g, e, e_at) -> dict:
    """If a crop were sown on the issue date: usual, forecast and real survival, [issue, crop x soil, mandal]."""
    shape = (len(issues), len(sowing.COMBOS), len(obs.lgd))
    out = {k: np.full(shape, np.nan, np.float32) for k in ("clim", "ecmwf", "y")}
    out["gefs"], eg = g["survival"], e["survival"]
    out["rain14"] = np.full((shape[0], shape[2]), np.nan, np.float32)
    for i, d in enumerate(issues):
        if not sowing.in_season(d):
            continue
        out["clim"][i] = sowing.survival_usual(obs, d, exclude=d.year)
        out["rain14"][i] = sowing.sowing_rain(obs, d)
        seen = sowing.survival_seen(obs, d)
        if seen is not None:
            out["y"][i] = seen
        if d.isoformat() in e_at:
            out["ecmwf"][i] = eg[e_at[d.isoformat()]]
    return out


def _fit_survival(T, use, rows):
    """One set of weights for all crops and soils: the uncertainty is in the rain, not in the plant."""
    y, c = T["y"][rows][:, :, ::4], T["clim"][rows][:, :, ::4]
    parts = {s: T[s][rows][:, :, ::4] for s in use}
    ok = np.isfinite(y) & np.isfinite(c)
    for s in use:
        ok &= np.isfinite(parts[s])
    if ok.sum() < 1500:
        return None
    offset, X = blend.design(c[ok], {s: parts[s][ok] for s in use}, use)
    return blend.fit(offset, X, y[ok].astype(np.float64), use, int(ok.any(axis=(1, 2)).sum()) * blend.CASES_PER_ISSUE)


def blend_survival(T, years) -> tuple[np.ndarray, dict]:
    has = {s: np.isfinite(T[s][:, 0, 0]) for s in ("gefs", "ecmwf")}
    P, weights = np.full(T["y"].shape, np.nan, np.float32), {}
    for use in SURVIVAL:
        pool = np.logical_and.reduce([has[s] for s in use])
        b = _fit_survival(T, use, np.flatnonzero(pool))
        if b is not None:
            weights["+".join(use)] = np.round(b, 4).tolist()
        here = pool & (has["ecmwf"] == ("ecmwf" in use)) & (has["gefs"] == ("gefs" in use))
        for y in np.unique(years[here]):
            test = np.flatnonzero(here & (years == y))
            b = _fit_survival(T, use, np.flatnonzero(pool & (years != y)))
            if b is not None:
                P[test] = blend.apply(b, *blend.design(T["clim"][test], {s: T[s][test] for s in use}, use))
    return P, weights


FIRST_RAIN_MM = 25.0


def sowing_skill(T, P, issues) -> dict:
    """
    Is the survival chance right, and does waiting for a good one save seed?

    Decision test on each mandal's own main soil, every season on its own. Each rule sows on the first forecast
    day inside the crop's window that meets it:
      first_rain  25 mm in the last 14 days: sowing on the first showers
      rain_rule   the recommended 55 mm (light soil) or 70 mm (heavy soil) in the last 14 days
      varsha      the recommended rain and a survival chance of at least SOW_AT; if that never comes,
                  the last day in the window with enough rain
    """
    heavy = mandals().soil.to_numpy() == "heavy"
    years = np.array([d.year for d in issues])
    ok = np.isfinite(T["y"]) & np.isfinite(P)
    y, p, c = T["y"][ok], P[ok], T["clim"][ok]
    out: dict = {"sow_at": sowing.SOW_AT, "first_rain_mm": FIRST_RAIN_MM,
                 "chance": {"base_rate": round(float(y.mean()), 3), "bss": round(verify.bss(p, y, c), 3), "auc": round(verify.auc(p, y), 3),
                            "auc_climatology": round(verify.auc(c, y), 3), "reliability": verify.reliability(p, y)}}
    soils = wb.crop_params()["soils"]
    tally: dict = {}

    def add(key, rule, n, failed, days):
        t = tally.setdefault(key, {}).setdefault(rule, np.zeros(3))
        t += (n, failed, days)

    for crop in wb.RAINFED:
        for yr in np.unique(years):
            first, last = wb.sowing_window(crop, int(yr))
            rows = [i for i, d in enumerate(issues) if first <= d <= last and np.isfinite(P[i, 0, 0]) and np.isfinite(T["y"][i, 0, 0])]
            if len(rows) < 4:
                continue
            day = np.array([(issues[i] - first).days for i in rows])
            for soil, cols in (("light", np.flatnonzero(~heavy)), ("heavy", np.flatnonzero(heavy))):
                j = sowing.COMBOS.index((crop, soil))
                rain, alive = T["rain14"][rows][:, cols], T["y"][rows][:, j][:, cols]
                wet = rain >= soils[soil]["sowing_rain_mm"]
                latest = np.where(wet.any(axis=0), len(rows) - 1 - wet[::-1].argmax(axis=0), -1)
                good = wet & (P[rows][:, j][:, cols] >= sowing.SOW_AT)
                for rule, flag, otherwise in (("first_rain", rain >= FIRST_RAIN_MM, -1), ("rain_rule", wet, -1), ("varsha", good, latest)):
                    pick = np.where(flag.any(axis=0), flag.argmax(axis=0), otherwise)
                    k = np.flatnonzero(pick >= 0)
                    for key in ("overall", f"crop:{crop}", f"season:{yr}"):
                        add(key, rule, len(k), float((alive[pick[k], k] < 0.5).sum()), float(day[pick[k]].sum()))
    out["rules"] = {key: {r: {"sowings": int(v[0]), "failed_share": round(float(v[1] / max(v[0], 1)), 3),
                              "mean_day_in_window": round(float(v[2] / max(v[0], 1)), 1)} for r, v in t.items()} for key, t in tally.items()}
    return out


def _fit_one(D, k, w, use, rows):
    """Blend weights from the given issue dates; every 4th mandal, because neighbours say the same thing."""
    clim = D["clim"][k][rows, w][:, ::4]
    y = D["y"][k][rows, w][:, ::4]
    parts = {s: D[s][k][rows, w][:, ::4] for s in use}
    ok = np.isfinite(y) & np.isfinite(clim)
    for s in use:
        ok &= np.isfinite(parts[s])
    if ok.sum() < 1500:
        return None
    issues = ok.any(axis=1)
    if k == "onset":
        cases = len({D["issues"][i].year for i in rows[issues]}) * blend.CASES_PER_ONSET_SEASON
    else:
        cases = int(issues.sum()) * blend.CASES_PER_ISSUE
    offset, X = blend.design(clim[ok], {s: parts[s][ok] for s in use}, use)
    return blend.fit(offset, X, y[ok].astype(np.float64), use, cases)


def finalise():
    obs, clim, D = assemble()
    issues = D["issues"]
    years = np.array([d.year for d in issues])
    season = np.array([season_of(d) for d in issues])
    has_e = np.isfinite(D["ecmwf"]["dry"][:, 0, 0])
    n, M = len(issues), len(obs.lgd)
    P = {k: np.full((n, ev.WEEKS, M), np.nan, np.float32) for k in EVENTS}
    shifted = {k: np.full((n, ev.WEEKS, M), np.nan, np.float32) for k in EVENTS}
    Q = np.full((n, ev.WEEKS, len(QUANTILES), M), np.nan, np.float32)
    L = np.full((n, 3, M), np.nan, np.float32)
    weights: dict = {"events": {}, "quantiles": {}, "longest": {}, "levels": QUANTILES.round(4).tolist()}

    for s in (MONSOON, DRY):
        for use in VARIANTS[s]:
            tag = f"{s}:{'+'.join(use)}"
            pool = (season == s) & (has_e if "ecmwf" in use else True)
            predict_here = pool & (has_e == ("ecmwf" in use)) & np.array(["gefs" in use] * n)
            for w in range(ev.WEEKS):
                for k in EVENTS:
                    b = _fit_one(D, k, w, use, np.flatnonzero(pool))
                    if b is not None:
                        weights["events"].setdefault(tag, {}).setdefault(k, {})[str(w + 1)] = np.round(b, 4).tolist()
                for y in np.unique(years[predict_here]):
                    test, train = np.flatnonzero(predict_here & (years == y)), np.flatnonzero(pool & (years != y))
                    for k in EVENTS:
                        b = _fit_one(D, k, w, use, train)
                        c = D["clim"][k][test, w]
                        if b is None:
                            P[k][test, w] = c
                            continue
                        P[k][test, w] = blend.apply(b, *blend.design(c, {q: D[q][k][test, w] for q in use}, use))
                        # A harder reference: climatology moved to the level of the other recent seasons.
                        shifted[k][test, w] = blend.apply(_fit_one(D, k, w, (), train), *blend.design(c, {}, ()))
                qs = tuple(q for q in use if q != "ml")
                if not qs:
                    continue

                def qfit(rows, w=w, qs=qs):
                    rows = rows[np.isfinite(D["total"][rows, w, 0])]
                    sub = np.s_[:, ::4]
                    mv = lambda a: np.moveaxis(a[rows, w], 1, 0)[(slice(None), *sub)]  # noqa: E731
                    return blend.fit_quantile_weights(mv(D["q_clim"]), {q: mv(D[f"q_{q}"]) for q in qs},
                                                      D["total"][rows, w][sub], qs)

                weights["quantiles"].setdefault(tag, {})[str(w + 1)] = qfit(np.flatnonzero(pool))
                for y in np.unique(years[predict_here]):
                    a = qfit(np.flatnonzero(pool & (years != y)))
                    for i in np.flatnonzero(predict_here & (years == y)):
                        Q[i, w] = blend.apply_quantile_weights(D["q_clim"][i, w], {q: D[f"q_{q}"][i, w] for q in qs}, a)

            qs = tuple(q for q in use if q != "ml")
            if qs:
                def lfit(rows, qs=qs):
                    rows = rows[np.isfinite(D["longest"][rows, 0])]
                    mv = lambda a: np.moveaxis(a[rows], 1, 0)[:, :, ::4]  # noqa: E731
                    return blend.fit_quantile_weights(mv(D["l_clim"]), {q: mv(D[f"l_{q}"]) for q in qs},
                                                      D["longest"][rows][:, ::4], qs, SPELL_LEVELS)

                weights["longest"][tag] = lfit(np.flatnonzero(pool))
                for y in np.unique(years[predict_here]):
                    a = lfit(np.flatnonzero(pool & (years != y)))
                    for i in np.flatnonzero(predict_here & (years == y)):
                        L[i] = blend.apply_quantile_weights(D["l_clim"][i], {q: D[f"l_{q}"][i] for q in qs}, a)

    P["very_heavy"] = np.minimum(P["very_heavy"], P["heavy"])
    P["long_dry"] = np.minimum(P["long_dry"], P["dry"])
    P["onset"] = np.maximum.accumulate(np.where(np.isfinite(D["gefs"]["onset"]), P["onset"], np.nan), axis=1)
    S, weights["survival"] = blend_survival(D["survival"], years)
    report = skill_report(D, P, Q, L, years, issues, shifted)
    weights["regime"], R, report["regime"] = regime_blend(D, obs, issues, years)
    report["sowing"] = sowing_skill(D["survival"], S, issues)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    (MODEL_DIR / "blend.json").write_text(json.dumps(weights, indent=1))
    save_quantile_maps(obs, clim)
    hmm = RegimeHMM.fit(obs, range(1991, obs.last_day.year + 1))
    (MODEL_DIR / "regime_hmm.json").write_text(json.dumps({**hmm.to_dict(), "typical_days": hmm.typical_days()}, indent=1))
    (MODEL_DIR / "skill_report.json").write_text(json.dumps(report, indent=1))
    save_hindcast(D, P, Q, L, S, R, issues, season, obs)
    print_summary(report)


def save_quantile_maps(obs, clim):
    out = {}
    for m in ("gefs", "ecmwf"):
        total = np.load(cache_dir("train") / f"hist_{m}.npz")["total"]
        q = dynamical.QuantileMap(total, dynamical.observed_histogram(obs, dynamical.ARCHIVE_FROM[m]), clim.W)
        out[m] = np.clip(np.rint(q.table * 10), 0, 65535).astype(np.uint16)
        out["edges"] = q.edges
    np.savez_compressed(MODEL_DIR / "quantile_maps.npz", **out)


def save_hindcast(D, P, Q, L, S, R, issues, season, obs):
    keep = np.flatnonzero(season == MONSOON)
    pct = lambda a: np.where(np.isfinite(a), np.rint(np.nan_to_num(a) * 100), 255).astype(np.uint8)  # noqa: E731
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        PROCESSED_DIR / "hindcast.npz", issues=np.array([issues[i].isoformat() for i in keep]), lgd=obs.lgd,
        **{f"p_{k}": pct(P[k][keep]) for k in EVENTS},
        **{f"c_{k}": pct(D["clim"][k][keep]) for k in ("dry", "heavy", "onset")},
        **{f"y_{k}": np.where(np.isfinite(D["y"][k][keep]), np.nan_to_num(D["y"][k][keep]), 255).astype(np.uint8)
           for k in EVENTS},
        q=np.clip(np.rint(np.nan_to_num(Q[keep][:, :, KEEP_Q])), 0, 65535).astype(np.uint16),
        q_normal=np.rint(D["q_clim"][keep][:, :, 4]).astype(np.uint16),
        survival=pct(S[keep]), survival_usual=pct(D["survival"]["clim"][keep]), survival_seen=pct(D["survival"]["y"][keep]),
        regime_active=pct(R["active"][keep]), regime_break=pct(R["breaks"][keep]), regime_spell=pct(R["spell"][keep]), combos=np.array([f"{c}:{t}" for c, t in sowing.COMBOS]),
        longest=np.rint(np.nan_to_num(L[keep], nan=255)).astype(np.uint8),
        longest_seen=np.nan_to_num(D["longest"][keep], nan=255).astype(np.uint8),
        total=np.where(np.isfinite(D["total"][keep]), np.nan_to_num(D["total"][keep]), 65535).round().astype(np.uint16))


def skill_report(D, P, Q, L, years, issues, shifted) -> dict:
    month = np.array([d.month for d in issues])
    jjas = (month >= 6) & (month <= 9)
    blocks = years * 12 + month
    out: dict = {
        "method": "Out-of-sample: every season was forecast by a model trained on other seasons only.",
        "seasons": sorted(int(y) for y in np.unique(years[jjas])), "months": "June to September",
        "forecasts": int(jjas.sum()), "mandals": int(P["dry"].shape[2]), "events": {}, "rain": {}}
    stat = cache_dir("train") / "stat_summary.json"
    if stat.exists():
        out["statistical_model"] = json.loads(stat.read_text())
    for k in EVENTS:
        rows = jjas if k != "onset" else np.isfinite(D["y"]["onset"]).any(axis=(1, 2)) & np.isin(month, (5, 6, 7))
        out["events"][k] = {}
        for w in range(ev.WEEKS):
            y, p, c = D["y"][k][rows, w], P[k][rows, w], D["clim"][k][rows, w]
            ok = np.isfinite(y) & np.isfinite(p)
            if not ok.any():
                continue
            fill = lambda a: np.where(ok, a, 0.0)  # noqa: E731
            lo, hi = verify.bss_range(fill(p), fill(y), fill(c), blocks[rows])
            r = {"base_rate": round(float(y[ok].mean()), 4), "brier": round(float(np.mean((p - y)[ok] ** 2)), 4),
                 "brier_climatology": round(float(np.mean((c - y)[ok] ** 2)), 4),
                 "bss": round(verify.bss(p[ok], y[ok], c[ok]), 3), "bss_low": round(lo, 3), "bss_high": round(hi, 3),
                 "bss_vs_recent_seasons": round(verify.bss(p[ok], y[ok], shifted[k][rows, w][ok]), 3),
                 "auc": round(verify.auc(p[ok], y[ok]), 3), "auc_climatology": round(verify.auc(c[ok], y[ok]), 3),
                 "reliability": verify.reliability(p[ok], y[ok]), "alone": {}}
            r["confidence"] = verify.confidence(r["bss"])
            for s in ("ml", "gefs", "ecmwf"):
                a = D[s][k][rows, w]
                q = ok & np.isfinite(a)
                if s != "ml":
                    a = blend.share_to_probability(a, blend.MEMBERS[s])
                if q.any():
                    r["alone"][s] = round(verify.bss(a[q], y[q], c[q]), 3)
            r["by_season"] = {}
            for yr in np.unique(years[rows]):
                m = ok & (years[rows] == yr)[:, None]
                if m.any():
                    r["by_season"][str(int(yr))] = round(verify.bss(p[m], y[m], c[m]), 3)
            out["events"][k][str(w + 1)] = r
    for w in range(ev.WEEKS):
        t = D["total"][jjas, w]
        ok = np.isfinite(t[:, 0]) & np.isfinite(Q[jjas][:, w, 0, 0])
        q, c, t = np.moveaxis(Q[jjas][ok, w], 1, 0), np.moveaxis(D["q_clim"][jjas][ok, w], 1, 0), t[ok]
        a, b = blend.pinball(q, t), blend.pinball(c, t)
        out["rain"][str(w + 1)] = {
            "skill_vs_climatology": round(1 - a / b, 3), "inside_p10_p90": round(float(((t >= q[1]) & (t <= q[7])).mean()), 3),
            "median_error_mm": round(float(np.abs(q[4] - t).mean()), 1),
            "correlation": round(float(np.corrcoef(q[4].ravel(), t.ravel())[0, 1]), 3)}
    rows = jjas & np.isfinite(D["longest"][:, 0]) & np.isfinite(L[:, 0, 0])
    q, c, t = np.moveaxis(L[rows], 1, 0), np.moveaxis(D["l_clim"][rows], 1, 0), D["longest"][rows]
    out["longest_dry_run"] = {
        "skill_vs_climatology": round(1 - blend.pinball(q, t, SPELL_LEVELS) / blend.pinball(c, t, SPELL_LEVELS), 3),
        "inside_p10_p90": round(float(((t >= np.floor(q[0])) & (t <= np.ceil(q[2]))).mean()), 3),
        "median_error_days": round(float(np.abs(q[1] - t).mean()), 1),
        "correlation": round(float(np.corrcoef(q[1].ravel(), t.ravel())[0, 1]), 3)}
    # Where the forecast can be trusted: dry spells and dry weeks, weeks 1-2, per mandal
    num = den = 0
    for k in ("dry", "below"):
        y, p, c = (a[jjas][:, :2] for a in (D["y"][k], P[k], D["clim"][k]))
        ok = np.isfinite(y)
        num = num + np.where(ok, (p - y) ** 2, 0).sum(axis=(0, 1))
        den = den + np.where(ok, (c - y) ** 2, 0).sum(axis=(0, 1))
    out["by_mandal_bss"] = np.round(1 - num / den, 3).tolist()
    return out


def regime_blend(D, obs, issues, years) -> tuple[dict, dict, dict]:
    """
    State-wide active and break days, and break spells: calibrate the ensemble share against the usual chance,
    always on other seasons, then verify. Returns (weights for live use, out-of-sample chances, skill).
    """
    flags = daily_flags(obs, StateNormals(obs))
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)                          # dates outside the season are all NaN
        raw = {k: np.nanmean(v, axis=0) for k, v in D["regime"].items()}
    usual, seen = ({k: np.full(v.shape, np.nan) for k, v in raw.items()} for _ in range(2))
    for i, d in enumerate(issues):
        if not np.isfinite(raw["active"][i, 0]):
            continue
        u, s = usual_outlook(flags, obs, d, exclude=d.year), seen_outlook(flags, obs, d)
        for k in raw:
            usual[k][i] = u[k]
            if s is not None:
                seen[k][i] = s[k]
        ahead = [d + timedelta(days=k + 1) for k in range(28)]
        for k in ("active", "breaks"):                                             # only June to September counts
            seen[k][i] = np.where([6 <= x.month <= 9 for x in ahead], seen[k][i], np.nan)

    def fit(name, cols, rows):
        x, c, y = (a[name][rows][:, cols] for a in (raw, usual, seen))
        ok = np.isfinite(y) & np.isfinite(x)
        offset, X = blend.design(c[ok], {"gefs": x[ok]}, ("gefs",))
        return blend.fit(offset, X, y[ok], ("gefs",), int(ok.any(axis=1).sum()))   # one case per forecast: a single state series

    weights: dict = {}
    P = {k: np.full(v.shape, np.nan) for k, v in raw.items()}
    has = np.isfinite(raw["active"][:, 0])
    for name in raw:
        groups = [slice(7 * w, 7 * w + 7) for w in range(4)] if name != "spell" else [slice(k, k + 1) for k in range(len(SPELLS))]
        weights[name] = [np.round(fit(name, g, np.flatnonzero(has)), 4).tolist() for g in groups]
        for y in np.unique(years[has]):
            test = np.flatnonzero(has & (years == y))
            for g in groups:
                b = fit(name, g, np.flatnonzero(has & (years != y)))
                P[name][test, g] = blend.apply(b, *blend.design(usual[name][test, g], {"gefs": raw[name][test, g]}, ("gefs",)))
    P["spell"] = np.minimum.accumulate(P["spell"], axis=1)

    def score(name, cols):
        p, y, c = P[name][:, cols], seen[name][:, cols], usual[name][:, cols]
        ok = np.isfinite(y) & np.isfinite(p)
        return {"base_rate": round(float(y[ok].mean()), 3), "bss": round(verify.bss(p[ok], y[ok], c[ok]), 3),
                "auc": round(verify.auc(p[ok], y[ok]), 3), "auc_climatology": round(verify.auc(c[ok], y[ok]), 3)}

    skill = {"active": {str(w + 1): score("active", slice(7 * w, 7 * w + 7)) for w in range(4)},
             "break": {str(w + 1): score("breaks", slice(7 * w, 7 * w + 7)) for w in range(4)},
             "break_spell": {str(k): score("spell", slice(i, i + 1)) for i, k in enumerate(SPELLS)}}
    return weights, P, skill


def print_summary(r: dict):
    print("seasons", r["seasons"], "forecasts", r["forecasts"])
    for k, v in r["events"].items():
        for w, x in v.items():
            print(f"{k:10s} wk{w} base {x['base_rate']:.3f} BSS {x['bss']:+.3f} [{x['bss_low']:+.3f},{x['bss_high']:+.3f}] "
                  f"vs recent {x['bss_vs_recent_seasons']:+.3f} AUC {x['auc']:.3f} (clim {x['auc_climatology']:.3f})")
    for w, x in r["rain"].items():
        print("rain wk", w, x)
    print("longest dry run", r["longest_dry_run"])
    print("regime", r["regime"])
    print("sowing chance", {k: v for k, v in r["sowing"]["chance"].items() if k != "reliability"})
    print("sowing rules", r["sowing"]["rules"]["overall"])
