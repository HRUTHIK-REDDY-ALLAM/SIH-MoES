"""
The forecast the tests run on: 2 July 2026, rebuilt from the committed hindcast of real observations and
real ensemble runs, and published the way the daily run does it. Nothing is downloaded and nothing is made up.
"""

from __future__ import annotations

import importlib
import pkgutil
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from functools import partial
from pathlib import Path

ROOT = Path(__file__).parents[1]
TODAY, EARLIER = date(2026, 7, 2), date(2026, 6, 11)


def strict_zip() -> None:
    """In the tests, zip() in our own code refuses lists of different lengths instead of dropping the rest."""
    for package in ("data", "impact", "models", "backend"):
        for m in pkgutil.iter_modules([str(ROOT / package)], f"{package}."):
            importlib.import_module(m.name).zip = partial(zip, strict=True)


def part(which: str) -> None:
    strict_zip()
    from backend import publish
    from data import observations
    from models import past
    from models.climatology import Climatology

    obs = observations.load(include_recent=False)
    clim, out = Climatology(obs), publish.public_dir()
    if which == "today":
        publish.publish_live(past.make(TODAY, obs, clim), obs, clim, out)
    elif which == "earlier":
        publish.publish_past(obs, clim, out, [EARLIER])
    else:
        publish.publish_static(obs, clim, out)


def everything() -> None:
    from backend import publish

    with ProcessPoolExecutor(3) as pool:
        list(pool.map(part, ("today", "earlier", "names and texts")))
    now = f"{TODAY.isoformat()}T13:30:00+00:00"
    publish.write(publish.public_dir() / "status.json", {"started": now, "ok": True, "steps": [], "issue": TODAY.isoformat(), "finished": now})
