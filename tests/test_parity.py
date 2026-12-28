"""The website (JavaScript) and the message service (Python) must give the same advice in the same words."""

import json
import shutil
import subprocess
from datetime import date
from pathlib import Path

import pytest

from impact import advisory_engine as ae, water_balance as wb

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")


def node(what: str, data: dict) -> dict:
    r = subprocess.run(["node", str(Path(__file__).parent / "js" / "run.mjs"), what], input=json.dumps(data), capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout)


def test_same_advice_on_the_website_and_in_messages(published):
    from backend import advice as ad

    mandals = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((published / "mandal").glob("*.json"))]
    sown = (None, date(2026, 6, 20), date(2026, 7, 2), date(2026, 4, 15), date(2026, 3, 1), date(2025, 9, 1), date(2026, 7, 9))
    cases, want = [], []
    for n in range(7 * len(mandals)):                                                      # different steps, so that everything meets everything
        m = mandals[n % len(mandals)]
        village = m["villages"][n % len(m["villages"])] if m["villages"] and n % 3 else None
        crop, lang, day = wb.CROPS[n % 6], ae.LANGS[n // 2 % 3], sown[(n + n // len(mandals)) % 7]
        soil = (None, "light", "heavy")[n // 5 % 3]
        p = ad.Place(m, village)
        a = ad.advice(p, crop, soil, day, lang)
        cases.append({"m": m["lgd"], "v": village and village["code"], "crop": crop, "soil": soil, "sown": day and day.isoformat(), "lang": lang})
        want.append([a["main"]["rule"], a["extra"] and a["extra"]["rule"], a["stage"], p.name(lang), ad.letter(p, a, lang, "https://x.example/", stop=False)])
    got = node("advice", {"folder": published.as_posix(), "cases": cases})["answers"]
    different = [(c, w, g) for c, w, g in zip(cases, want, got) if w != g]
    assert not different, different[:2]
    assert len({w[0] for w in want}) >= 12                                                 # the sample covers most rules
