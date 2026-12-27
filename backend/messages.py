"""
Varsha: who gets which message, and what happens when a farmer writes.

Joining     a farmer writes from their own phone (the website prepares the text), which proves the
            number is theirs and records consent. Browsers join with the notification prompt.
Sending     only when the advice changed, or once a week; only for mandals an officer approved,
            unless VARSHA_SEND=auto
Leaving     STOP deletes the number
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend import advice as ad, gateway, settings
from backend.daily import IST
from backend.db import Message, RainReport, Review, Subscriber, now, session
from backend.understand import understand
from impact import water_balance as wb

log = logging.getLogger("varsha.messages")
QUIET_DAYS, WINDOW = 7, timedelta(hours=24)
KEEP_LOG_DAYS = 180
_sending = threading.Lock()


def mask(address: str, channel: str) -> str:
    return "browser" if channel == "push" else f"...{address[-4:]}"


def link(p: ad.Place, crop: str, soil: str | None, sown: date | None, lang: str) -> str:
    """The page with the same place, crop, soil and sowing date. The soil is left out when it is the one on the soil map."""
    q = f"m={p.mandal['lgd']}" + (f"&v={p.village['code']}" if p.village else "") + f"&c={crop}"
    q += (f"&g={soil}" if soil and soil != p.soil else "") + (f"&s={sown.isoformat()}" if sown else "") + f"&l={lang}"
    if ad.viewing():
        q += f"&on={ad.viewing().isoformat()}"
    return f"{settings.public_url()}/farmer/?{q}"


# --- Sending -------------------------------------------------------------------------------------

def _due(s: Subscriber, key: str) -> bool:
    return s.last_advice != key or s.last_sent is None or now() - s.last_sent > timedelta(days=QUIET_DAYS)


def _advice_for(s: Subscriber) -> tuple[ad.Place, dict, str] | None:
    p = ad.place(s.lgd, s.village) or ad.place(s.lgd)
    if p is None:
        return None
    a = ad.advice(p, s.crop, s.soil, s.sown, s.lang)
    return p, a, "|".join((s.crop, a["main"]["rule"], a["extra"]["rule"] if a["extra"] else "", a["stage"]))


def _deliver(s: Subscriber, p: ad.Place, a: dict, note: str | None) -> tuple[str, int, gateway.Sent]:
    """(text, SMS parts, result) for one subscriber."""
    url = link(p, s.crop, s.soil, s.sown, s.lang)
    if s.channel == "sms":
        body, t = ad.sms(p, a, s.lang), ad.sms_template(a["main"]["rule"], s.lang)
        v = ad.sms_values(p, a, s.lang)
        return body, ad.parts(body), gateway.send_sms(s.address, body, a["main"]["rule"], s.lang, [v[k] for k in ad.placeholders(t)])
    body = ad.letter(p, a, s.lang, url, note)
    if s.channel == "whatsapp":
        return body, 1, gateway.send_whatsapp(s.address, body, p.name(s.lang), bool(s.last_inbound and now() - s.last_inbound < WINDOW))
    m = a["main"]
    title = f"{p.name(s.lang)}: {m['title']}"
    body = "\n".join([m["text"], *m["do"][:1], *([note] if note else [])])
    return f"{title}\n{body}", 1, gateway.send_push(s.address, s.keys or {}, {"title": title, "body": body, "url": url, "lang": s.lang})


def send_due(lgds: list[int] | None = None, retry_failed: bool = False) -> dict:
    """Send today's advice to everyone who should get it. Safe to call again: nobody gets it twice."""
    with _sending:
        issue = date.fromisoformat(ad.published("latest.json")["issue"])
        tally = {"issue": issue.isoformat(), "sent": 0, "failed": 0, "gone": 0, "unchanged": 0, "waiting_for_review": 0}
        with session() as db:
            reviews = {r.lgd: r for r in db.scalars(select(Review).where(Review.issue == issue))}
            if retry_failed:
                failed = delete(Message).where(Message.issue == issue, Message.direction == "out", Message.status == "failed")
                db.execute(failed.where(Message.lgd.in_(lgds)) if lgds is not None else failed)
            had = set(db.scalars(select(Message.subscriber_id).where(Message.issue == issue, Message.direction == "out")))
            q = select(Subscriber)
            people = db.scalars(q.where(Subscriber.lgd.in_(lgds)) if lgds is not None else q).all()
            db.execute(delete(Message).where(Message.at < now() - timedelta(days=KEEP_LOG_DAYS)))
        jobs = []
        for s in people:
            r = reviews.get(s.lgd)
            if (r and r.status == "held") or (r is None and settings.review_first()):
                tally["waiting_for_review"] += 1
                continue
            got = _advice_for(s)
            if s.id in had or got is None or not _due(s, got[2]):
                tally["unchanged"] += 1
                continue
            jobs.append((s, *got, (r.note or {}).get(s.lang) if r else None))

        def one(job):
            s, p, a, key, note = job
            try:
                with session() as db:                                         # reserve first, so a crash cannot send twice
                    m = Message(direction="out", subscriber_id=s.id, issue=issue, channel=s.channel, to=mask(s.address, s.channel),
                                lgd=s.lgd, lang=s.lang, body="", status="queued")
                    db.add(m)
                    db.flush()
                    mid = m.id
            except IntegrityError:
                return "unchanged"
            body, n, r = _deliver(s, p, a, note)
            with session() as db:
                m = db.get(Message, mid)
                m.body, m.parts, m.provider, m.provider_id, m.error = body, n, r.provider, r.provider_id, r.error
                m.status = r.status                                          # sent, failed, or gone: the address no longer exists
                who = db.get(Subscriber, s.id)
                if who and r.status == "sent":
                    who.last_sent, who.last_advice = now(), key
                elif who and r.status == "gone":
                    db.delete(who)
            return m.status

        with ThreadPoolExecutor(8) as pool:
            for status in pool.map(one, jobs):
                tally[status] += 1
        if jobs:
            log.info("advice of %s: %s", issue, tally)
        return tally


