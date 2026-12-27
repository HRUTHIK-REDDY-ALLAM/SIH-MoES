"""The advice of 2 July 2026 for every mandal, crop, soil and stage: does it follow from the numbers shown next to it?"""

import json
import re
import string
from datetime import date

import pytest

from impact import advisory_engine as ae, water_balance as wb

CROPS = [(c, s) for c in wb.CROPS for s in wb.SOILS]


@pytest.fixture(scope="module")
def mandals(published):
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((published / "mandal").glob("*.json"))]


def test_every_place_gets_its_own_advice(mandals):
    assert len(mandals) == 588 and sum(len(m["villages"]) for m in mandals) == 12769
    for m in mandals:
        for here in (m["here"], *m["villages"]):
            assert len(here["main"]) == len(here["extra"]) == len(CROPS) * len(ae.STAGES)


def test_sowing_advice_follows_from_rain_and_survival(mandals):
    from backend import advice as ad
    from impact.sowing import COMBOS

    seen = set()
    for m in mandals:
        for village in (None, *m["villages"][:3]):
            p = ad.Place(m, village)
            for crop, soil in CROPS:
                rule, extra = ad.rules(p, crop, soil, "not_sown")
                if crop in wb.RAINFED:
                    enough = p.here["rain14"] >= wb.crop_params()["soils"][soil]["sowing_rain_mm"]
                    alive = p.here["survival"][COMBOS.index((crop, soil))] >= 75
                    closing = crop in ("soybean", "greengram")                         # windows that end on 7 and 5 July
                    want = "wait_rain" if not enough else "sow_now" if alive else "last_days" if closing else "wait_dry"
                    assert rule == want, (m["name"], crop, soil)
                assert (extra == "heavy_rain") == (p.here["p"]["heavy"][0] >= 20)
                seen.add(rule)
    assert {"wait_rain", "wait_dry", "last_days", "paddy_go", "paddy_wait"} <= seen     # the day has all kinds of advice


def test_advice_for_standing_crops_follows_from_the_chances(mandals):
    from backend import advice as ad

    for m in mandals:
        p, q = ad.Place(m), m["here"]["p"]
        dry, heavy = q["dry"][0] >= 40 or q["long_dry"][0] >= 20, q["heavy"][0] >= 20
        for i, soil in enumerate(wb.SOILS):
            assert ad.rules(p, "cotton", soil, "initial")[0] == ("seedling_dry" if dry else "heavy_rain" if heavy else "crop_ok")
            thirsty = m["here"]["water"][i] < 50
            assert ad.rules(p, "cotton", soil, "mid")[0] == (("crop_irrigate" if thirsty else "crop_conserve") if dry else "heavy_rain" if heavy else "crop_ok")
            assert ad.rules(p, "paddy", soil, "development")[0] == ("paddy_dry" if dry else "heavy_rain" if heavy else "crop_ok")
            assert ad.rules(p, "maize", soil, "late")[0] == ("harvest_rain" if heavy else "harvest_dry" if q["dry"][0] >= 50 else "crop_ok")
            assert ad.rules(p, "maize", soil, "harvested") == ("harvested", None)


@pytest.mark.parametrize("day, crop, rule", [
    (date(2026, 12, 27), "cotton", "off_season"), (date(2026, 4, 1), "paddy", "off_season"), (date(2026, 5, 20), "cotton", "prepare"),
    (date(2026, 7, 25), "cotton", "switch_crop"), (date(2026, 9, 20), "cotton", "wait_rabi"), (date(2026, 10, 16), "cotton", "off_season")])
def test_the_calendar_decides_outside_the_sowing_window(day, crop, rule):
    import numpy as np

    calm = np.zeros((4, 3))
    s = ae.State(day, calm, calm[0], calm[0], np.full(3, 200.0), {x: np.ones(3) for x in wb.SOILS}, None)
    main, extra = ae.decide(s, crop, "light", "not_sown")
    assert {ae.RULES[k] for k in main} == {rule} and set(extra) == {ae.NONE}


# --- Texts -----------------------------------------------------------------------------------------------------------

def blanks(text):
    return sorted({f for _, f, _, _ in string.Formatter().parse(text) if f})


def test_every_text_exists_in_three_languages_with_the_same_numbers():
    from backend.advice import texts

    rules = [t for r in ae.config()["rules"].values() for t in (r["title"], r["text"], *r["do"])]
    fixed = [texts()[k] for k in ("sms", "head", "note", "more", "stop")] + list(texts()["replies"].values())
    for t in rules + fixed:
        assert set(t) == set(ae.LANGS), t
        assert re.search("[\u0c00-\u0c7f]", t["te"]) and re.search("[\u0900-\u097f]", t["hi"]), t
        assert not re.search("[\u0c00-\u0c7f]", t["hi"] + t["en"]) and not re.search("[\u0900-\u0963]", t["te"] + t["en"]), t
    for r in ae.config()["rules"].values():
        for t in (r["title"], *r["do"]):
            assert blanks(t["en"]) == blanks(t["te"]) == blanks(t["hi"]), t
        assert set(blanks(r["text"]["en"])) >= set(blanks(r["text"]["te"])) == set(blanks(r["text"]["hi"])) or blanks(r["text"]["te"]) == blanks(r["text"]["hi"])
        assert r["source"] and set(r["source"]) <= set(ae.config()["sources"])


@pytest.mark.parametrize("lang", ae.LANGS)
def test_messages_are_complete_and_short(mandals, lang):
    from backend import advice as ad

    longest = 0
    for n, m in enumerate(mandals):
        p = ad.Place(m, m["villages"][n % len(m["villages"])] if m["villages"] and n % 2 else None)
        for k, (crop, soil) in enumerate(CROPS):
            sown = (None, date(2026, 6, 20), date(2026, 3, 10), date(2025, 9, 1))[(n + k) % 4]
            a = ad.advice(p, crop, soil, sown, lang)
            sms, letter = ad.sms(p, a, lang), ad.letter(p, a, lang, "https://varsha.example/farmer/?m=1")
            for text in (sms, letter):
                assert not re.search(r"[{}]|\b(None|nan|undefined)\b", text), text
            assert p.name(lang) in sms and p.name(lang) in letter
            longest = max(longest, ad.parts(sms))
            assert len(letter) < 1600                                                     # Twilio's limit for one WhatsApp message
    assert longest <= {"en": 3, "te": 6, "hi": 6}[lang], longest


def test_sms_parts_are_counted_like_the_network_does():
    from backend.advice import parts

    assert [parts("a" * n) for n in (160, 161, 306, 307)] == [1, 2, 2, 3]
    assert [parts("వ" * n) for n in (70, 71, 134, 135)] == [1, 2, 2, 3]
    assert [parts("[" + "a" * n) for n in (158, 159)] == [1, 2]                            # "Shankarampet[A]": brackets count twice


def test_place_names_in_hindi_script():
    from backend.advice import hindi_name

    for te, hi in (("హన్వాడ", "हन्वाडा"), ("సిద్దిపేట", "सिद्दिपेट"), ("ఆదిలాబాద్", "आदिलाबाद"), ("వరంగల్", "वरंगल")):
        assert hindi_name(te) == hi
