"""The officer console: who may do what, reviewing, sending and the log."""

import time
from types import SimpleNamespace

import pytest
from sqlalchemy import select

HANWADA, ELSEWHERE = 5226, 5306                      # Mahabubnagar district, Siddipet district
PASSWORD = "rain-gauge-12"


@pytest.fixture(scope="module")
def hashed():
    from backend.security import hash_password

    return hash_password(PASSWORD)


@pytest.fixture
def office(web, db, hashed):
    """Two officers: asha for Mahabubnagar, state for all districts. office.sign_in(name) returns the answer."""
    with db.session() as s:
        s.add(db.Officer(username="asha", name="Asha", district="Mahabubnagar", password=hashed))
        s.add(db.Officer(username="state", name="State", password=hashed))
        s.add(db.Subscriber(channel="whatsapp", address="+919000000001", lgd=HANWADA, crop="cotton", soil="light", lang="te"))
        s.add(db.Subscriber(channel="sms", address="+919000000002", lgd=ELSEWHERE, crop="maize", soil="heavy", lang="en"))
    return SimpleNamespace(sign_in=lambda name="asha", password=PASSWORD: web.post("/api/officer/login", json={"username": name, "password": password}))


def finished(web):
    for _ in range(100):
        o = web.get("/api/officer/overview").json()
        if not o["sending"]:
            return o
        time.sleep(0.05)
    raise AssertionError("still sending")


def test_the_console_is_closed_without_signing_in(web, office):
    assert web.get("/api/officer/me").json() is None
    for method, path in (("get", "overview"), ("get", "messages"), ("get", "reports"), ("post", "review"), ("post", "send"), ("post", "password")):
        r = getattr(web, method)(f"/api/officer/{path}", **({"json": {}} if method == "post" else {}))
        assert r.status_code in (401, 422), path
    assert office.sign_in(password="wrong-password").status_code == 401
    assert office.sign_in("nobody").status_code == 401


def test_signing_in_and_out(web, office, db):
    r = office.sign_in("  Asha ")
    cookie = r.headers["set-cookie"].lower()
    assert r.json() == {"username": "asha", "name": "Asha", "district": "Mahabubnagar"}
    assert all(x in cookie for x in ("httponly", "samesite=strict", "secure", "path=/api/officer"))
    token = web.cookies["varsha_officer"]
    with db.session() as s:
        assert s.scalar(select(db.Login)).token != token                       # only a hash is stored
        assert PASSWORD not in s.scalar(select(db.Officer)).password
    assert web.get("/api/officer/me").json()["username"] == "asha"
    web.post("/api/officer/logout")
    web.cookies.set("varsha_officer", token, domain="varsha.example", path="/api/officer")
    assert web.get("/api/officer/me").json() is None                           # an old cookie is worth nothing


def test_guessing_passwords_is_slowed_down(office):
    assert [office.sign_in(password="wrong-password").status_code for _ in range(9)] == [401] * 8 + [429]


