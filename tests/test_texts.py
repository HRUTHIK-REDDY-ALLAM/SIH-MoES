"""The website's texts: the same keys and blanks in English, Telugu and Hindi, and nothing empty."""

import re

import pytest
from test_parity import node, pytestmark  # noqa: F401


def flat(x, at=""):
    if isinstance(x, dict):
        return {k: v for key, y in x.items() for k, v in flat(y, f"{at}.{key}").items()}
    if isinstance(x, list):
        return {k: v for i, y in enumerate(x) for k, v in flat(y, f"{at}.{i}").items()}
    return {at: x}


@pytest.fixture(scope="module")
def site():
    return {lang: flat(t) for lang, t in node("texts", {}).items()}


def test_same_texts_in_every_language(site):
    assert len(site["en"]) > 380
    assert set(site["en"]) == set(site["te"]) == set(site["hi"])


def test_same_blanks_in_every_language(site):
    for key, en in site["en"].items():
        want = sorted(re.findall(r"\{\w+\}", str(en)))
        for lang in ("te", "hi"):
            assert sorted(re.findall(r"\{\w+\}", str(site[lang][key]))) == want, (lang, key)


def test_no_text_is_empty_or_in_the_wrong_script(site):
    for lang, wrong in (("en", "[\u0900-\u0963\u0966-\u0d7f]"), ("te", "[\u0900-\u0963\u0966-\u097f]"), ("hi", "[\u0c00-\u0c7f]")):
        for key, text in site[lang].items():
            assert str(text).strip(), (lang, key)
            if "lang" not in key.lower():                                                  # language names are written in their own script
                assert not re.search(wrong, str(text)), (lang, key, text)
