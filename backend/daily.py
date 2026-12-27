"""
Varsha: the daily run.  python -m backend.daily

  1. rain      newest IMD grid and Telangana gauges
  2. drivers   ENSO, IOD, MJO, regional winds and moisture
  3. forecast  newest NOAA and ECMWF ensemble runs through the verified blend
  4. publish   JSON files for the website, the messages and other users
  5. messages  only with VARSHA_SEND=auto; otherwise officers approve first

A source that is down does not stop the run: the last known values are used, their
dates are published, and status.json says what happened.

Options: --date YYYY-MM-DD   forecast for a past day, from what was known then
         --offline           no downloads, use what is already on disk
         --out FOLDER        write the files somewhere else (for a static website)
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import time
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

from backend import publish
from data import drivers, observations

log = logging.getLogger("varsha.daily")
IST = timezone(timedelta(hours=5, minutes=30))
LOCK_MINUTES = 45


class Busy(Exception):
    """Another run is under way."""


def today() -> date:
    return datetime.now(IST).date()


@contextmanager
def _only_one():
    lock = observations.runtime_dir() / "daily.lock"
    if lock.exists() and time.time() - lock.stat().st_mtime > LOCK_MINUTES * 60:
        lock.unlink(missing_ok=True)                                        # left behind by a run that was killed
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as e:
        raise Busy("a daily run is already under way") from e
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield
    finally:
        lock.unlink(missing_ok=True)


def run(issue: date | None = None, offline: bool = False, out: Path | None = None, send: bool = True) -> dict:
    from models import forecast
    from models.climatology import Climatology

    out = out or publish.public_dir()
    steps: list[dict] = []
    status = {"started": datetime.now(UTC).isoformat(timespec="seconds"), "ok": False, "steps": steps}

    def step(name: str, fn, must: bool = True):
        t = time.time()
        try:
            result = fn()
            note = "; ".join(f"{k}: {v}" for k, v in result.items() if v not in (None, "ok", "")) or None if isinstance(result, dict) else None
            steps.append({"name": name, "ok": True, "seconds": round(time.time() - t, 1), "note": note})
            return result
        except Exception as e:
            log.exception("%s failed", name)
            steps.append({"name": name, "ok": False, "seconds": round(time.time() - t, 1), "note": f"{type(e).__name__}: {e}"[:300]})
            if must:
                raise
            return None

    with _only_one():
        try:
            if not offline:
                step("rain", lambda: observations.update_recent(today()), must=False)
                step("drivers", lambda: drivers.update(today()), must=False)
            obs = observations.load()
            clim = Climatology(obs)
            stamp, stamp_file = publish.static_stamp(), out / "static.stamp"
            renew = not stamp_file.exists() or stamp_file.read_text() != stamp
            if renew:
                step("seasons and texts", lambda: publish.publish_static(obs, clim, out))
            f = step("forecast", lambda: forecast.make(issue, obs, clim))
            latest = step("publish", lambda: publish.publish_live(f, obs, clim, out))
            steps[-1]["note"] = steps[-2]["note"] = None
            status.update(ok=True, issue=latest["issue"])
            if renew and step("past dates", lambda: publish.publish_past(obs, clim, out) or {}, must=False) is not None:
                stamp_file.write_text(stamp)
            if send and issue is None and out == publish.public_dir():
                from backend import messages, settings

                if not settings.review_first():
                    step("messages", messages.send_due, must=False)
        except Exception as e:  # noqa: BLE001  the last good forecast stays online; the status page shows the failure
            status["error"] = f"{type(e).__name__}: {e}"[:300]
        status["finished"] = datetime.now(UTC).isoformat(timespec="seconds")
        publish.write(out / "status.json", status)
    return status


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    a.add_argument("--date", type=date.fromisoformat)
    a.add_argument("--offline", action="store_true")
    a.add_argument("--out", type=Path)
    a.add_argument("--no-send", action="store_true")
    v = a.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    try:
        status = run(v.date, v.offline, v.out, not v.no_send)
    except Busy as e:
        raise SystemExit(str(e)) from e
    print(json.dumps(status, indent=1))
    raise SystemExit(0 if status["ok"] else 1)


if __name__ == "__main__":
    main()
