"""Varsha: officer passwords, login sessions, and limits on how often anonymous visitors may write."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend import settings
from backend.db import Login, Officer, get_session, now

COOKIE = "varsha_officer"
SESSION_HOURS = 12
MIN_PASSWORD = 10
_N, _R, _P = 2 ** 15, 8, 3                                                    # scrypt cost (OWASP password storage guide)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, maxmem=2 ** 26, dklen=32)
    return f"scrypt${_N}${_R}${_P}${base64.b64encode(salt).decode()}${base64.b64encode(key).decode()}"


def check_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, key = stored.split("$")
    got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), maxmem=2 ** 26, dklen=32)
    return hmac.compare_digest(got, base64.b64decode(key))


_NOBODY = hash_password(secrets.token_hex(8))                                 # so unknown names take as long as wrong passwords


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def login(db: Session, username: str, password: str) -> tuple[Officer, str] | None:
    officer = db.scalar(select(Officer).where(Officer.username == username.strip().lower(), Officer.active))
    if not check_password(password, officer.password if officer else _NOBODY) or officer is None:
        return None
    token = secrets.token_urlsafe(32)
    db.execute(delete(Login).where(Login.expires_at < now()))
    db.add(Login(token=_hash_token(token), officer_id=officer.id, expires_at=now() + timedelta(hours=SESSION_HOURS)))
    officer.last_login = now()
    return officer, token


def logout(db: Session, token: str) -> None:
    db.execute(delete(Login).where(Login.token == _hash_token(token)))


def same_site(request: Request) -> None:
    """Reject writes that another website makes a visitor's browser send."""
    origin = request.headers.get("origin")                                    # browsers always send it with a write
    allowed = {request.headers.get("host"), request.headers.get("x-forwarded-host"), urlsplit(settings.public_url()).netloc}
    if origin and urlsplit(origin).netloc not in allowed:
        raise HTTPException(403, "This request came from another website.")


def signed_in(request: Request, db: Session = Depends(get_session)) -> Officer | None:
    """FastAPI dependency: the officer who is signed in, or None."""
    token = request.cookies.get(COOKIE)
    return db.scalar(select(Officer).join(Login).where(Login.token == _hash_token(token), Login.expires_at > now(), Officer.active)) if token else None


def officer(request: Request, found: Officer | None = Depends(signed_in)) -> Officer:
    """FastAPI dependency: only for officers."""
    if request.method not in ("GET", "HEAD"):
        same_site(request)
    if found is None:
        raise HTTPException(401, "Please sign in.")
    return found


class Limit:
    """At most `times` calls per `seconds` from one address. In memory, one server process."""

    def __init__(self, times: int, seconds: int):
        self.times, self.seconds = times, seconds
        self.seen: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def hit(self, key: str) -> None:
        t = time.monotonic()
        with self.lock:
            q = self.seen[key]
            while q and q[0] < t - self.seconds:
                q.popleft()
            if len(q) >= self.times:
                raise HTTPException(429, "Too many tries. Please wait a few minutes.", headers={"Retry-After": str(self.seconds)})
            q.append(t)
            if len(self.seen) > 10_000:
                for k in [k for k, v in self.seen.items() if not v or v[-1] < t - self.seconds]:
                    del self.seen[k]

    def __call__(self, request: Request) -> None:
        same_site(request)
        self.hit(request.client.host if request.client else "?")
