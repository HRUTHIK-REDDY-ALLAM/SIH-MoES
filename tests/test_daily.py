"""The daily run and its timetable: one at a time, on time, and the last good forecast stays online when something breaks."""

import json
import os
import time
from datetime import UTC, date, datetime, timedelta

import pytest

from backend import daily, publish, scheduler

IST = daily.IST


@pytest.fixture
def run(tmp_path, monkeypatch):
    """daily.run() into an empty folder, with quick stand-ins for the steps that other tests cover."""
    from data import drivers, observations
    from models import forecast

    did = []

    def step(name, result=None):
        return lambda *a, **k: did.append(name) or result

    monkeypatch.setattr(observations, "update_recent", step("rain", {"to": "2026-07-02"}))
    monkeypatch.setattr(drivers, "update", step("drivers", {}))
    monkeypatch.setattr(forecast, "make", step("forecast"))
    monkeypatch.setattr(publish, "publish_static", step("static"))
    monkeypatch.setattr(publish, "publish_past", step("past"))

    def live(f, obs, clim, out):
        did.append("live")
        publish.write(out / "latest.json", {"issue": "2026-07-02"})
        return {"issue": "2026-07-02"}

    monkeypatch.setattr(publish, "publish_live", live)
    start = lambda **k: daily.run(out=tmp_path, **k)  # noqa: E731
    start.did, start.out = did, tmp_path
    start.status = lambda: json.loads((tmp_path / "status.json").read_text())
    return start


def test_a_good_day(run):
    s = run()
    assert s["ok"] and s["issue"] == "2026-07-02" and s == run.status()
    assert run.did == ["rain", "drivers", "static", "forecast", "live", "past"]
    assert [x["name"] for x in s["steps"]] == ["rain", "drivers", "seasons and texts", "forecast", "publish", "past dates"]
    assert s["steps"][0]["note"] == "to: 2026-07-02"
    run.did.clear()
    run(offline=True)
    assert run.did == ["forecast", "live"]                                   # nothing else changed, so nothing else is done


def test_a_source_that_is_down_does_not_stop_the_run(run, monkeypatch):
    from data import observations

    def down(*_):
        raise RuntimeError("IMD did not answer")
    monkeypatch.setattr(observations, "update_recent", down)
    s = run()
    assert s["ok"] and s["steps"][0] == {**s["steps"][0], "name": "rain", "ok": False, "note": "RuntimeError: IMD did not answer"}


def test_without_a_forecast_the_last_one_stays(run, monkeypatch):
    from models import forecast

    run()
    before = (run.out / "latest.json").read_bytes()

    def none(*_):
        raise RuntimeError("no ensemble run is available")
    monkeypatch.setattr(forecast, "make", none)
    s = run()
    assert not s["ok"] and "no ensemble run" in s["error"] and "issue" not in s and run.status()["ok"] is False
    assert (run.out / "latest.json").read_bytes() == before


def test_two_runs_never_overlap(run):
    from data.observations import runtime_dir

    lock = runtime_dir() / "daily.lock"
    lock.write_text("1")
    with pytest.raises(daily.Busy):
        run()
    old = time.time() - 60 * (daily.LOCK_MINUTES + 1)
    os.utime(lock, (old, old))                                                # left behind by a computer that was switched off
    assert run()["ok"] and not lock.exists()


def test_messages_follow_the_run_only_when_the_owner_wants_it(db, run, monkeypatch):
    from backend import messages

    sent = []
    monkeypatch.setattr(messages, "send_due", lambda: sent.append(1) or {"sent": 3})
    monkeypatch.setattr(publish, "public_dir", lambda: run.out)
    run()
    assert not sent
    monkeypatch.setenv("VARSHA_SEND", "auto")
    assert run()["steps"][-1] == {**run.status()["steps"][-1], "name": "messages", "ok": True} and sent == [1]
    run(issue=date(2026, 7, 1))                                               # looking back never sends anything
    assert sent == [1]


@pytest.mark.parametrize("now, want", [("06:59", "07:00"), ("07:00", "11:00"), ("12:30", "15:00"), ("19:00", "07:00"), ("23:59", "07:00")])
def test_next_run(now, want):
    t = datetime.fromisoformat(f"2026-12-31T{now}:00+05:30")
    n = scheduler.next_run(t, [(7, 0), (11, 0), (15, 0), (19, 0)])
    assert n.strftime("%H:%M") == want and timedelta(0) < n - t <= timedelta(hours=12)


def test_run_times_from_the_settings(monkeypatch):
    from backend import settings

    monkeypatch.setenv("VARSHA_RUN_AT", "18:30, 6:05")
    assert settings.run_times() == [(6, 5), (18, 30)]
    monkeypatch.setenv("VARSHA_RUN_AT", "")
    assert settings.run_times() == []
    monkeypatch.delenv("VARSHA_RUN_AT")
    assert len(settings.run_times()) == 4


def test_the_server_catches_up_after_a_pause(published):
    now = datetime(2026, 7, 2, 13, 30, tzinfo=UTC)                       # when the test forecast was finished
    assert not scheduler._stale(now + timedelta(hours=10)) and scheduler._stale(now + timedelta(hours=21))


def test_the_timetable_starts_the_run_and_stops_with_the_server(published, monkeypatch):
    import sys

    started = []

    class Process:
        returncode = None

        def __init__(self, command, cwd):
            started.append(command)

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = -15

    monkeypatch.setattr(scheduler.subprocess, "Popen", Process)
    monkeypatch.setenv("VARSHA_RUN_AT", "07:00")
    s = scheduler.Scheduler()
    s.start()
    for _ in range(100):
        if s.process:
            break
        time.sleep(0.02)
    assert started == [[sys.executable, "-m", "backend.daily"]]                  # the test forecast is old, so it runs at once
    s.close()
    assert s.process.returncode == -15 and not s.thread.is_alive()
