"""What farmers really write: any order, any spelling, three scripts."""

from datetime import date

import pytest

TODAY = date(2026, 7, 2)
HANWADA = 5226


@pytest.fixture(scope="module", autouse=True)
def names(published):
    return published


def read(text):
    from backend.understand import understand

    u = understand(text, TODAY)
    return {k: v for k, v in u.__dict__.items() if v not in (None, [])}


@pytest.mark.parametrize("text, want", [
    ("HANWADA COTTON", dict(lgd=HANWADA, crop="cotton")),
    ("hanwada", dict(lgd=HANWADA)),
    ("హన్వాడ పత్తి", dict(lgd=HANWADA, crop="cotton", lang="te")),
    ("HANWADA कपास", dict(lgd=HANWADA, crop="cotton", lang="hi")),
    ("Hanwada mandal lo patti", dict(lgd=HANWADA, crop="cotton")),
    ("hanvada kapas", dict(lgd=HANWADA, crop="cotton")),
    ("5226 COTTON BLACK SOWN 20/6 TE", dict(lgd=HANWADA, crop="cotton", soil="heavy", sown=date(2026, 6, 20), lang="te")),
    ("VARSHA 5226 MAIZE RED ENGLISH", dict(lgd=HANWADA, crop="maize", soil="light", lang="en")),
    ("sown 5-6-2026 hanwada maize", dict(lgd=HANWADA, crop="maize", sown=date(2026, 6, 5))),
    ("green gram on black soil in nirmal", dict(crop="greengram", soil="heavy")),
    ("వరంగల్ మొక్కజొన్న", dict(crop="maize", lang="te")),
    ("जगित्याल कपास", dict(lgd=5013, crop="cotton", lang="hi")),
    ("आदिलाबाद रूरल सोयाबीन", dict(lgd=7142, crop="soybean", lang="hi")),
])
def test_place_crop_and_field(text, want):
    got = read(text)
    assert got.get("lgd"), got
    assert {k: got.get(k) for k in want} == want


@pytest.mark.parametrize("text, want", [
    ("STOP", "stop"), ("stop please", "stop"), ("ఆపండి", "stop"), ("बंद", "stop"),
    ("help", "help"), ("?", "help"), ("", "help"), ("hello there", "help"), ("asdfgh", "help"),
    ("advice", "advice"), ("సలహా", "advice"), ("telugu", "advice"), ("ENGLISH", "advice")])
def test_commands(text, want):
    assert read(text)["command"] == want


@pytest.mark.parametrize("text, rained, mm, day", [
    ("RAIN 12", True, 12, TODAY), ("rain 12mm", True, 12, TODAY), ("RAIN 2 CM", True, 20, TODAY), ("varsham 15.5", True, 15.5, TODAY),
    ("NO RAIN", False, None, TODAY), ("rain 0", False, 0, TODAY), ("no rain yesterday", False, None, date(2026, 7, 1)),
    ("వర్షం పడలేదు", False, None, TODAY), ("నిన్న వర్షం 25 మి.మీ", True, 25, date(2026, 7, 1)), ("कल बारिश नहीं", False, None, date(2026, 7, 1)),
    ("rain on 28/6 12 mm", True, 12, date(2026, 6, 28)), ("rain", True, None, TODAY), ("5226 RAIN 12", True, 12, TODAY)])
def test_rain_reports(text, rained, mm, day):
    got = read(text)
    assert (got["command"], got["rained"], got.get("mm"), got["day"]) == ("rain", rained, mm, day)


def test_a_number_that_cannot_be_rain_is_left_out():
    assert read("RAIN 900").get("mm") is None


def test_a_name_that_exists_twice_is_asked_back():
    got = read("kothapalli cotton")
    assert "lgd" not in got and 2 <= len(got["options"]) <= 4 and got["crop"] == "cotton"
    code, label = got["options"][0]
    assert read(str(code)).get("lgd") and "," in label


def test_village_and_mandal_together_are_clear():
    from backend.advice import place

    got = read("ammapur thanda hanwada rice")
    p = place(got["lgd"], got["village"])
    assert p.mandal["name"] == "Hanwada" and "Ammapur" in p.village["name"] and got["crop"] == "paddy"


def test_every_mandal_is_found_by_its_own_name(published):
    """In English and in Telugu; where a name exists twice, the farmer is asked."""
    from backend.advice import published as file
    from backend.understand import find_place

    missed = []
    for lgd, name, te, _ in file("search.json")["mandals"]:
        for text in (name.lower(), te):
            mandal, _, options = find_place(text)
            if mandal != lgd and lgd not in [c for c, _ in options]:
                missed.append((name, te, mandal, options))
    assert len(missed) <= 5, missed[:10]


def test_what_the_website_writes_is_understood(published):
    from backend.advice import published as file
    from backend.messages import join_text
    from backend.understand import understand

    some = file("search.json")["mandals"][::25]
    for n, (lgd, *_rest) in enumerate(some):
        crop, soil, lang = ("cotton", "redgram", "maize", "soybean", "greengram", "paddy")[n % 6], ("light", "heavy")[n % 2], ("en", "te", "hi")[n % 3]
        sown = date(2026, 6, 20) if n % 4 else None
        u = understand(join_text(lgd, None, crop, soil, sown, lang), TODAY)
        assert (u.lgd, u.crop, u.soil, u.sown, u.lang, u.command) == (lgd, crop, soil, sown, lang, None)
