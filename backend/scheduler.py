"""
Varsha: runs the daily job from inside the web server, so one container is the whole deployment.

The job is a separate process: its memory is given back afterwards and the website stays fast.
At start-up it also runs once if today's forecast is missing. A lock file keeps two runs apart.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from datetime import datetime, timedelta

from backend import settings
from backend.advice import NoForecast, published
from backend.daily import IST
from data.paths import ROOT

log = logging.getLogger("varsha.scheduler")


def next_run(now: datetime, times: list[tuple[int, int]]) -> datetime:
    days = (now.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=d) for d in (0, 1) for h, m in times)
    return next(t for t in days if t > now)


def _stale(now: datetime) -> bool:
    """No forecast, or none made since the last planned run."""
    try:
        made = datetime.fromisoformat(published("status.json")["finished"])
    except (NoForecast, KeyError):
        return True
    return now - made > timedelta(hours=20)


class Scheduler:
    def __init__(self):
        self.stop, self.process = threading.Event(), None
        self.thread = threading.Thread(target=self._loop, name="varsha-scheduler", daemon=True)

    def _run(self) -> None:
        self.process = subprocess.Popen([sys.executable, "-m", "backend.daily"], cwd=ROOT)
        while self.process.poll() is None and not self.stop.wait(1):
            pass
        if self.process.poll() is None:                                       # the server is shutting down
            self.process.terminate()
        else:
            log.info("daily run finished with code %s", self.process.returncode)

    def _loop(self) -> None:
        times = settings.run_times()
        if times and _stale(datetime.now(IST)):
            self._run()
        while times and not self.stop.is_set():
            wait = (next_run(datetime.now(IST), times) - datetime.now(IST)).total_seconds()
            if self.stop.wait(max(wait, 1)):
                return
            self._run()

    def start(self) -> None:
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        self.thread.join(timeout=5)
