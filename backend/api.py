"""Varsha: the public API. Advice for any app, joining, rain reports, feedback, and calls from message providers."""

from __future__ import annotations

import hmac
import logging
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import quote
from xml.sax.saxutils import escape

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from backend import advice as ad, gateway, messages, settings
from backend.daily import IST
from backend.db import Base, Feedback, RainReport, Subscriber, get_session, now, session
from backend.security import Limit

log = logging.getLogger("varsha.api")
router = APIRouter(prefix="/api")
Lang = Literal["en", "te", "hi"]
Crop = Literal["cotton", "redgram", "maize", "soybean", "greengram", "paddy"]
Soil = Literal["light", "heavy"]
Code = Field(gt=0, lt=10 ** 8)


def _place(m: int, v: int | None) -> ad.Place:
    p = ad.place(m, v)
    if p is None:
        raise HTTPException(404, "There is no mandal or village with this code.")
    return p


def _sown(day: date | None) -> date | None:
    today = ad.viewing() or datetime.now(IST).date()
    if day and not today - timedelta(days=400) <= day <= today:
        raise HTTPException(422, "The sowing date must be in the last 13 months.")
    return day


# --- Status and advice ---------------------------------------------------------------------------

@router.get("/health", tags=["Service"])
def health():
    """For uptime checks: 200 when a forecast from the last three days is online, otherwise 503."""
    try:
        issue = ad.published("latest.json")["issue"]
    except ad.NoForecast:
        return Response('{"status":"starting","detail":"The first forecast is being made."}', 503, media_type="application/json")
    try:
        last = ad.published("status.json")
    except ad.NoForecast:                                                       # the first run is still adding the past dates
        last = {}
    age = (datetime.now(IST).date() - date.fromisoformat(issue)).days
    body = {"status": "ok" if age <= 3 else "old forecast", "issue": issue, "days_old": age, "last_run_ok": last.get("ok"), "last_run": last.get("finished")}
    if age > 3:
        raise HTTPException(503, body)
    return body


@router.get("/config", tags=["Service"])
def config():
    """Ways to get messages on this server. A channel that is not set up is null."""
    return {"channels": gateway.channels(), "review_first": settings.review_first(), "contact": settings.get("VARSHA_CONTACT") or None}


@router.get("/advice", tags=["Advice"])
def get_advice(m: int = Query(description="LGD code of the mandal"), v: int | None = Query(None, description="LGD code of the gram panchayat"),
               crop: Crop = "cotton", soil: Soil | None = Query(None, description="default: from the soil map"),
               sown: date | None = Query(None, description="sowing date; leave out if not sown yet"),
               lang: Lang = "en", format: Literal["json", "sms", "letter"] = "json",
               on: date | None = Query(None, description="a past issue date listed in /data/latest.json under `past`")):
    """
    Today's advice for one crop at one place, in English, Telugu or Hindi. Free to use in other
    apps, call centres and voice services. `sms` and `letter` return plain text.
    """
    with ad.looking_back(on):
        p = _place(m, v)
        a = ad.advice(p, crop, soil, _sown(sown), lang)
        if format == "sms":
            return PlainTextResponse(ad.sms(p, a, lang))
        if format == "letter":
            return PlainTextResponse(ad.letter(p, a, lang, messages.link(p, crop, soil, sown, lang), stop=False))
    h = p.here
    return {"issue": p.issue, "place": p.name(lang), "mandal": p.mandal["name"], "district": p.mandal["district"],
            "crop": crop, "soil": a["soil"], "stage": a["stage"], "advice": a["main"], "also": a["extra"],
            "chance_percent": h["p"], "usual_percent": h["usual"], "rain_mm_p10_p50_p90": h["rain"], "rain_last_14_days_mm": h["rain14"]}


# --- Joining ---------------------------------------------------------------------------------------

@router.get("/join", tags=["Messages"])
def join(m: int, v: int | None = None, crop: Crop = "cotton", soil: Soil = "heavy", sown: date | None = None, lang: Lang = "te"):
    """Links that open the farmer's own WhatsApp or SMS app with a ready message. Writing it is the consent."""
    _place(m, v)
    text = messages.join_text(m, v, crop, soil, _sown(sown), lang)
    c = gateway.channels()
    return {"text": text, "whatsapp": c["whatsapp"] and f"https://wa.me/{c['whatsapp'].lstrip('+')}?text={quote(text)}",
            "sms": c["sms"] and f"sms:{c['sms']}?&body={quote(text)}"}


class TryIn(BaseModel):
    texts: list[Annotated[str, Field(max_length=300)]] = Field(min_length=1, max_length=15)
    channel: Literal["whatsapp", "sms"] = "whatsapp"
    on: date | None = None


