"""
Varsha: the advice for one place, crop and sowing date, read from the published files.

The website does the same in frontend/app/lib/advice.js, and tests/test_parity.py checks
that both give the same words.
"""

from __future__ import annotations

import json
import string
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

from backend.publish import CHARS, public_dir
from data.paths import CONFIG_DIR
from impact import advisory_engine as ae, sowing, water_balance as wb

NO_EXTRA = "_"
GSM7 = set("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà")
GSM7_PAIRS = set("^{}\\[~]|€")                                                  # also allowed, but they take the room of two letters


class NoSuchDay(Exception):
    """Raised for a past date whose forecast is not published."""


class NoForecast(Exception):
    """Nothing has been published yet."""


@lru_cache(maxsize=700)
def _read(path: str, _stamp: int) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


_past: ContextVar[date | None] = ContextVar("past", default=None)


@contextmanager
def looking_back(day: date | None):
    """Answer as on a past issue date (one of those in latest.json: past)."""
    if day and not (public_dir() / "past" / day.isoformat() / "latest.json").exists():
        raise NoSuchDay(day)
    token = _past.set(day)
    try:
        yield
    finally:
        _past.reset(token)


def viewing() -> date | None:
    return _past.get()


def published(name: str) -> dict:
    day = viewing()
    p = public_dir() / (f"past/{day.isoformat()}/{name}" if day and name.startswith(("latest", "map", "mandal/")) else name)
    try:
        return _read(str(p), p.stat().st_mtime_ns)
    except FileNotFoundError as e:
        raise NoForecast(name) from e


@lru_cache(maxsize=1)
def texts() -> dict:
    return yaml.safe_load((CONFIG_DIR / "messages.yaml").read_text(encoding="utf-8"))


_SHORT = {0x0C0E: 0x090F, 0x0C12: 0x0913, 0x0C46: 0x0947, 0x0C4A: 0x094B, 0x0C31: 0x0930, 0x0C33: 0x0932, 0x200C: None}
_TO_HINDI = {**{c: c - 0x300 for c in range(0x0C00, 0x0C70)}, **_SHORT}


def hindi_name(te: str) -> str:
    """
    A Telugu place name in Devanagari. Both scripts share one letter order in Unicode; only word
    endings differ: Hindi drops a final virama, and final short a and i, which Telugu sounds, are written long.
    """
    def word(w: str) -> str:
        bare = w.rstrip(")")
        if bare.endswith("్"):
            bare = bare[:-1]
        elif bare.endswith("ం"):
            bare = bare[:-1] + "మ"
        elif bare.endswith("ి"):
            bare = bare[:-1] + "ీ"
        elif "క" <= bare[-1:] <= "హ" and not bare.endswith(("పేట", "గామ")):
            bare += "ా"
        return (bare + ")" * w.count(")")).translate(_TO_HINDI) if w.strip("()") else w

    return " ".join(word(w) for w in te.split(" "))


@dataclass
class Place:
    mandal: dict
    village: dict | None = None

    @property
    def here(self) -> dict:
        return self.village or self.mandal["here"]

    @property
    def soil(self) -> str:
        return (self.village or self.mandal)["soil"]

    @property
    def issue(self) -> date:
        return date.fromisoformat(self.mandal["issue"])

    def name(self, lang: str) -> str:
        if self.village:
            return self.village["name"]
        te = self.mandal["te"]
        return te if lang == "te" and te else hindi_name(te) if lang == "hi" and te else self.mandal["name"]


def place(lgd: int, village: int | None = None) -> Place | None:
    try:
        m = published(f"mandal/{int(lgd)}.json")
    except NoForecast:
        published("latest.json")                              # no forecast at all: let the caller say so
        return None
    v = next((x for x in m["villages"] if x["code"] == village), None) if village else None
    return None if village and v is None else Place(m, v)


def stage_on(crop: str, sown: date | None, day: date) -> str:
    return "not_sown" if sown is None or sown > day else wb.crop_stage(crop, (day - sown).days)


