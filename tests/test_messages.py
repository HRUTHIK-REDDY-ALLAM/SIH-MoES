"""Joining, getting advice, reporting rain and leaving; and that nobody gets a message twice or without an officer's yes."""

from datetime import date, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select

from backend.gateway import Sent

HANWADA, AMMAPUR_THANDA = 5226, 280520
ME = "+919000000001"


@pytest.fixture
def farmer(db):
    """farmer("text") sends a WhatsApp message and returns the reply."""
    from backend import messages

    def write(text, phone=ME, channel="whatsapp"):
        with db.session() as s:
            return messages.as_text(messages.answer(s, channel, phone, text), channel)
    return write


@pytest.fixture
def post(monkeypatch):
    """Takes what would go out. `answer` is the provider's result."""
    from backend import gateway

    box = SimpleNamespace(out=[], answer=lambda to: Sent("sent", "test", f"id-{to[-4:]}"))

    def take(channel):
        def send(to, *what, **more):
            box.out.append((channel, to, *what))
            return box.answer(to)
        return send

    for name in ("sms", "whatsapp", "push"):
        monkeypatch.setattr(gateway, f"send_{name}", take(name))
    return box


def people(db):
    with db.session() as s:
        return {p.address: p for p in s.scalars(select(db.Subscriber))}


def add(db, phone=ME, lgd=HANWADA, channel="whatsapp", **more):
    with db.session() as s:
        s.add(db.Subscriber(**{"channel": channel, "address": phone, "lgd": lgd, "crop": "cotton", "soil": "light", "lang": "te", **more}))


def approve(db, *lgds, status="approved", note=None):
    with db.session() as s:
        for lgd in lgds:
            s.merge(db.Review(issue=date(2026, 7, 2), lgd=lgd, status=status, note=note, officer="asha"))


# --- A farmer writes ----------------------------------------------------------------------------------------------------

def test_joining_by_name(farmer, db):
    reply = farmer("హన్వాడ పత్తి")
    p = people(db)[ME]
    assert (p.lgd, p.village, p.crop, p.lang, p.soil, p.channel) == (HANWADA, None, "cotton", "te", "light", "whatsapp")
    assert "హన్వాడ (పత్తి)" in reply and "2 జూలై" in reply and "https://varsha.example/farmer/?m=5226&c=cotton&l=te" in reply


def test_the_first_message_needs_only_a_place(farmer, db):
    assert "HANWADA COTTON" in farmer("english") and not people(db)
    farmer("Hanwada english")
    assert people(db)[ME].crop == "maize"                           # the crop with the largest area in this mandal, until the farmer says otherwise


def test_the_same_person_can_change_everything(farmer, db):
    farmer("5226 cotton sown 20/6 en")
    assert people(db)[ME].sown == date(2026, 6, 20)
    farmer("ammapur thanda hanwada maize")
    p = people(db)[ME]
    assert (p.village, p.crop, p.sown) == (AMMAPUR_THANDA, "maize", None)                   # a new crop has a new sowing date
    reply = farmer("sown 25/6")
    assert people(db)[ME].sown == date(2026, 6, 25) and "Maize" in reply
    farmer("black")
    assert people(db)[ME].soil == "heavy"
    farmer("telugu")
    assert people(db)[ME].lang == "te" and len(people(db)) == 1


def test_asking_for_todays_advice(farmer):
    farmer("hanwada cotton english")
    reply = farmer("advice")
    assert reply.startswith("VARSHA Hanwada, 2 July") and "You will get" not in reply


def test_stop_deletes_the_number_everywhere(farmer, db):
    farmer("hanwada cotton en")
    assert "deleted" in farmer("STOP")
    assert not people(db)
    with db.engine().connect() as c:
        for table in db.Base.metadata.sorted_tables:
            for row in c.execute(select(table)):
                assert "9000000001" not in str(row), table.name
    assert "హన్వాడ పత్తి" in farmer("advice")                          # asks for a place again: nothing is remembered


def test_rain_reports_with_and_without_joining(farmer, db):
    assert "Hanwada" in farmer("hanwada rain 12 en")
    assert not people(db)
    farmer("ammapur thanda hanwada cotton")
    farmer("no rain yesterday")
    farmer("rain 3 cm")
    with db.session() as s:
        got = [(r.lgd, r.village, r.rained, r.mm, r.source) for r in s.scalars(select(db.RainReport).order_by(db.RainReport.id))]
    assert got == [(HANWADA, None, True, 12, "whatsapp"), (HANWADA, AMMAPUR_THANDA, False, None, "whatsapp"), (HANWADA, AMMAPUR_THANDA, True, 30, "whatsapp")]


def test_sms_replies_are_short_and_have_no_link(farmer):
    reply = farmer("hanwada cotton en", channel="sms")
    assert "http" not in reply and "\n" not in reply and len(reply) < 480


def test_before_the_first_forecast(farmer, monkeypatch, tmp_path):
    from backend.advice import published

    monkeypatch.setenv("VARSHA_PUBLIC_DIR", str(tmp_path))
    published.__globals__["_read"].cache_clear()
    from backend import understand

    understand._names.cache_clear()
    try:
        assert "one hour" in farmer("hanwada cotton en") or "గంట" in farmer("hanwada cotton en")
    finally:
        understand._names.cache_clear()


# --- Links ----------------------------------------------------------------------------------------------------------------