@router.post("/try", tags=["Messages"], dependencies=[Depends(Limit(120, 600))])
def try_service(x: TryIn):
    """
    What the message service answers. `texts` is the conversation so far, oldest first; the reply is to
    the last one. It is the same code that answers farmers, on an empty database that is thrown away:
    nothing is sent and nothing is stored.
    """
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with ad.looking_back(x.on), Session(engine) as db:
        for t in x.texts:
            parts = messages.answer(db, x.channel, "+910000000000", t, today=x.on)
            db.flush()
    engine.dispose()
    text = messages.as_text(parts, x.channel)
    return {"reply": text, "sms_parts": ad.parts(text) if x.channel == "sms" else None}


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=10, max_length=60)


class PushIn(BaseModel):
    endpoint: HttpUrl
    keys: PushKeys
    m: int = Code
    v: int | None = Field(None, gt=0, lt=10 ** 8)
    crop: Crop
    soil: Soil
    sown: date | None = None
    lang: Lang


class PushGone(BaseModel):
    endpoint: str = Field(max_length=700)


# Notifications may only go to browser makers' push services, so nobody can point this server at another address.
PUSH_HOSTS = ("googleapis.com", "push.services.mozilla.com", "notify.windows.com", "push.apple.com", "samsungosp.com")


def _push_host_ok(url: HttpUrl) -> bool:
    extra = tuple(h for h in settings.get("VARSHA_PUSH_HOSTS").split(",") if h)
    host = url.host or ""
    return (url.scheme == "https" and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)) or f"{host}:{url.port}" in extra


def _welcome(subscriber_id: int) -> None:
    with session() as db:
        s = db.get(Subscriber, subscriber_id)
        if s is None:
            return
        p, a, key = messages._advice_for(s)
        m = a["main"]
        r = gateway.send_push(s.address, s.keys, {"title": f"{p.name(s.lang)}: {m['title']}", "body": "\n".join([m["text"], *m["do"][:1]]),
                                                  "url": messages.link(p, s.crop, s.soil, s.sown, s.lang), "lang": s.lang})
        if r.status == "gone":
            db.delete(s)
        elif r.status == "sent":
            s.last_sent, s.last_advice = now(), key


@router.post("/push", tags=["Messages"], status_code=201, dependencies=[Depends(Limit(20, 3600))])
def push_on(x: PushIn, later: BackgroundTasks, db: Session = Depends(get_session)):
    """Send advice to this browser. Calling it again changes the place or the crop."""
    if not _push_host_ok(x.endpoint):
        raise HTTPException(422, "This is not the address of a browser push service.")
    _place(x.m, x.v)
    s = db.scalar(select(Subscriber).where(Subscriber.channel == "push", Subscriber.address == str(x.endpoint)))
    if s is None:
        s = Subscriber(channel="push", address=str(x.endpoint))
        db.add(s)
    s.keys, s.lgd, s.village, s.crop, s.soil, s.sown, s.lang = x.keys.model_dump(), x.m, x.v, x.crop, x.soil, _sown(x.sown), x.lang
    db.commit()
    later.add_task(_welcome, s.id)
    return {"ok": True}


@router.post("/push/off", tags=["Messages"])
def push_off(x: PushGone, db: Session = Depends(get_session)):
    """Stop sending to this browser and forget it."""
    s = db.scalar(select(Subscriber).where(Subscriber.channel == "push", Subscriber.address == x.endpoint))
    if s:
        db.delete(s)
    return {"ok": True}


# --- What people tell us ------------------------------------------------------------------------------

class RainIn(BaseModel):
    m: int = Code
    v: int | None = Field(None, gt=0, lt=10 ** 8)
    day: date
    rained: bool
    mm: float | None = Field(None, ge=0, le=500)


@router.post("/rain", tags=["Reports"], status_code=201, dependencies=[Depends(Limit(10, 3600))])
def rain(x: RainIn, db: Session = Depends(get_session)):
    """Did it rain in your village? Stored without any name or number."""
    if not timedelta(0) <= datetime.now(IST).date() - x.day <= timedelta(days=7):
        raise HTTPException(422, "The day must be today or one of the last seven days.")
    _place(x.m, x.v)
    db.add(RainReport(day=x.day, lgd=x.m, village=x.v, rained=x.rained, mm=x.mm if x.rained else 0, source="web"))
    return {"ok": True}


class FeedbackIn(BaseModel):
    topic: Literal["forecast", "advice", "website", "other"]
    rating: int | None = Field(None, ge=1, le=5)
    text: str = Field("", max_length=2000)
    page: str = Field("", max_length=120)
    lang: Lang = "en"


@router.post("/feedback", tags=["Reports"], status_code=201, dependencies=[Depends(Limit(5, 3600))])
def feedback(x: FeedbackIn, db: Session = Depends(get_session)):
    if x.rating is None and not x.text.strip():
        raise HTTPException(422, "Please give a rating or write a few words.")
    db.add(Feedback(**x.model_dump()))
    return {"ok": True}


# --- Calls from message providers -------------------------------------------------------------------------

