"""
Varsha: the expert system. Forecast + soil water + crop calendar -> one clear advice.

Rules, thresholds, texts and sources live in config/advisory_rules.yaml; this file
only decides which rule applies. `decide` works on all mandals at once, for live
forecasts and for past seasons alike, so every rule can be scored on what really
happened (`track_record`).

A rule never fires on a feeling: `values` returns the numbers behind it, and the
texts quote them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache

import numpy as np
import yaml

from data.paths import CONFIG_DIR
from impact import sowing, water_balance as wb

LANGS = ("en", "te", "hi")
STAGES = ("not_sown", "initial", "development", "mid", "late", "harvested")


@lru_cache(maxsize=1)
def config() -> dict:
    with open(CONFIG_DIR / "advisory_rules.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


RULES = tuple(config()["rules"])
T = config()["thresholds"]
NONE = -1


@dataclass
class State:
    """What the rules look at, for every mandal on one issue date. Probabilities are 0-1."""

    issue: date
    dry: np.ndarray                      # [week, mandal]
    long_dry: np.ndarray                 # [mandal], week 1
    heavy: np.ndarray                    # [mandal], week 1
    rain14: np.ndarray                   # [mandal] mm
    root_zone: dict[str, np.ndarray]     # soil -> [mandal]
    survival: np.ndarray | None          # [crop x soil, mandal], June and July only


def state_of(f) -> State:
    """From a models.forecast.Forecast."""
    return State(f.issue, f.p["dry"], f.p["long_dry"][0], f.p["heavy"][0], f.rain14, f.root_zone, f.survival)


def _code(rule: str) -> int:
    return RULES.index(rule)


def late_crops(crop: str, issue: date) -> list[str]:
    """Crops that can still be sown when the planned one no longer can."""
    c = config()["late_crops"]
    options = (c["until_jul_31"] if issue <= date(issue.year, 7, 31) else
               c["until_aug_20"] if issue <= date(issue.year, 8, 20) else [])
    return [x for x in options if x != crop]


def decide(s: State, crop: str, soil: str, stage: str) -> tuple[np.ndarray, np.ndarray]:
    """(main, extra) rule codes for every mandal; NONE where there is no extra advice."""
    M = len(s.rain14)
    main = np.full(M, _code("crop_ok"))
    dry = (s.dry[0] >= T["dry"]) | (s.long_dry >= T["long_dry"])
    heavy = s.heavy >= T["heavy"]
    d = s.issue
    first, last = wb.sowing_window(crop, d.year)

    if stage == "harvested":
        return np.full(M, _code("harvested")), np.full(M, NONE)

    if stage == "not_sown":
        extra = np.where(heavy, _code("heavy_rain"), NONE)
        if d < date(d.year, 5, 15) or d > date(d.year, 10, 15):
            return np.full(M, _code("off_season")), extra
        if d < first:
            return np.full(M, _code("prepare")), extra
        if d > last:
            rule = "switch_crop" if late_crops(crop, d) else "wait_rabi"
            return np.full(M, _code(rule)), extra
        if crop not in wb.RAINFED:                                              # paddy: water decides, not rain alone
            return np.where(dry, _code("paddy_wait"), _code("paddy_go")), extra
        need = wb.crop_params()["soils"][soil]["sowing_rain_mm"]
        alive = s.survival[sowing.COMBOS.index((crop, soil))]
        risky = "last_days" if (last - d).days <= T["last_days"] else "wait_dry"
        main = np.where(s.rain14 < need, _code("wait_rain"),
                        np.where(alive >= sowing.SOW_AT, _code("sow_now"), _code(risky)))
        return main, extra

    if stage == "late":
        main = np.where(s.dry[0] >= T["harvest_dry"], _code("harvest_dry"), main)
        main = np.where(heavy, _code("harvest_rain"), main)
    elif crop not in wb.RAINFED:
        main = np.where(dry, _code("paddy_dry"), main)
    elif stage == "initial":
        main = np.where(dry, _code("seedling_dry"), main)
    else:
        thirsty = s.root_zone[soil] < T["dry_soil"]
        main = np.where(dry, np.where(thirsty, _code("crop_irrigate"), _code("crop_conserve")), main)
    if stage != "late":
        main = np.where(heavy & ~dry, _code("heavy_rain"), main)
    later = (s.dry[1] >= T["dry"]) & ~dry & (stage != "late")
    extra = np.where(heavy & dry & (stage != "late"), _code("heavy_rain"), np.where(later, _code("dry_later"), NONE))
    return main, extra


# --- Texts ----------------------------------------------------------------------------------

def format_day(d: date, lang: str) -> str:
    return f"{d.day} {config()['months'][lang][d.month - 1]}"


def crop_name(crop: str, lang: str) -> str:
    c = wb.crop_params()["crops"].get(crop)
    name = c["name"][lang] if c else config()["crop_names"][crop][lang]
    return name.lower() if lang == "en" else name


def values(crop: str, soil: str, issue: date, numbers: dict, lang: str) -> dict:
    """
    Everything a text may quote. `numbers` holds this mandal's own figures (whole percent or mm):
    p_dry1 p_dry2 u_dry2 p_heavy1 u_heavy1 rain14 survival spell soil_water false_rate usual_onset (a date)
    """
    first, last = wb.sowing_window(crop, issue.year)
    if issue > date(issue.year, 10, 15):
        first, last = wb.sowing_window(crop, issue.year + 1)
    # The name of an alternative crop never starts a sentence, so lower case is right in English.
    alternatives = ", ".join(crop_name(x, lang) for x in late_crops(crop, max(issue, last)))
    out = {**numbers, "crop": crop_name(crop, lang), "start": format_day(first, lang), "end": format_day(last, lang),
           "need": wb.crop_params()["soils"][soil]["sowing_rain_mm"], "alternatives": alternatives}
    if isinstance(out.get("usual_onset"), date):
        out["usual_onset"] = format_day(out["usual_onset"], lang)
    return out


def render(rule: str, v: dict, lang: str) -> dict:
    """{title, text, do} in one language, with the numbers filled in."""
    r = config()["rules"][rule]

    def fill(t: dict) -> str:
        s = t[lang].format_map(v)
        return s[:1].upper() + s[1:]

    return {"rule": rule, "level": r["level"], "title": fill(r["title"]), "text": fill(r["text"]), "do": [fill(x) for x in r["do"]]}


# --- Did the advice come true? -----------------------------------------------------------------

def applies(rule: str, crop: str, stage: str) -> bool:
    """Could this rule be given for this crop and stage at all?"""
    rainfed, growing = crop in wb.RAINFED, stage in ("initial", "development", "mid")
    return {
        "wait_rain": rainfed and stage == "not_sown", "wait_dry": rainfed and stage == "not_sown",
        "last_days": rainfed and stage == "not_sown", "sow_now": rainfed and stage == "not_sown",
        "paddy_go": not rainfed and stage == "not_sown", "paddy_wait": not rainfed and stage == "not_sown",
        "seedling_dry": rainfed and stage == "initial", "crop_irrigate": rainfed and stage in ("development", "mid"),
        "crop_conserve": rainfed and stage in ("development", "mid"), "paddy_dry": not rainfed and growing,
        "heavy_rain": growing or stage == "not_sown", "harvest_rain": stage == "late", "harvest_dry": stage == "late",
        "crop_ok": growing or stage == "late", "dry_later": growing,
    }.get(rule, False)


def track_record(states: list[State], seen: list[dict]) -> dict:
    """
    Score each rule on past issue dates.

    seen  per issue date: dry [week, mandal], heavy [week, mandal] (0/1, NaN unknown),
          alive [crop x soil, mandal] or None, soil [mandal] "heavy"/"light" (each mandal on its own main soil)
    Returns {rule: {given, right, usual}}: how often it was given, how often it was right, and how often
    the same thing happened on every date, crop and stage for which the rule exists.
    """
    n = dict.fromkeys(RULES, 0)
    hit, base, base_n = (dict.fromkeys(RULES, 0.0) for _ in range(3))
    for s, o in zip(states, seen):
        month = s.issue.month
        for crop in wb.CROPS:
            for stage in STAGES[:-1]:
                first, last = wb.sowing_window(crop, s.issue.year)
                stages = wb.crop_params()["crops"][crop]["stages"]
                ends = np.cumsum(list(stages.values()))
                lo, hi = ({"not_sown": (0, 0)} | {k: (int(e - v), int(e)) for (k, v), e in zip(stages.items(), ends)})[stage]
                if stage == "not_sown":
                    if not first <= s.issue <= last:
                        continue
                elif not first + timedelta(days=lo) <= s.issue <= last + timedelta(days=hi) or month > 10:
                    continue                                                       # no field is at this stage on this date
                main, extra = (np.empty_like(o["soil_code"]) for _ in range(2))
                for code, soil in enumerate(wb.SOILS):
                    m, e = decide(s, crop, soil, stage)
                    k = o["soil_code"] == code
                    main[k], extra[k] = m[k], e[k]
                calm = 1 - np.maximum(o["dry"][0], o["heavy"][0])
                truth = {"dry1": o["dry"][0], "dry2": o["dry"][1], "heavy1": o["heavy"][0], "calm": calm}
                if stage == "not_sown" and crop in wb.RAINFED and o["alive"] is not None:
                    j = [sowing.COMBOS.index((crop, soil)) for soil in wb.SOILS]
                    alive = np.where(o["soil_code"] == 0, o["alive"][j[0]], o["alive"][j[1]])
                    truth.update(alive=alive, lost=1 - alive)
                for r in RULES:
                    y = truth.get(config()["rules"][r].get("check"))
                    if y is None or not applies(r, crop, stage):
                        continue
                    k, ok = (main == _code(r)) | (extra == _code(r)), np.isfinite(y)
                    n[r] += int((k & ok).sum())
                    hit[r] += float(y[k & ok].sum())
                    base[r] += float(y[ok].sum())
                    base_n[r] += int(ok.sum())
    return {r: {"given": n[r], "right": round(hit[r] / n[r], 3), "usual": round(base[r] / base_n[r], 3)} for r in RULES if n[r] >= 300}