def test_links_open_the_page_with_the_same_field(published):
    from backend import advice as ad
    from backend.messages import link

    keys = lambda u: {k: v[0] for k, v in parse_qs(urlsplit(u).query).items()}  # noqa: E731
    p = ad.place(HANWADA, AMMAPUR_THANDA)
    other = "heavy" if p.soil == "light" else "light"
    assert keys(link(p, "maize", p.soil, None, "hi")) == {"m": "5226", "v": "280520", "c": "maize", "l": "hi"}
    assert keys(link(p, "maize", other, date(2026, 6, 20), "hi")) == {"m": "5226", "v": "280520", "c": "maize", "g": other, "s": "2026-06-20", "l": "hi"}
    with ad.looking_back(date(2026, 6, 11)):
        assert keys(link(ad.place(HANWADA), "maize", None, None, "en"))["on"] == "2026-06-11"


# --- The daily round ----------------------------------------------------------------------------------------------------------

def test_nothing_goes_out_before_an_officer_approves(db, post):
    from backend.messages import send_due

    add(db)
    add(db, "+919000000002", 5306)
    assert send_due() == {"issue": "2026-07-02", "sent": 0, "failed": 0, "gone": 0, "unchanged": 0, "waiting_for_review": 2} and not post.out
    approve(db, HANWADA, note={"te": "రేపు రైతు వేదికలో సమావేశం"})
    approve(db, 5306, status="held")
    r = send_due()
    assert (r["sent"], r["waiting_for_review"]) == (1, 1)
    channel, to, body = post.out[0][:3]
    assert (channel, to) == ("whatsapp", ME) and "వ్యవసాయ అధికారి సూచన: రేపు రైతు వేదికలో సమావేశం" in body


def test_automatic_sending_still_respects_a_hold(db, post, monkeypatch):
    from backend.messages import send_due

    monkeypatch.setenv("VARSHA_SEND", "auto")
    add(db)
    add(db, "+919000000002", 5306)
    approve(db, 5306, status="held")
    r = send_due()
    assert (r["sent"], r["waiting_for_review"]) == (1, 1)


def test_nobody_gets_the_same_day_twice(db, post):
    from backend.messages import send_due

    for n in range(20):
        add(db, f"+9190000001{n:02d}")
    approve(db, HANWADA)
    assert send_due()["sent"] == 20
    assert send_due() == {"issue": "2026-07-02", "sent": 0, "failed": 0, "gone": 0, "unchanged": 20, "waiting_for_review": 0}
    assert len(post.out) == len({to for _, to, *_ in post.out}) == 20


def test_unchanged_advice_waits_a_week(db, post):
    from backend.db import now
    from backend.messages import send_due

    add(db)
    approve(db, HANWADA)
    send_due()
    for days, sent in ((3, 0), (8, 1)):
        with db.session() as s:                                      # as if the last message had been `days` ago
            s.execute(db.Message.__table__.delete())
            p = s.scalar(select(db.Subscriber))
            p.last_sent = now() - timedelta(days=days)
        assert send_due()["sent"] == sent
    with db.session() as s:                                          # other advice than last time: at once
        s.execute(db.Message.__table__.delete())
        s.scalar(select(db.Subscriber)).last_advice = "cotton|sow_now||not_sown"
    assert send_due()["sent"] == 1


def test_an_answer_counts_as_the_message_of_the_day(farmer, db, post):
    from backend.messages import send_due

    farmer("hanwada cotton")
    approve(db, HANWADA)
    assert send_due()["unchanged"] == 1 and not post.out


def test_failures_are_kept_and_can_be_tried_again_by_mandal(db, post):
    from backend.messages import send_due, still_open

    add(db)
    add(db, "+919000000002", 5306)
    approve(db, HANWADA, 5306)
    post.answer = lambda to: Sent("failed", "test", error="HTTP 500")
    assert send_due()["failed"] == 2
    post.answer = lambda to: Sent("sent", "test", "x")
    assert send_due()["sent"] == 0                                    # not without being asked
    assert send_due([HANWADA], retry_failed=True)["sent"] == 1
    with db.session() as s:
        status = {m.lgd: (m.status, m.error, m.to) for m in s.scalars(select(db.Message))}
        assert status == {HANWADA: ("sent", None, "...0001"), 5306: ("failed", "HTTP 500", "...0002")}
        assert still_open(s, date(2026, 7, 2)) == {}


def test_a_browser_that_left_is_forgotten(db, post):
    from backend.messages import send_due

    add(db, "https://fcm.googleapis.com/x", channel="push", keys={"p256dh": "a", "auth": "b"})
    approve(db, HANWADA)
    post.answer = lambda to: Sent("gone", "webpush", error="off")
    assert send_due()["gone"] == 1 and not people(db)
    with db.session() as s:
        assert s.scalar(select(db.Message)).subscriber_id is None


def test_all_three_channels_carry_the_same_advice(db, post):
    from backend.messages import send_due

    add(db, lang="en")
    add(db, lang="en", channel="sms")
    add(db, "https://fcm.googleapis.com/x", lang="en", channel="push", keys={"p256dh": "a", "auth": "b"})
    approve(db, HANWADA)
    assert send_due()["sent"] == 3
    out = {o[0]: o for o in post.out}
    title = out["push"][3]["title"].removeprefix("Hanwada: ")
    assert title in out["sms"][2] and title in out["whatsapp"][2]
    assert out["push"][3]["url"].startswith("https://varsha.example/farmer/?m=5226")
    rule, blanks = out["sms"][3], out["sms"][5]
    from backend import advice as ad

    assert len(blanks) == len(ad.placeholders(ad.sms_template(rule, "en")))


def test_delivery_reports_never_go_backwards(db, post):
    from backend.messages import record_status, send_due

    add(db)
    approve(db, HANWADA)
    send_due()

    def report(status):
        with db.session() as s:
            record_status(s, "id-0001", status)
            return s.scalar(select(db.Message)).status
    assert [report(x) for x in ("delivered", "sent", "read", "delivered")] == ["delivered", "delivered", "read", "read"]
    assert report("nonsense") == "read"