# --- A farmer writes ---------------------------------------------------------------------------------

@dataclass
class Part:
    """One piece of a reply. `key` and `blanks` are for providers that may only send registered templates."""
    key: str
    blanks: list
    text: str


def _say(kind: str, lang: str, **v) -> Part:
    t = ad.texts()["replies"][kind][lang]
    return Part(f"reply_{kind}", [v[k] for k in ad.placeholders(t)], t.format(**v))


def answer(db: Session, channel: str, phone: str, text: str, today: date | None = None) -> list[Part]:
    """Do what the message asks and return the reply. Everything is decided here, whatever the provider."""
    today = today or datetime.now(IST).date()
    s = db.scalar(select(Subscriber).where(Subscriber.channel == channel, Subscriber.address == phone))
    try:
        u = understand(text, today)
    except ad.NoForecast:
        return [_say("no_forecast", s.lang if s else "te")]
    lang = u.lang or (s.lang if s else "te")
    db.add(Message(direction="in", subscriber_id=s.id if s else None, channel=channel, to=mask(phone, channel), lgd=s.lgd if s else None,
                   lang=lang, body=text[:500], status="received"))
    if s:
        s.last_inbound, s.lang = now(), lang

    if u.command == "stop":
        if s:
            db.delete(s)
        return [_say("stopped", lang)]
    if u.options:
        crop = f" {u.crop}" if u.crop else ""
        return [_say("which_place", lang, options="; ".join(f"{code}{crop} ({name})" for code, name in u.options))]
    if s is None and not u.lgd:
        return [_say("help" if u.command == "help" else "need_place", lang)]
    if u.command == "rain":                                                  # anyone may report rain, with or without joining
        p = ad.place(u.lgd, u.village) if u.lgd else ad.place(s.lgd, s.village) or ad.place(s.lgd)
        db.add(RainReport(day=u.day, lgd=p.mandal["lgd"], village=p.village["code"] if p.village else None,
                          rained=bool(u.rained), mm=u.mm, source=channel))
        return [_say("thanks_rain", lang, place=p.name(lang))]
    if u.command == "help":
        return [_say("help", lang)]

    changed = bool(u.lgd or u.crop or u.sown or u.soil)
    if u.lgd:
        p = ad.place(u.lgd, u.village)
        if s is None:
            s = Subscriber(channel=channel, address=phone, lang=lang, last_inbound=now(), lgd=u.lgd,
                           crop=u.crop or next(c for c, _ in p.mandal["crops"]), soil=u.soil or p.soil)
            db.add(s)
        elif not u.soil and (u.lgd, u.village) != (s.lgd, s.village):
            s.soil = p.soil
        s.lgd, s.village = u.lgd, u.village
    if u.crop and u.crop != s.crop:
        s.crop, s.sown = u.crop, None
    s.sown, s.soil = u.sown or s.sown, u.soil or s.soil
    p, a, key = _advice_for(s)
    s.last_sent, s.last_advice = now(), key
    rule = a["main"]["rule"]
    v = ad.sms_values(p, a, lang)
    body = ad.sms(p, a, lang) if channel == "sms" else ad.letter(p, a, lang, link(p, s.crop, s.soil, s.sown, lang))
    advice = Part(rule, [v[k] for k in ad.placeholders(ad.sms_template(rule, lang))], body)
    crop = wb.crop_params()["crops"][s.crop]["name"][lang]
    return [_say("joined", lang, place=p.name(lang), crop=crop), advice] if changed else [advice]


def as_text(parts: list[Part], channel: str) -> str:
    return ("\n\n" if channel == "whatsapp" else " ").join(p.text for p in parts)


def join_text(lgd: int, village: int | None, crop: str, soil: str, sown: date | None, lang: str) -> str:
    """The text the website puts into WhatsApp or the SMS app."""
    return " ".join(["VARSHA", str(village or lgd), crop.upper(), "BLACK" if soil == "heavy" else "RED",
                     *([f"SOWN {sown.day}/{sown.month}/{sown.year}"] if sown else []), {"en": "ENGLISH", "te": "TELUGU", "hi": "HINDI"}[lang]])


def record_status(db: Session, provider_id: str, status: str, error: str | None = None) -> None:
    """Delivery report from a provider. Late or repeated reports never turn a delivered message back into a sent one."""
    order = ("queued", "sent", "delivered", "read")
    m = db.scalar(select(Message).where(Message.provider_id == provider_id))
    if m is None:
        return
    if status == "failed":
        m.status, m.error = "failed", (error or "The provider could not deliver it.")[:300]
    elif status in order and (m.status not in order or order.index(status) > order.index(m.status)):
        m.status = status


def counts(db: Session) -> dict:
    """How many people joined, by mandal and channel. Never who."""
    out: dict[int, dict[str, int]] = {}
    for lgd, channel, n in db.execute(select(Subscriber.lgd, Subscriber.channel, func.count()).group_by(Subscriber.lgd, Subscriber.channel)):
        out.setdefault(lgd, {})[channel] = n
    return out


def still_open(db: Session, issue: date) -> dict[int, int]:
    """People without a message of this issue, by mandal."""
    had = select(Message.subscriber_id).where(Message.issue == issue, Message.direction == "out", Message.subscriber_id.is_not(None))
    return dict(db.execute(select(Subscriber.lgd, func.count()).where(Subscriber.id.not_in(had)).group_by(Subscriber.lgd)).all())