def test_other_websites_cannot_use_an_officers_session(web, office):
    office.sign_in()
    r = web.post("/api/officer/review", json={"lgds": [HANWADA], "status": "approved"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and web.get("/api/officer/overview").json()["reviews"] == {}


def test_a_district_officer_stays_in_the_district(web, office):
    office.sign_in()
    o = web.get("/api/officer/overview").json()
    assert o["people"] == {str(HANWADA): {"whatsapp": 1}} and o["open"] == {str(HANWADA): 1} and o["issue"] == "2026-07-02"
    assert web.post("/api/officer/review", json={"lgds": [HANWADA, ELSEWHERE], "status": "approved"}).status_code == 403
    assert web.post("/api/officer/send", json={"lgds": [ELSEWHERE]}).status_code == 403
    office.sign_in("state")
    assert set(web.get("/api/officer/overview").json()["people"]) == {str(HANWADA), str(ELSEWHERE)}


def test_review_send_and_log(web, office, monkeypatch):
    from backend import gateway

    sent = []
    monkeypatch.setattr(gateway, "send_whatsapp", lambda to, body, place, in_window: sent.append(body) or gateway.Sent("sent", "test", "id-1"))
    office.sign_in()
    assert web.post("/api/officer/send", json={}).status_code == 202
    assert finished(web)["result"]["waiting_for_review"] == 1 and not sent
    note = {"te": "రేపు సమావేశం", "en": " "}
    assert web.post("/api/officer/review", json={"lgds": [HANWADA], "status": "approved", "note": note}).status_code == 200
    r = web.get("/api/officer/overview").json()["reviews"][str(HANWADA)]
    assert (r["status"], r["note"], r["officer"]) == ("approved", {"te": "రేపు సమావేశం"}, "asha") and r["at"].endswith(("Z", "+00:00"))
    web.post("/api/officer/send", json={"lgds": [HANWADA]})
    o = finished(web)
    assert o["result"]["sent"] == 1 and o["today"] == {"sent": 1} and o["open"] == {} and "రేపు సమావేశం" in sent[0]
    log = web.get("/api/officer/messages").json()
    assert len(log) == 1 and log[0]["to"] == "...0001" and log[0]["body"] == sent[0]
    assert web.get("/api/officer/messages", params={"status": "failed"}).json() == []
    assert web.post("/api/officer/review", json={"lgds": [HANWADA], "status": "none"}).status_code == 200
    assert web.get("/api/officer/overview").json()["reviews"] == {}


def test_a_note_has_a_limit(web, office):
    office.sign_in()
    assert web.post("/api/officer/review", json={"lgds": [HANWADA], "status": "approved", "note": {"te": "అ" * 201}}).status_code == 422


def test_changing_the_password_signs_out_everywhere(web, office):
    office.sign_in()
    assert web.post("/api/officer/password", json={"old": "wrong-password", "new": "another-gauge-9"}).status_code == 403
    assert web.post("/api/officer/password", json={"old": PASSWORD, "new": "short"}).status_code == 422
    assert web.post("/api/officer/password", json={"old": PASSWORD, "new": "another-gauge-9"}).status_code == 200
    assert web.get("/api/officer/me").json() is None
    assert office.sign_in().status_code == 401 and office.sign_in(password="another-gauge-9").status_code == 200


def test_reports_stand_next_to_the_measured_rain(web, office, db):
    from datetime import date, timedelta

    from test_api import today

    web.post("/api/rain", json={"m": HANWADA, "day": str(today()), "rained": True, "mm": 9})
    web.post("/api/rain", json={"m": ELSEWHERE, "day": str(today() - timedelta(days=1)), "rained": False})
    web.post("/api/feedback", json={"topic": "website", "rating": 4, "text": "good"})
    office.sign_in()
    r = web.get("/api/officer/reports").json()
    assert [(x["mandal"], x["mm"], x["measured_mm"]) for x in r["rain"]] == [("Hanwada", 9, None)] and r["feedback"] == []
    assert date.fromisoformat(r["rain"][0]["day"]) == today()
    office.sign_in("state")
    r = web.get("/api/officer/reports").json()
    assert len(r["rain"]) == 2 and r["feedback"][0]["text"] == "good"


def test_first_officer_comes_from_the_settings(db, monkeypatch):
    from backend.main import first_officer

    monkeypatch.setenv("VARSHA_ADMIN_USER", "Chief")
    monkeypatch.setenv("VARSHA_ADMIN_PASSWORD", "short")
    first_officer()
    with db.session() as s:
        assert s.scalar(select(db.Officer)) is None
    monkeypatch.setenv("VARSHA_ADMIN_PASSWORD", PASSWORD)
    first_officer()
    monkeypatch.setenv("VARSHA_ADMIN_PASSWORD", "a-later-password")             # an existing account keeps its password
    first_officer()
    with db.session() as s:
        from backend.security import check_password

        o = s.scalars(select(db.Officer)).one()
        assert o.username == "chief" and check_password(PASSWORD, o.password)


def test_server_commands(db, monkeypatch, capsys):
    import sys

    from backend import manage

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["manage", *args])
        manage.main()
        return capsys.readouterr().out

    monkeypatch.setattr(manage.getpass, "getpass", lambda _: PASSWORD)
    assert "Adilabad" in run("add-officer", "Ravi", "--district", "Adilabad")
    with pytest.raises(SystemExit, match="taken"):
        run("add-officer", "ravi")
    with pytest.raises(SystemExit, match="Unknown district"):
        run("add-officer", "sita", "--district", "Atlantis")
    assert "ravi" in run("officers") and "changed" in run("reset-password", "ravi")
    assert "not set up" in run("channels") and "Removed" in run("remove-officer", "ravi")