async def _twilio_form(request: Request) -> dict[str, str]:
    form = {k: str(v) for k, v in (await request.form()).items()}
    url = settings.public_url() + request.url.path + (f"?{request.url.query}" if request.url.query else "")
    if not gateway.twilio_signed(url, form, request.headers.get("x-twilio-signature", "")):
        raise HTTPException(403, "Wrong signature.")
    return form


@router.post("/hooks/twilio/message", include_in_schema=False)
def twilio_message(form: dict = Depends(_twilio_form), db: Session = Depends(get_session)):
    sender = form.get("From", "")
    channel = "whatsapp" if sender.startswith("whatsapp:") else "sms"
    reply = messages.as_text(messages.answer(db, channel, sender.removeprefix("whatsapp:"), form.get("Body", "")), channel)
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response><Message>{escape(reply)}</Message></Response>', media_type="application/xml")


TWILIO_STATUS = {"sent": "sent", "delivered": "delivered", "read": "read", "failed": "failed", "undelivered": "failed"}


@router.post("/hooks/twilio/status", include_in_schema=False)
def twilio_status(form: dict = Depends(_twilio_form), db: Session = Depends(get_session)):
    status = TWILIO_STATUS.get(form.get("MessageStatus", ""))
    if status:
        messages.record_status(db, form.get("MessageSid", ""), status, form.get("ErrorCode") and f"Twilio error {form['ErrorCode']}")
    return Response(status_code=204)


@router.get("/hooks/whatsapp", include_in_schema=False)
def whatsapp_hello(mode: str = Query(alias="hub.mode"), token: str = Query(alias="hub.verify_token"), challenge: str = Query(alias="hub.challenge")):
    want = settings.get("WHATSAPP_VERIFY_TOKEN")
    if not want or mode != "subscribe" or not hmac.compare_digest(token.encode(), want.encode()):
        raise HTTPException(403, "Wrong token.")
    return PlainTextResponse(challenge)


@router.post("/hooks/whatsapp", include_in_schema=False)
async def whatsapp_event(request: Request, later: BackgroundTasks):
    raw = await request.body()
    if not gateway.meta_signed(raw, request.headers.get("x-hub-signature-256", "")):
        raise HTTPException(403, "Wrong signature.")
    later.add_task(_whatsapp, await request.json())                            # answer Meta at once, work afterwards
    return {"ok": True}


_seen: dict[str, datetime] = {}                                                  # Meta repeats events it is unsure about


def _whatsapp(event: dict) -> None:
    for change in (c for e in event.get("entry", []) for c in e.get("changes", [])):
        value = change.get("value", {})
        for st in value.get("statuses", []):
            with session() as db:
                err = (st.get("errors") or [{}])[0]
                messages.record_status(db, st.get("id", ""), st.get("status", ""), err.get("title"))
        for m in value.get("messages", []):
            if m.get("id") in _seen:
                continue
            t = datetime.now(UTC)
            _seen[m.get("id", "")] = t
            for k in [k for k, v in _seen.items() if t - v > timedelta(days=1)]:
                del _seen[k]
            text = m.get("text", {}).get("body") or m.get("button", {}).get("text") or "help"
            phone = "+" + m["from"]
            with session() as db:
                reply = messages.as_text(messages.answer(db, "whatsapp", phone, text), "whatsapp")
            r = gateway.send_whatsapp(phone, reply, "", in_window=True)
            if r.status != "sent":
                log.warning("WhatsApp reply not sent: %s", r.error)


@router.post("/hooks/sms", include_in_schema=False)
async def sms_event(request: Request, later: BackgroundTasks, key: str = ""):
    """Incoming SMS from any Indian provider that can call a web address (form or JSON)."""
    want = settings.get("VARSHA_INBOUND_KEY")
    if not want or not hmac.compare_digest(key.encode(), want.encode()):
        raise HTTPException(403, "Wrong key.")
    x = await request.json() if "json" in request.headers.get("content-type", "") else dict(await request.form())
    x = {str(k).lower(): str(v) for k, v in x.items()}
    phone = next((x[k] for k in ("from", "sender", "mobile", "msisdn", "number") if x.get(k)), "")
    text = next((x[k] for k in ("text", "message", "content", "body") if k in x), "")
    digits = "".join(c for c in phone if c.isdigit())
    if len(digits) < 10:
        raise HTTPException(422, "No phone number.")
    later.add_task(_sms_reply, "+" + (digits if len(digits) > 10 else "91" + digits), text)
    return {"ok": True}


def _sms_reply(phone: str, text: str) -> None:
    with session() as db:
        parts = messages.answer(db, "sms", phone, text)
        s = db.scalar(select(Subscriber).where(Subscriber.channel == "sms", Subscriber.address == phone))
        lang = s.lang if s else "te"
    for p in parts:
        r = gateway.send_sms(phone, p.text, p.key, lang, p.blanks)
        if r.status != "sent":
            log.warning("SMS reply not sent: %s", r.error)
