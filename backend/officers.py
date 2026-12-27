"""Varsha: the officer console. Review the advice of a mandal, add a local note, send it, and see what was delivered."""

from __future__ import annotations

import logging
import threading
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend import advice as ad, gateway, messages, settings
from backend.daily import IST
from backend.db import Feedback, Login, Message, Officer, RainReport, Review, get_session, now, utc
from backend.security import COOKIE, MIN_PASSWORD, SESSION_HOURS, Limit, check_password, hash_password, login, logout, officer, same_site, signed_in
from data import observations

log = logging.getLogger("varsha.officers")
router = APIRouter(prefix="/api/officer", tags=["Officers"])
_tries = Limit(8, 600)
_last: dict = {"sending": False, "result": None}


class LoginIn(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)


def _me(o: Officer) -> dict:
    return {"username": o.username, "name": o.name, "district": o.district}


@router.post("/login")
def sign_in(x: LoginIn, request: Request, response: Response, db: Session = Depends(get_session)):
    same_site(request)
    _tries.hit(request.client.host if request.client else "?")
    _tries.hit("name:" + x.username.strip().lower())
    got = login(db, x.username, x.password)
    if got is None:
        raise HTTPException(401, "The user name or password is not right.")
    response.set_cookie(COOKIE, got[1], max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict", path="/api/officer",
                        secure=settings.public_url().startswith("https://"))
    return _me(got[0])


@router.post("/logout")
def sign_out(request: Request, response: Response, db: Session = Depends(get_session)):
    same_site(request)
    if request.cookies.get(COOKIE):
        logout(db, request.cookies[COOKIE])
    response.delete_cookie(COOKIE, path="/api/officer")
    return {"ok": True}


@router.get("/me")
def me(o: Officer | None = Depends(signed_in)):
    """The signed-in officer, or null."""
    return o and _me(o)


class PasswordIn(BaseModel):
    old: str = Field(max_length=200)
    new: str = Field(min_length=MIN_PASSWORD, max_length=200)


@router.post("/password")
def change_password(x: PasswordIn, o: Officer = Depends(officer), db: Session = Depends(get_session)):
    if not check_password(x.old, o.password):
        raise HTTPException(403, "The old password is not right.")
    o.password = hash_password(x.new)
    for s in db.scalars(select(Login).where(Login.officer_id == o.id)):          # signs out every other device too
        db.delete(s)
    return {"ok": True}


# --- Review and send ----------------------------------------------------------------------------------

def _allowed(o: Officer) -> set[int]:
    m = observations.mandals()
    return set(m.lgd[m.district == o.district] if o.district else m.lgd)


def _in_district(o: Officer, lgds: list[int]) -> None:
    if not set(lgds) <= _allowed(o):
        raise HTTPException(403, "One of these mandals is outside your district.")


def _issue() -> date:
    return date.fromisoformat(ad.published("latest.json")["issue"])


@router.get("/overview")
def overview(o: Officer = Depends(officer), db: Session = Depends(get_session)):
    mine, issue = _allowed(o), _issue()
    people = {k: v for k, v in messages.counts(db).items() if k in mine}
    tally = dict(db.execute(select(Message.status, func.count()).where(Message.issue == issue, Message.direction == "out", Message.lgd.in_(mine))
                            .group_by(Message.status)).all())
    return {"issue": issue, "review_first": settings.review_first(), "channels": {k: bool(v) for k, v in gateway.channels().items()},
            "people": people, "open": {k: n for k, n in messages.still_open(db, issue).items() if k in mine}, "today": tally,
            "sending": _last["sending"], "result": _last["result"],
            "reviews": {r.lgd: {"status": r.status, "note": r.note, "officer": r.officer, "at": utc(r.at)} for r in
                        db.scalars(select(Review).where(Review.issue == issue)) if r.lgd in mine}}


class ReviewIn(BaseModel):
    lgds: list[int] = Field(min_length=1, max_length=600)
    status: Literal["approved", "held", "none"]
    note: dict[Literal["en", "te", "hi"], str] = Field(default_factory=dict)


@router.post("/review")
def review(x: ReviewIn, o: Officer = Depends(officer), db: Session = Depends(get_session)):
    """Approve or hold today's advice for some mandals. `none` takes the decision back."""
    _in_district(o, x.lgds)
    if any(len(t) > 200 for t in x.note.values()):
        raise HTTPException(422, "A note can have up to 200 letters.")
    issue, note = _issue(), {k: v.strip() for k, v in x.note.items() if v.strip()}
    for lgd in set(x.lgds):
        r = db.get(Review, (issue, lgd))
        if x.status == "none":
            if r:
                db.delete(r)
            continue
        if r is None:
            r = Review(issue=issue, lgd=lgd)
            db.add(r)
        r.status, r.note, r.officer, r.at = x.status, note or None, o.username, now()
    return {"ok": True}


class SendIn(BaseModel):
    lgds: list[int] | None = Field(None, max_length=600)
    retry_failed: bool = False


@router.post("/send", status_code=202)
def send(x: SendIn, o: Officer = Depends(officer)):
    """Send approved advice now. Runs in the background; /overview shows the result."""
    lgds = sorted(_allowed(o) if x.lgds is None else set(x.lgds))
    _in_district(o, lgds)
    if _last["sending"]:
        raise HTTPException(409, "Messages are being sent right now.")
    _last.update(sending=True, result=None)

    def work():
        try:
            _last["result"] = messages.send_due(lgds, x.retry_failed)
        except Exception as e:
            log.exception("sending failed")
            _last["result"] = {"error": f"{type(e).__name__}"}
        finally:
            _last["sending"] = False

    threading.Thread(target=work, name="varsha-send", daemon=True).start()
    return {"started": True}


@router.get("/messages")
def message_log(before: int | None = None, status: str | None = None, o: Officer = Depends(officer), db: Session = Depends(get_session)):
    """Newest first, 50 at a time. Phone numbers are masked."""
    q = select(Message).where(Message.lgd.in_(_allowed(o)) if o.district else True).order_by(Message.id.desc()).limit(50)
    if before:
        q = q.where(Message.id < before)
    if status:
        q = q.where(Message.status == status)
    return [{"id": m.id, "direction": m.direction, "channel": m.channel, "to": m.to, "lgd": m.lgd, "lang": m.lang, "body": m.body,
             "parts": m.parts, "status": m.status, "error": m.error, "at": utc(m.at)} for m in db.scalars(q)]


@router.get("/reports")
def reports(o: Officer = Depends(officer), db: Session = Depends(get_session)):
    """Rain reports of the last 14 days next to the measured rain, and feedback about the site."""
    since = datetime.now(IST).date() - timedelta(days=14)
    mine = _allowed(o)
    out = []
    for r in db.scalars(select(RainReport).where(RainReport.day >= since).order_by(RainReport.id.desc()).limit(500)):
        if r.lgd not in mine:
            continue
        p = ad.place(r.lgd, r.village) or ad.place(r.lgd)
        rec = p.mandal["recent"]
        k = (r.day - date.fromisoformat(rec["start"])).days
        out.append({"day": r.day, "lgd": r.lgd, "place": p.name("en"), "mandal": p.mandal["name"], "rained": r.rained, "mm": r.mm,
                    "source": r.source, "measured_mm": rec["mm"][k] if 0 <= k < len(rec["mm"]) else None})
    said = [] if o.district else [{"topic": f.topic, "rating": f.rating, "text": f.text, "page": f.page, "lang": f.lang, "at": utc(f.at)}
                                  for f in db.scalars(select(Feedback).order_by(Feedback.id.desc()).limit(100))]
    return {"rain": out, "feedback": said}
