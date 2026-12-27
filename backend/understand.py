"""
Varsha: read what a farmer writes in an SMS or WhatsApp message.

"HANWADA COTTON", "హన్వాడ పత్తి", "5226 COTTON BLACK SOWN 20/6" (what the website's button
writes), "RAIN 12", "NO RAIN YESTERDAY", "HANWADA RAIN 2 CM", "STOP". Word lists are in config/messages.yaml.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache

from backend.advice import published, texts

DATE = re.compile(r"\b(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{2,4}))?\b")
SLASH_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")              # in a rain report 15.5 and 5-10 are amounts
NUMBER = re.compile(r"\d+(?:\.\d+)?")


@dataclass
class Understood:
    command: str | None = None                       # stop, help, advice, rain
    rained: bool | None = None
    mm: float | None = None
    day: date | None = None                          # of the rain
    lang: str | None = None
    crop: str | None = None
    soil: str | None = None
    sown: date | None = None
    lgd: int | None = None
    village: int | None = None
    options: list[tuple[int, str]] = field(default_factory=list)      # several places have this name


def _clean(s: str) -> str:
    return " ".join(re.sub(r"[^\w\s?./\-\u0900-\u097F\u0C00-\u0C7F]", " ", s.lower()).split())


# Devanagari and Telugu letters sit in the same order in Unicode, so names in Hindi script can be compared too.
_TO_TELUGU = {c: c + 0x300 for c in range(0x0900, 0x0970)}


def key(s: str) -> str:
    """Spelling-tolerant form of a place name: Kothapally, Kothapalli and Kotapalle meet in the middle."""
    s = re.sub(r"\(.*?\)", "", s.lower()).translate(_TO_TELUGU)
    s = re.sub(r"[^a-z\u0C00-\u0C7F]", "", s)
    for a, b in (("palle", "palli"), ("pally", "palli"), ("pet$", "peta"), ("oo", "u"), ("ee", "i"), ("aa", "a"), ("w", "v"),
                 ("th", "t"), ("dh", "d"), ("bh", "b"), ("gh", "g"), ("kh", "k"), ("z", "j")):
        s = re.sub(a, b, s)
    return re.sub(r"(.)\1+", r"\1", s)


@lru_cache(maxsize=1)
def _names() -> tuple[dict, dict, dict, dict]:
    d = published("search.json")
    mandals, villages, label, home = {}, {}, {}, {}
    for lgd, name, te, district in d["mandals"]:
        label[lgd] = f"{name}, {district}"
        for n in (name, te):
            mandals.setdefault(key(n), []).append(lgd)
        for v, vname in d["villages"].get(str(lgd), []):
            label[v], home[v] = f"{vname}, {name}", lgd
            villages.setdefault(key(vname), []).append(v)
    return mandals, villages, label, home


def _take(text: str, words: list[str]) -> tuple[str, bool]:
    """Remove the longest matching word or phrase; says whether there was one."""
    for w in sorted(words, key=len, reverse=True):
        w = w.lower()
        t = re.sub(rf"(?:^|(?<=\s)){re.escape(w)}(?=\s|$)", " ", text)
        if t != text:
            return " ".join(t.split()), True
    return text, False


def _date(m: re.Match, today: date) -> date | None:
    d, mo, y = int(m[1]), int(m[2]), m[3]
    try:
        if y:
            return date(int(y) + (2000 if len(y) == 2 else 0), mo, d)
        this = date(today.year, mo, d)
        return this if this <= today else date(today.year - 1, mo, d)          # a sowing date lies in the past
    except ValueError:
        return None


def find_place(text: str) -> tuple[int | None, int | None, list[tuple[int, str]]]:
    """(mandal, village, options). Codes win, then exact names, then close spellings."""
    mandals, villages, label, home = _names()
    for n in re.findall(r"\b\d{4,6}\b", text):
        n = int(n)
        if n in home:
            return home[n], n, []
        if n in label:
            return n, None, []
    words = [w for w in re.sub(r"[\d./?\-]", " ", text).split() if len(w) > 1]
    whole = key("".join(words))
    if len(whole) < 3:
        return None, None, []
    # "village mandal" or "mandal village" names one village without doubt
    for i in range(1, len(words)):
        for a, b in ((words[:i], words[i:]), (words[i:], words[:i])):
            for v in villages.get(key("".join(a)), []):
                if home[v] in mandals.get(key("".join(b)), []):
                    return home[v], v, []
    found = [(m, None) for m in mandals.get(whole, [])] or [(home[v], v) for v in villages.get(whole, [])]
    if not found:
        for table, of in ((mandals, lambda c: (c, None)), (villages, lambda c: (home[c], c))):
            near = difflib.get_close_matches(whole, table, n=3, cutoff=0.84)
            if near:
                found = [of(c) for k in near for c in table[k]]
                break
    if len(found) == 1:
        return *found[0], []
    return None, None, [(v or m, label[v or m]) for m, v in found[:4]]


def understand(message: str, today: date) -> Understood:
    w, out, text = texts()["words"], Understood(), _clean(message)
    script = "te" if re.search(r"[\u0C00-\u0C7F]", text) else "hi" if re.search(r"[\u0900-\u097F]", text) else None

    if not text:
        return Understood(command="help")
    if _take(text, w["stop"])[1] and len(text.split()) <= 3:
        return Understood(command="stop", lang=script)
    text, sown_word = _take(text, w["sown"])
    m = (SLASH_DATE if _take(text, w["rain"])[1] else DATE).search(text)
    if m and (d := _date(m, today)):
        out.sown = d
        text = " ".join((text[:m.start()] + " " + text[m.end():]).split())
    for lang, words in w["lang"].items():
        text, hit = _take(text, words)
        if hit:
            out.lang = lang
    out.lang = out.lang or script
    for crop, words in w["crop"].items():
        text, hit = _take(text, words)
        if hit:
            out.crop = crop
            break
    for soil, words in w["soil"].items():
        text, hit = _take(text, words)
        if hit:
            out.soil = soil
            break
    text, rain = _take(text, w["rain"])
    if rain and out.crop is None:
        text = re.sub(r"(\d)([^\W\d_])", r"\1 \2", text)                       # 12mm -> 12 mm
        text, no = _take(text, w["negative"])
        text, yesterday = _take(text, w["yesterday"])
        recent = out.sown and today - timedelta(days=14) <= out.sown <= today
        out.day, out.sown = out.sown if recent else today - timedelta(days=yesterday), None
        text, cm = _take(text, w["cm"])
        text, _ = _take(text, w["mm"])
        amounts = [float(n) * (10 if cm else 1) for n in NUMBER.findall(text)]
        out.command, out.rained = "rain", not no
        if not no and (amounts := [x for x in amounts if x <= 500]):          # larger numbers are codes of places
            out.mm = round(amounts[0], 1)
            out.rained = out.mm > 0
        for x in w["filler"]:
            text, _ = _take(text, [x])
        out.lgd, out.village, _ = find_place(text)
        return out
    text, ask = _take(text, w["advice"])
    text, helped = _take(text, w["help"])
    for x in w["filler"]:
        text, _ = _take(text, [x])
    if text:
        out.lgd, out.village, out.options = find_place(text)
    if not (out.lgd or out.crop or out.sown or out.options or out.soil):
        # A language change arrives as a word of its own; anything else that says nothing gets help.
        out.command = "advice" if ask or (out.lang and not script and not text) else "help"
    return out