def rules(p: Place, crop: str, soil: str, stage: str) -> tuple[str, str | None]:
    k = (list(wb.CROPS).index(crop) * len(wb.SOILS) + list(wb.SOILS).index(soil)) * len(ae.STAGES) + ae.STAGES.index(stage)
    main, extra = p.here["main"][k], p.here["extra"][k]
    return ae.RULES[CHARS.index(main)], None if extra == NO_EXTRA else ae.RULES[CHARS.index(extra)]


def numbers(p: Place, crop: str, soil: str) -> dict:
    """The figures a text may quote, all from the published files."""
    h, onset = p.here, p.mandal["onset"]
    alive = h["survival"][sowing.COMBOS.index((crop, soil))] if h.get("survival") and crop in wb.RAINFED else None
    return {
        "p_dry1": h["p"]["dry"][0], "p_dry2": h["p"]["dry"][1], "u_dry2": h["usual"]["dry"][1],
        "p_heavy1": h["p"]["heavy"][0], "u_heavy1": h["usual"]["heavy"][0], "rain14": h["rain14"], "survival": alive,
        "spell": h["longest"][2], "soil_water": h["water"][list(wb.SOILS).index(soil)],
        "false_rate": onset["false_rate"], "usual_onset": date.fromisoformat(onset["usual"][1])}


def advice(p: Place, crop: str, soil: str | None, sown: date | None, lang: str) -> dict:
    """{crop, soil, stage, main, extra, values}: main and extra are rendered rules."""
    soil = soil or p.soil
    stage = stage_on(crop, sown, p.issue)
    main, extra = rules(p, crop, soil, stage)
    v = ae.values(crop, soil, p.issue, numbers(p, crop, soil), lang)
    return {"crop": crop, "soil": soil, "stage": stage, "values": v,
            "main": ae.render(main, v, lang), "extra": ae.render(extra, v, lang) if extra else None}


# --- Message texts --------------------------------------------------------------------------

def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def sms_values(p: Place, a: dict, lang: str) -> dict:
    name = _cap(a["values"]["crop"])
    return {**a["values"], "place": p.name(lang), "date": ae.format_day(p.issue, lang), "Crop": name}


def sms_template(rule: str, lang: str) -> str:
    """
    The SMS for a rule with its placeholders still in it. Indian telecom rules (DLT) want every
    template registered in advance, so the same function fills messages and prints templates.
    """
    r = ae.config()["rules"][rule]
    text = r["text"][lang]
    text = "{Crop}" + text[6:] if text.startswith("{crop}") else text
    title = r["title"][lang]
    title = "{Crop}" + title[6:] if title.startswith("{crop}") else title
    s = texts()["sms"][lang].replace("{crop}", "{Crop}").replace("{title}", title).replace("{text}", text)
    return " ".join(s.replace("{action}", r["do"][0][lang] if r["do"] else "").split())


def sms(p: Place, a: dict, lang: str) -> str:
    return sms_template(a["main"]["rule"], lang).format_map(sms_values(p, a, lang))


def placeholders(template: str) -> list[str]:
    """Names of the blanks, in order of appearance."""
    return [f for _, f, _, _ in string.Formatter().parse(template) if f]


def letter(p: Place, a: dict, lang: str, url: str, note: str | None = None, stop: bool = True) -> str:
    """The long form, for WhatsApp and for sharing."""
    t = texts()
    lines = [t["head"][lang].format(place=p.name(lang), date=ae.format_day(p.issue, lang)), ""]
    for x in (a["main"], a["extra"]):
        if x:
            head = f"{_cap(a['values']['crop'])}: {x['title']}" if x is a["main"] else x["title"]
            lines += [f"*{head}*", x["text"], *(f"• {d}" for d in x["do"]), ""]
    if note:
        lines += [t["note"][lang].format(note=note), ""]
    lines += [t["more"][lang].format(url=url)] + ([t["stop"][lang]] if stop else [])
    return "\n".join(lines)


def parts(body: str) -> int:
    """How many SMS a text needs. Telugu and Hindi use 16-bit letters: 70 in one SMS, 67 in each part of a longer one."""
    if all(c in GSM7 or c in GSM7_PAIRS for c in body):
        n = len(body) + sum(c in GSM7_PAIRS for c in body)
        return 1 if n <= 160 else -(-n // 153)
    n = len(body.encode("utf-16-le")) // 2
    return 1 if n <= 70 else -(-n // 67)
