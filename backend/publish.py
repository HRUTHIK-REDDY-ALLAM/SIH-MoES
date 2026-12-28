"""
Varsha: turn a forecast into small JSON files.

The website, the message service and the public API all read these files, so they
can never disagree. The same files work behind the API server and on any static
host (GitHub Pages, a CDN, a village kiosk without internet).

  latest.json           issue date, sources, climate drivers, state outlook
  map.json              every mandal: map layers for weeks 1-4
  mandal/{lgd}.json     everything about one mandal and each of its villages
  search.json           names of mandals and villages
  advice.json           rules, texts, crops, soils and thresholds
  skill.json            verification
  replay/{year}.json    out-of-sample forecasts of a past season and what really happened
  past/{date}/          latest.json, map.json and mandal/ of a past issue date (see models/past.py)

Percentages are whole numbers, rain is in mm, dates are ISO.
"""

from __future__ import annotations

import json
import os
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from data import drivers, observations
from data.observations import GAUGE, Observations
from data.paths import CONFIG_DIR, MODEL_DIR, PROCESSED_DIR, REFERENCE_DIR
from impact import advisory_engine as ae, sowing, water_balance as wb
from models import events as ev, past
from models.climatology import QUANTILES, Climatology
from models.finalise import MONSOON
from models.forecast import ONSET_STATUS, Forecast, at_villages, onset_status, panchayat_weights
from models.regime import StateNormals, observed_spells, state_mean

RECENT_DAYS = 60
W = range(ev.WEEKS)
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"      # base 64, safe in JSON and URLs
_CHAR = np.array(list(CHARS))


def public_dir() -> Path:
    p = Path(os.environ.get("VARSHA_PUBLIC_DIR") or observations.runtime_dir() / "public")
    p.mkdir(parents=True, exist_ok=True)
    return p


def write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
    tmp.replace(path)


# --- Rounding and packing --------------------------------------------------------------------

def pct(a) -> list:
    """Whole percent; None where unknown."""
    a = np.asarray(a, float)
    if a.ndim > 1:
        return [pct(x) for x in a]
    return [None if not np.isfinite(x) else int(round(100 * x)) for x in a]


def mm(a, digits: int = 0) -> list:
    a = np.asarray(a, float)
    if a.ndim > 1:
        return [mm(x, digits) for x in a]
    return [None if not np.isfinite(x) else (int(round(x)) if digits == 0 else round(float(x), digits)) for x in a]


def pack1(a: np.ndarray) -> str:
    """Percent (255 = unknown) as one character per value, in steps of 2."""
    return "".join(_CHAR[np.where(a == 255, 63, np.minimum(np.rint(a / 2.0), 50)).astype(int)])


