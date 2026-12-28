"""The public side of the server: forecast files, advice, joining, reports, feedback and calls from message providers."""

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

HANWADA, VILLAGE = 5226, 280520
IST = timezone(timedelta(hours=5, minutes=30))


def today():
    return datetime.now(IST).date()


# --- Forecast files and advice --------------------------------------------------------------------------------------------

def test_forecast_files_are_open_data(web):
    r = web.get("/data/latest.json", headers={"Origin": "https://another.example"})
    assert r.status_code == 200 and r.json()["issue"] == "2026-07-02" and r.headers["access-control-allow-origin"] == "*"
    assert "set-cookie" not in r.headers
    assert web.get("/data/mandal/5226.json", headers={"Accept-Encoding": "gzip"}).headers["content-encoding"] == "gzip"
    again = web.get("/data/latest.json", headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304
    for path in ("/data/../runtime/app.db", "/data/%2e%2e/runtime/app.db", "/data/mandal/99.json"):
        assert web.get(path).status_code == 404


def test_security_headers(web):
    h = web.get("/api/config").headers
    assert "default-src 'self'" in h["content-security-policy"] and "frame-ancestors 'self'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff" and h["cache-control"] == "no-store" and "max-age" in h["strict-transport-security"]


@pytest.mark.parametrize("lang, word", [("en", "July"), ("te", "జూలై"), ("hi", "जुलाई")])
def test_advice_in_three_languages(web, lang, word):
    r = web.get("/api/advice", params={"m": HANWADA, "crop": "cotton", "lang": lang}).json()
    assert r["issue"] == "2026-07-02" and r["stage"] == "not_sown" and r["advice"]["title"] and r["district"] == "Mahabubnagar"
    assert set(r["chance_percent"]) >= {"dry", "heavy"} and len(r["rain_mm_p10_p50_p90"]) == 4
    sms = web.get("/api/advice", params={"m": HANWADA, "crop": "cotton", "lang": lang, "format": "sms"})
    assert sms.headers["content-type"].startswith("text/plain") and word in sms.text and r["advice"]["title"] in sms.text


def test_advice_for_a_village_and_a_standing_crop(web):
    r = web.get("/api/advice", params={"m": HANWADA, "v": VILLAGE, "crop": "maize", "sown": "2026-06-20"}).json()
    assert r["place"] == "Ammapur Thanda" and r["stage"] == "initial"
    letter = web.get("/api/advice", params={"m": HANWADA, "v": VILLAGE, "crop": "maize", "sown": "2026-06-20", "format": "letter"}).text
    assert "https://varsha.example/farmer/?m=5226&v=280520&c=maize&s=2026-06-20&l=en" in letter and "STOP" not in letter


def test_a_past_day(web):
    now, then = (web.get("/api/advice", params={"m": HANWADA, "crop": "cotton", **q}).json() for q in ({}, {"on": "2026-06-11"}))
    assert then["issue"] == "2026-06-11" and then["chance_percent"] != now["chance_percent"]
    r = web.get("/api/advice", params={"m": HANWADA, "on": "2020-01-01"})
    assert r.status_code == 404 and "past dates" in r.json()["detail"]


@pytest.mark.parametrize("q, status", [({"m": 99}, 404), ({"m": HANWADA, "v": 1}, 404), ({"m": HANWADA, "crop": "tea"}, 422), ({"m": "x"}, 422),
                                       ({"m": HANWADA, "sown": "2020-01-01"}, 422), ({"m": HANWADA, "sown": "2999-01-01"}, 422)])
def test_wrong_questions_get_a_short_answer(web, q, status):
    r = web.get("/api/advice", params=q)
    assert r.status_code == status and isinstance(r.json()["detail"], str) and len(r.json()["detail"]) < 300


def test_health_reports_an_old_forecast(web, monkeypatch):
    from backend import api

    assert web.get("/api/health").status_code == 503                         # 2 July is long ago
    class Then(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 7, 4, 9, tzinfo=tz)
    monkeypatch.setattr(api, "datetime", Then)
    r = web.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["days_old"] == 2 and r.json()["last_run_ok"]


def test_health_of_a_new_server(web, monkeypatch, tmp_path):
    monkeypatch.setenv("VARSHA_PUBLIC_DIR", str(tmp_path))
    r = web.get("/api/health")
    assert r.status_code == 503 and r.json()["status"] == "starting"
    (tmp_path / "latest.json").write_text(json.dumps({"issue": str(today())}))           # online; the run itself goes on
    r = web.get("/api/health")
    assert r.status_code == 200 and r.json()["last_run_ok"] is None


def test_api_page_carries_the_team(web):
    assert web.get("/api/docs").status_code == 200
    d = web.get("/api/openapi.json").json()
    assert "Team Utkarsh" in d["info"]["description"] and "hooks" not in json.dumps(list(d["paths"]))


# --- Joining -------------------------------------------------------------------------------------------------------------------

def test_join_links_appear_only_when_a_channel_is_set_up(web, monkeypatch):
    q = {"m": HANWADA, "v": VILLAGE, "crop": "cotton", "soil": "light", "sown": str(today() - timedelta(days=30)), "lang": "te"}
    r = web.get("/api/join", params=q).json()
    assert r["whatsapp"] is None and r["sms"] is None and r["text"].startswith("VARSHA 280520 COTTON RED SOWN ")
    for k, v in {"TWILIO_ACCOUNT_SID": "a", "TWILIO_AUTH_TOKEN": "b", "TWILIO_WHATSAPP_FROM": "+14155550100", "TWILIO_SMS_FROM": "+14155550101"}.items():
        monkeypatch.setenv(k, v)
    r = web.get("/api/join", params=q).json()
    assert r["whatsapp"].startswith("https://wa.me/14155550100?text=VARSHA%20280520") and r["sms"].startswith("sms:+14155550101?&body=VARSHA")


def test_trying_the_service_stores_nothing(web, db):
    texts = ["hanwada cotton english", "sown 20/6", "rain 12", "stop"]
    replies = [web.post("/api/try", json={"texts": texts[:n + 1], "on": "2026-06-11"}).json() for n in range(4)]
    assert "You will get" in replies[0]["reply"] and "11 June" in replies[0]["reply"] and "on=2026-06-11" in replies[0]["reply"]
    assert "saved" in replies[2]["reply"] and "deleted" in replies[3]["reply"]
    assert web.post("/api/try", json={"texts": ["hanwada cotton"], "channel": "sms"}).json()["sms_parts"] >= 2
    with db.session() as s:
        assert not s.scalars(select(db.Subscriber)).all() and not s.scalars(select(db.Message)).all() and not s.scalars(select(db.RainReport)).all()


def push(endpoint="https://fcm.googleapis.com/fcm/send/abc", **more):
    return {"endpoint": endpoint, "keys": {"p256dh": "B" * 87, "auth": "a" * 22}, "m": HANWADA, "crop": "cotton", "soil": "light", "lang": "te", **more}


def test_notifications_on_change_and_off(web, db, monkeypatch):
    from backend import gateway

    sent = []
    monkeypatch.setattr(gateway, "send_push", lambda to, keys, payload: sent.append(payload) or gateway.Sent("sent", "webpush"))
    assert web.post("/api/push", json=push()).status_code == 201
    assert web.post("/api/push", json=push(v=VILLAGE, crop="maize")).status_code == 201
    with db.session() as s:
        p = s.scalars(select(db.Subscriber)).one()
        assert (p.village, p.crop, p.channel) == (VILLAGE, "maize", "push") and p.last_sent
    assert sent[0]["title"].startswith("హన్వాడ: ") and len(sent) == 2
    assert web.post("/api/push/off", json={"endpoint": p.address}).status_code == 200
    with db.session() as s:
        assert not s.scalars(select(db.Subscriber)).all()


@pytest.mark.parametrize("endpoint", ["http://fcm.googleapis.com/x", "https://evil.example/x", "https://googleapis.com.evil.example/x", "https://127.0.0.1/x", "ftp://a/b"])
def test_this_server_cannot_be_pointed_at_other_addresses(web, endpoint):
    assert web.post("/api/push", json=push(endpoint)).status_code == 422


# --- Reports and feedback ----------------------------------------------------------------------------------------------------------

def test_rain_reports(web, db):
    ok = {"m": HANWADA, "v": VILLAGE, "day": str(today()), "rained": True, "mm": 12.5}
    assert web.post("/api/rain", json=ok).status_code == 201
    assert web.post("/api/rain", json={**ok, "rained": False}).status_code == 201
    for wrong in ({"day": str(today() - timedelta(days=8))}, {"day": str(today() + timedelta(days=1))}, {"mm": 900}, {"mm": -1}):
        assert web.post("/api/rain", json={**ok, **wrong}).status_code == 422
    assert web.post("/api/rain", json={**ok, "v": 1}).status_code == 404
    with db.session() as s:
        assert [(r.rained, r.mm) for r in s.scalars(select(db.RainReport))] == [(True, 12.5), (False, 0)]


def test_feedback(web):
    assert web.post("/api/feedback", json={"topic": "website", "rating": 5}).status_code == 201
    assert web.post("/api/feedback", json={"topic": "website", "text": "  "}).status_code == 422
    assert web.post("/api/feedback", json={"topic": "website", "rating": 5}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_nobody_can_flood_the_forms(web):
    codes = [web.post("/api/feedback", json={"topic": "other", "rating": 1}).status_code for _ in range(7)]
    assert codes == [201] * 5 + [429] * 2


# --- Message providers call us ----------------------------------------------------------------------------------------------------------

def test_twilio_message_and_status(web, db, monkeypatch):
    import base64

    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "12345")

    def call(path, form, token=b"12345"):
        text = f"https://varsha.example{path}" + "".join(k + form[k] for k in sorted(form))
        return web.post(path, data=form, headers={"X-Twilio-Signature": base64.b64encode(hmac.new(token, text.encode(), hashlib.sha1).digest()).decode()})

    form = {"From": "whatsapp:+919000000001", "To": "whatsapp:+14155550100", "Body": "hanwada cotton english", "MessageSid": "SM1"}
    assert call("/api/hooks/twilio/message", form, b"wrong").status_code == 403
    r = call("/api/hooks/twilio/message", form)
    assert r.headers["content-type"] == "application/xml" and "<Response><Message>You will get Varsha rain advice for Hanwada" in r.text and "&amp;" in r.text
    with db.session() as s:
        assert s.scalars(select(db.Subscriber)).one().address == "+919000000001"
        s.add(db.Message(direction="out", channel="sms", to="...0001", lang="en", body="x", status="sent", provider_id="SM9"))
    assert call("/api/hooks/twilio/status", {"MessageSid": "SM9", "MessageStatus": "undelivered", "ErrorCode": "30003"}).status_code == 204
    with db.session() as s:
        m = s.scalar(select(db.Message).where(db.Message.provider_id == "SM9"))
        assert (m.status, m.error) == ("failed", "Twilio error 30003")


def test_whatsapp_webhook(web, db, monkeypatch):
    from backend import gateway

    for k, v in {"WHATSAPP_APP_SECRET": "s", "WHATSAPP_VERIFY_TOKEN": "hello"}.items():
        monkeypatch.setenv(k, v)
    hub = {"hub.mode": "subscribe", "hub.verify_token": "hello", "hub.challenge": "42"}
    assert web.get("/api/hooks/whatsapp", params=hub).text == "42"
    assert web.get("/api/hooks/whatsapp", params={**hub, "hub.verify_token": "x"}).status_code == 403
    sent = []
    monkeypatch.setattr(gateway, "send_whatsapp", lambda to, body, place, in_window: sent.append((to, body, in_window)) or gateway.Sent("sent", "meta", "w1"))
    message = {"from": "919000000001", "id": "wamid.77", "type": "text", "text": {"body": "hanwada cotton english"}}
    raw = json.dumps({"entry": [{"changes": [{"field": "messages", "value": {"messages": [message]}}]}]}).encode()
    signed = {"X-Hub-Signature-256": "sha256=" + hmac.new(b"s", raw, hashlib.sha256).hexdigest(), "Content-Type": "application/json"}
    assert web.post("/api/hooks/whatsapp", content=raw, headers={**signed, "X-Hub-Signature-256": "sha256=0"}).status_code == 403 and not sent
    for _ in range(2):                                                          # Meta repeats an event when it is not sure that it arrived
        assert web.post("/api/hooks/whatsapp", content=raw, headers=signed).status_code == 200
    assert len(sent) == 1 and sent[0][0] == "+919000000001" and sent[0][2] is True and "Hanwada" in sent[0][1]


@pytest.mark.parametrize("body", [{"json": {"sender": "9000000001", "message": "hanwada cotton english"}}, {"data": {"From": "+91 90000 00001", "Text": "hanwada cotton english"}}])
def test_sms_webhook(web, db, monkeypatch, body):
    from backend import gateway

    monkeypatch.setenv("VARSHA_INBOUND_KEY", "k")
    sent = []
    monkeypatch.setattr(gateway, "send_sms", lambda to, text, key, lang, blanks: sent.append((to, key, lang)) or gateway.Sent("sent", "msg91"))
    assert web.post("/api/hooks/sms?key=x", **body).status_code == 403
    assert web.post("/api/hooks/sms?key=k", **body).status_code == 200
    assert [(to, key) for to, key, _ in sent][0] == ("+919000000001", "reply_joined") and len(sent) == 2 and sent[0][2] == "en"
    assert web.post("/api/hooks/sms?key=k", json={"message": "x"}).status_code == 422


def test_times_say_their_zone():
    from backend.db import now, utc

    assert utc(now()).isoformat().endswith("+00:00") and utc(None) is None and abs((utc(now()) - datetime.now(UTC)).total_seconds()) < 5