def pack2(a: np.ndarray) -> str:
    """Rain in tenths of a millimetre (0 to 409.5) as two characters per value."""
    v = np.clip(np.rint(a * 10), 0, 4095).astype(int)
    return "".join(np.stack([_CHAR[v // 64], _CHAR[v % 64]], axis=-1).ravel())


def pack_weeks(flags: np.ndarray) -> str:
    """What happened in weeks 1-4 as one character per mandal (bit 0 = week 1); flags [week, mandal], 255 = unknown."""
    bits = ((flags == 1) * (1 << np.arange(len(flags)))[:, None]).sum(axis=0)
    return "".join(_CHAR[np.where((flags == 255).any(axis=0), 63, bits)])


def rain_chance(q: np.ndarray, amount: float = 2.5) -> np.ndarray:
    """Chance that a week brings at least `amount` mm, read off the blended P10/P50/P90. q [week, 3, mandal]."""
    out = np.empty((q.shape[0], q.shape[2]))
    for w in range(q.shape[0]):
        for j in range(q.shape[2]):
            out[w, j] = 1 - np.interp(amount, q[w, :, j] + np.array([0, 1e-6, 2e-6]), [0.1, 0.5, 0.9], left=0.05, right=0.95)
    return out


# --- Reference tables ---------------------------------------------------------------------

def crop_table() -> dict[int, list]:
    """Mandal -> [[crop, hectares], ...] largest first; district order (without hectares) where the mandal is not listed."""
    m = observations.mandals()
    c = pd.read_csv(REFERENCE_DIR / "mandal_crops.csv", encoding="utf-8").set_index("lgd")
    c = c[[x for x in wb.CROPS if x in c.columns]]
    d = c.join(m.set_index("lgd").district).groupby("district").sum()
    out = {}
    for lgd, district in zip(m.lgd, m.district):
        own = lgd in c.index and c.loc[lgd].sum() > 0
        row = c.loc[lgd] if own else d.loc[district] if district in d.index and d.loc[district].sum() > 0 else c.sum()
        out[int(lgd)] = [[k, int(v) if own else None] for k, v in row.sort_values(ascending=False).items() if v > 0]
    return out


def villages() -> pd.DataFrame:
    """Gram panchayats with the column of their own mandal."""
    gp = pd.read_csv(REFERENCE_DIR / "panchayats.csv", encoding="utf-8", keep_default_na=False)
    col = {c: j for j, c in enumerate(observations.mandals().lgd)}
    gp["col"] = gp.block_lgd.map(col)
    gp = gp.dropna(subset="col").reset_index(drop=True)
    gp["col"] = gp.col.astype(int)
    return gp


def driver_normals(day: date) -> dict:
    """Usual value and spread of the regional drivers around this calendar date (2000 to last year)."""
    daily, _, _ = drivers.load()
    d = daily[["llj", "pw_penin", "p_grad"]].dropna()
    off = np.abs(((d.index.day_of_year - day.timetuple().tm_yday + 182) % 365) - 182)
    d = d[(off <= 15) & (d.index.year < day.year)]
    return {c: [round(float(d[c].mean()), 2), round(float(d[c].std()), 2)] for c in d.columns}


# --- One place: a mandal, or a village inside it ---------------------------------------------------

def _whole(a):
    """Probabilities as they are shown, so that a rule and the number quoted with it always agree."""
    return np.round(np.asarray(a, float), 2)


class Places:
    """
    The same set of numbers for every mandal or every village.

    `at` turns an array over mandals into one over places: probabilities are averaged in
    log-odds, amounts directly (see models.forecast.at_villages). None = the mandals themselves.
    """

    def __init__(self, f: Forecast, at=None):
        prob, amount = (lambda a: np.asarray(a, float),) * 2 if at is None else at
        events = [e for e in f.p if np.isfinite(f.p[e]).any()]
        self.p = {e: _whole(prob(f.p[e])) for e in events}
        self.usual = {e: _whole(prob(f.usual[e])) for e in events}
        self.rain, self.rain_usual = amount(f.rain), amount(f.rain_usual)
        self.longest, self.longest_usual = amount(f.longest), amount(f.longest_usual)
        self.rain14 = np.rint(amount(f.rain14))
        self.water = {s: _whole(amount(v)) for s, v in f.root_zone.items()}
        self.survival = None if f.survival is None else _whole(prob(f.survival))
        self.survival_usual = None if f.survival is None else _whole(prob(f.survival_usual))
        state = ae.State(f.issue, self.p["dry"], self.p["long_dry"][0], self.p["heavy"][0], self.rain14, self.water, self.survival)
        codes = [ae.decide(state, c, s, g) for c in wb.CROPS for s in wb.SOILS for g in ae.STAGES]
        self.main = np.stack([m for m, _ in codes])                       # [crop x soil x stage, place]
        self.extra = np.stack([e for _, e in codes])

    def block(self, j: int, events: tuple[str, ...]) -> dict:
        """Everything the website and the messages need to know about place j."""
        out = {
            "p": {e: pct(self.p[e][:, j]) for e in events if e in self.p},
            "usual": {e: pct(self.usual[e][:, j]) for e in events if e in self.usual},
            "rain": mm(self.rain[:, :, j]), "rain_usual": mm(self.rain_usual[:, :, j]),
            "longest": mm(self.longest[:, j]), "longest_usual": mm(self.longest_usual[:, j]),
            "rain14": int(self.rain14[j]), "water": [int(round(100 * self.water[s][j])) for s in wb.SOILS],
            "main": "".join(_CHAR[self.main[:, j]]),
            "extra": "".join(_CHAR[np.where(self.extra[:, j] == ae.NONE, 63, self.extra[:, j])]),
        }
        if self.survival is not None:
            out["survival"] = pct(self.survival[:, j])                    # crop x soil, in the order of sowing.COMBOS
            out["survival_usual"] = pct(self.survival_usual[:, j])
        return out


# --- Live files ------------------------------------------------------------------------------

def season_summary(obs: Observations, clim: Climatology, year: int) -> dict:
    """The monsoon season so far (or the last finished one): rain against normal, onset, breaks."""
    s = observed_spells(obs, StateNormals(obs), year)
    end = min(obs.last_day, date(year, 9, 30))
    st = onset_status(obs, clim, min(obs.last_day, date(year, 10, 31)))
    first, may15 = st["first"], date(year, 5, 15)
    got = first[first >= 0]
    total, normal = _since_june(obs, end)
    return {
        "year": year, "through": end.isoformat(), "finished": obs.last_day >= date(year, 9, 30),
        "rain": round(float(total.mean())), "normal": round(float(normal.mean())),
        "mandals_deficient": int((total < 0.8 * normal).sum()), "mandals_excess": int((total > 1.2 * normal).sum()),
        "onset_median": (may15 + timedelta(days=int(np.median(got)))).isoformat() if len(got) else None,
        "false_starts": int(((first >= 0) & (st["lasting"] != first)).sum()),
        "active": s["active"], "break": s["break"], "days": [[d["rain"], d["normal"], d["state"]] for d in s["days"]],
    }


def _since_june(obs: Observations, end: date) -> tuple[np.ndarray, np.ndarray]:
    """Rain from 1 June to `end`, and the 1991-2020 mean for the same days, per mandal."""
    n = (end - date(end.year, 6, 1)).days + 1
    total = lambda y: obs.rain[obs.index(date(y, 6, 1)):obs.index(date(y, 6, 1)) + n].sum(axis=0)  # noqa: E731
    return total(end.year), np.mean([total(y) for y in range(1991, 2021)], axis=0)


def _daily_normals(obs: Observations) -> np.ndarray:
    """[365, mandal] mean daily rain 1991-2020, smoothed over 15 days."""
    d = pd.DatetimeIndex(obs.dates)
    ok = (d.year >= 1991) & (d.year <= 2020) & (d.day_of_year <= 365)
    total = np.zeros((365, obs.rain.shape[1]))
    np.add.at(total, d.day_of_year[ok].to_numpy() - 1, obs.rain[ok])
    mean = total / 30
    c = np.cumsum(np.concatenate([np.zeros((1, mean.shape[1])), mean[-7:], mean, mean[:7]]), axis=0)
    return (c[15:] - c[:-15]) / 15


def _day(year: int, offset) -> str | None:
    return None if offset < 0 else (date(year, 5, 15) + timedelta(days=int(offset))).isoformat()


def publish_live(f: Forecast, obs: Observations, clim: Climatology, out: Path, today: bool = True) -> dict:
    """Write one forecast. today=False: a past issue date for looking back, not kept as an issued forecast."""
    m = observations.mandals()
    skill = json.loads((MODEL_DIR / "skill_report.json").read_text())
    issue, monsoon, obs = f.issue, f.season == MONSOON, obs.until(f.issue)
    at_mandals = Places(f)
    events = tuple(at_mandals.p)
    has_onset, wet = "onset" in events, rain_chance(f.rain)
    # The first layer is what the maps open with: in the dry season any rain is the news, in the monsoon its absence.
    layers = (["onset"] if has_onset else []) + (["dry", "heavy", "rain", "below"] if monsoon else ["wet", "rain", "heavy", "dry"])
    head = {"issue": issue.isoformat(), "generated": datetime.now(UTC).isoformat(timespec="seconds")}
    season_year = issue.year if issue >= date(issue.year, 6, 5) else issue.year - 1

    # Map
    values = {"dry": pct(f.p["dry"]), "heavy": pct(f.p["heavy"]), "rain": mm(f.rain[:, 1]), "wet": pct(wet)}
    usual = {"dry": pct(f.usual["dry"]), "heavy": pct(f.usual["heavy"]), "rain": mm(f.rain_usual[:, 1])}
    for e in ("below", "onset"):
        if e in events and (monsoon or e == "onset"):
            values[e], usual[e] = pct(f.p[e]), pct(f.usual[e])
    write(out / "map.json", {**head, "lgd": m.lgd.tolist(), "values": values, "usual": usual})

    # Mandals and their villages
    t = clim.onset_table()
    next_season = issue.year if issue <= date(issue.year, 9, 15) else issue.year + 1
    onset_q = np.quantile(np.where(t["first"] < 0, 124, t["first"]), [0.2, 0.5, 0.8], axis=0)
    false_rate = clim.false_start_rate()
    crops, i = crop_table(), obs.index(issue)
    recent = obs.rain[i - RECENT_DAYS + 1:i + 1]
    gauge = obs.source[i - RECENT_DAYS + 1:i + 1] == GAUGE
    start = issue - timedelta(days=RECENT_DAYS - 1)
    doy = [min((start + timedelta(days=d)).timetuple().tm_yday, 365) - 1 for d in range(RECENT_DAYS)]
    normal = _daily_normals(obs)[doy]
    season_end = min(issue, date(season_year, 9, 30))
    season_rain, season_normal = _since_june(obs, season_end)
    gp = villages()
    cols, w = panchayat_weights(gp.lat.to_numpy(float), gp.lon.to_numpy(float), gp.col.to_numpy())
    at_gp = Places(f, (lambda a: at_villages(np.asarray(a, float), cols, w), lambda a: at_villages(np.asarray(a, float), cols, w, probability=False)))
    members = gp.groupby("col").indices
    about = gp.assign(lat=gp.lat.astype(float).round(4), lon=gp.lon.astype(float).round(4), exact=gp.position.str.startswith("office"))[
        ["code", "name", "lat", "lon", "soil", "exact"]].to_dict("records")
    mandal_events = tuple(e for e in events if monsoon or e not in ("below", "above"))
    village_events = tuple(e for e in ("onset", "dry", "heavy") if e in events)
    for j, r in enumerate(m.itertuples()):
        write(out / "mandal" / f"{int(r.lgd)}.json", {
            **head, "lgd": int(r.lgd), "name": r.name, "te": r.name_te, "district": r.district,
            "lat": float(r.lat), "lon": float(r.lon), "soil": r.soil, "clay": float(r.clay), "crops": crops[int(r.lgd)],
            "season": f.season, "here": at_mandals.block(j, mandal_events), "wet": pct(wet[:, j]),
            "recent": {"start": start.isoformat(), "mm": mm(recent[:, j], 1), "normal": mm(normal[:, j], 1),
                       "gauge": "".join("1" if x else "0" for x in gauge[:, j])},
            "since_june": {"year": season_year, "through": season_end.isoformat(), "rain": int(round(float(season_rain[j]))),
                           "normal": int(round(float(season_normal[j])))},
            "onset": {"status": ONSET_STATUS[int(f.onset["status"][j])],
                      "first": _day(issue.year, f.onset["first"][j]), "lasting": _day(issue.year, f.onset["lasting"][j]),
                      "usual": [_day(next_season, round(x)) for x in onset_q[:, j]], "false_rate": int(round(100 * float(false_rate[j])))},
            "break_now": None if f.break_now is None else int(round(100 * float(f.break_now[j]))),
            "why": {e: [[g, round(float(v[0, j]), 2)] for g, v in groups.items()] for e, groups in f.why.items() if e in events},
            "skill": round(float(skill["by_mandal_bss"][j]), 3),
            "villages": [{**about[v], **at_gp.block(v, village_events)} for v in members.get(j, [])],
        })

    # State overview, written last so that nobody reads a half-written forecast
    k = f.drivers
    state = {e: {"p": pct(np.nanmean(f.p[e], axis=1)), "usual": pct(np.nanmean(f.usual[e], axis=1))} for e in mandal_events if e != "onset"}
    if has_onset:            # A mandal already reached counts as 100 %, so "usual" is the share of mandals reached by then in past years
        first, day = t["first"][t["years"] != issue.year], (issue - ev.onset_search(issue.year)[0]).days
        state["onset"] = {"p": pct(np.nan_to_num(f.p["onset"], nan=1.0).mean(axis=1)),
                          "usual": pct([((first >= 0) & (first <= day + 7 * (q + 1))).mean() for q in W])}
    latest = {
        **head, "season": f.season, "layers": layers, "sources": f.sources,
        "weeks": [{"start": (issue + timedelta(days=7 * q + 1)).isoformat(), "end": (issue + timedelta(days=7 * q + 7)).isoformat()} for q in W],
        "state": state,
        "rain": {"p50": mm(f.rain[:, 1].mean(axis=1)), "usual": mm(f.rain_usual[:, 1].mean(axis=1))},
        "usual_onset": _day(next_season, round(float(np.median(onset_q[1])))),
        "onset": {ONSET_STATUS[n]: int(c) for n, c in enumerate(np.bincount(f.onset["status"], minlength=len(ONSET_STATUS)))},
        "drivers": {
            "nino34": {"value": round(k["nino34"], 2), "change_8w": round(k["nino34_change_8w"], 2), "date": k["nino34_date"].isoformat()},
            "roni": {"value": round(k["roni"], 2), "month": k["roni_month"].isoformat()},
            "dmi": {"value": round(k["dmi"], 2), "month": k["dmi_month"].isoformat()},
            "mjo": {"phase": k["mjo_phase"], "amplitude": round(k["mjo_amp"], 2), "date": k["mjo_date"].isoformat(),
                    "rmm1": round(k["mjo1"], 2), "rmm2": round(k["mjo2"], 2)},
            "region": None if k["region_date"] is None else {
                "date": k["region_date"].isoformat(), "normal": driver_normals(issue),
                **{c: round(k[c], 2) for c in ("llj", "pw_penin", "p_grad")}}},
        "why": {e: {g: [round(float(x), 2) for x in np.nanmean(v, axis=1)] for g, v in groups.items()} for e, groups in f.why.items() if e in events},
        "regime": _regime(f), "last_season": season_summary(obs, clim, season_year),
        "past": [d.isoformat() for d in past.dates()],
        "confidence": {e: [v[str(q)]["confidence"] for q in range(1, 5) if str(q) in v] for e, v in skill["events"].items()},
        "counts": {"mandals": len(m), "villages": len(gp)},
    }
    if today:
        write(out / "issued" / f"{issue.isoformat()}.json", {**head, "values": values})    # record of what was issued, for later checks
    write(out / "latest.json", latest)
    return latest


def _regime(f: Forecast) -> dict | None:
    if not f.regime:
        return None
    r = f.regime
    out = {key: r[key] for key in ("observed", "typical_days") if key in r}
    if "p_break" in r:
        out.update(dates=r["dates"], p_active=pct(r["p_active"]), p_break=pct(r["p_break"]),
                   usual_active=pct(r["usual_active"]), usual_break=pct(r["usual_break"]),
                   break_spell={str(d): [int(round(100 * p)), int(round(100 * r["usual_break_spell"][d]))] for d, p in r["p_break_spell"].items()})
    if f.break_now is not None:
        out["break_now"] = int(round(100 * float(f.break_now.mean())))
    return out


# --- Files that change only when the model is retrained --------------------------------------------

def _ints(a: np.ndarray) -> list:
    return [None if v == 255 else int(v) for v in a]


def publish_replay(obs: Observations, clim: Climatology, out: Path) -> list[int]:
    with np.load(PROCESSED_DIR / "hindcast.npz") as z:
        h = {k: z[k] for k in z.files}
    issues = [date.fromisoformat(s) for s in h["issues"]]
    combos, normals = h["combos"].tolist(), StateNormals(obs)
    heavy = observations.mandals().soil.to_numpy() == "heavy"
    pick = np.where(heavy, combos.index("cotton:heavy"), combos.index("cotton:light"))
    cols = np.arange(len(heavy))
    years = sorted({d.year for d in issues})
    for y in years:
        rows = [i for i, d in enumerate(issues) if d.year == y]
        start, end = date(y, 5, 1), date(y, 10, 31)
        a = obs.index(start)
        rain = obs.rain[a:a + (end - start).days + 1]
        st, s = onset_status(obs, clim, date(y, 10, 31)), observed_spells(obs, normals, y)
        write(out / "replay" / f"{y}.json", {
            "year": y, "issues": [issues[i].isoformat() for i in rows],
            "p": {k: [[pack1(h[f"p_{k}"][i, w]) for w in W] for i in rows] for k in ("onset", "dry", "heavy", "below")},
            "seen": {k: [pack_weeks(h[f"y_{k}"][i]) for i in rows] for k in ("onset", "dry", "heavy", "below")},
            "cotton_survival": [pack1(h["survival"][i, pick, cols]) for i in rows],
            "cotton_survived": [pack1(h["survival_seen"][i, pick, cols]) for i in rows],
            "regime": {"p_break": [_ints(h["regime_break"][i]) for i in rows], "p_active": [_ints(h["regime_active"][i]) for i in rows],
                       "p_break_7d": [_ints(h["regime_spell"][i])[1] for i in rows], "active": s["active"], "break": s["break"]},
            "onset_first": st["first"].tolist(), "onset_lasting": st["lasting"].tolist(),
            "rain": {"start": start.isoformat(), "days": [pack2(r) for r in rain]},
            "state_rain": mm(state_mean(rain), 1),
            "state_normal": mm(normals.at([start + timedelta(days=k) for k in range(len(rain))])[0], 1),
        })
    return years


def publish_static(obs: Observations, clim: Climatology, out: Path) -> None:
    """Names, advice texts, verification and season replays."""
    cfg, params, m, gp = ae.config(), wb.crop_params(), observations.mandals(), villages()
    record = json.loads((PROCESSED_DIR / "advice_record.json").read_text())
    messages = yaml.safe_load((CONFIG_DIR / "messages.yaml").read_text(encoding="utf-8"))
    write(out / "search.json", {
        "mandals": [[int(r.lgd), r.name, r.name_te, r.district] for r in m.itertuples()],
        "villages": {str(int(b)): [[int(c), n] for c, n in zip(g.code, g.name)] for b, g in gp.groupby("block_lgd")}})
    write(out / "advice.json", {
        "chars": CHARS, "order": list(ae.RULES), "rules": cfg["rules"], "sources": cfg["sources"], "record": record,
        "stages": list(ae.STAGES), "combos": [f"{c}:{s}" for c, s in sowing.COMBOS], "months": cfg["months"],
        "late_crops": cfg["late_crops"], "crop_names": cfg["crop_names"], "letter": {k: messages[k] for k in ("head", "more")},
        "crops": {c: {k: v[k] for k in ("name", "window", "stages", "rainfed")} for c, v in params["crops"].items()},
        "soils": {s: {"name": v["name"], "need": v["sowing_rain_mm"]} for s, v in params["soils"].items()},
        "sow_at": int(round(100 * sowing.SOW_AT)), "thresholds": cfg["thresholds"], "events": ev.thresholds()})
    skill = json.loads((MODEL_DIR / "skill_report.json").read_text())
    village = json.loads((REFERENCE_DIR / "village_check.json").read_text())
    write(out / "skill.json", {**skill, "villages": village, "advice": record, "quantiles": np.round(QUANTILES, 3).tolist(), "lgd": m.lgd.tolist()})
    shutil.rmtree(out / "replay", ignore_errors=True)
    publish_replay(obs, clim, out)


def publish_past(obs: Observations, clim: Climatology, out: Path, days: list[date] | None = None) -> None:
    """A few past issue dates in full, so that the monsoon pages can be seen all year round."""
    for d in days or past.dates():
        publish_live(past.make(d, obs, clim), obs, clim, out / "past" / d.isoformat(), today=False)


def static_stamp() -> str:
    """Changes whenever the model, the texts or this file change, so the static files are rebuilt."""
    here = Path(__file__)
    files = [MODEL_DIR / "skill_report.json", PROCESSED_DIR / "hindcast.npz", PROCESSED_DIR / "advice_record.json", past.WHY, here,
             *(CONFIG_DIR / f"{n}.yaml" for n in ("advisory_rules", "crop_params", "messages"))]
    return "|".join(f"{p.name}:{p.stat().st_size}:{int(p.stat().st_mtime)}" for p in files)
