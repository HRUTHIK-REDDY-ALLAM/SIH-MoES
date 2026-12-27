"""
Varsha: what the server has to remember. Forecasts are files, not rows, so this stays small.

SQLite by default (one file in the data volume). Any other SQLAlchemy URL works too,
for example postgresql+psycopg://user:password@host/varsha

Personal data: a phone number is kept only while its owner wants messages. STOP
deletes it. The message log keeps the last four digits.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from functools import lru_cache

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from backend import settings


def now() -> datetime:
    """Times are stored in UTC, without a time zone."""
    return datetime.now(UTC).replace(tzinfo=None)


def utc(at: datetime | None) -> datetime | None:
    """A stored time for the outside world: with its time zone, so nobody has to guess."""
    return at and at.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    pass


class Officer(Base):
    __tablename__ = "officers"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    district: Mapped[str | None] = mapped_column(String(60))                 # None: the whole state
    password: Mapped[str] = mapped_column(String(200))                       # scrypt hash
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_login: Mapped[datetime | None] = mapped_column(DateTime)


class Login(Base):
    """An open officer session. Only a hash of the cookie is stored."""
    __tablename__ = "logins"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    officer_id: Mapped[int] = mapped_column(ForeignKey("officers.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class Subscriber(Base):
    """A phone number (SMS, WhatsApp) or a browser (push) that asked for advice."""
    __tablename__ = "subscribers"
    __table_args__ = (UniqueConstraint("channel", "address"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    channel: Mapped[str] = mapped_column(String(10))                         # sms, whatsapp, push
    address: Mapped[str] = mapped_column(String(700))                        # phone number or push endpoint
    keys: Mapped[dict | None] = mapped_column(JSON)                          # push encryption keys
    lang: Mapped[str] = mapped_column(String(2), default="te")
    lgd: Mapped[int] = mapped_column(Integer, index=True)
    village: Mapped[int | None] = mapped_column(Integer)
    crop: Mapped[str] = mapped_column(String(20))
    soil: Mapped[str] = mapped_column(String(5))
    sown: Mapped[date | None] = mapped_column(Date)
    consent_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_inbound: Mapped[datetime | None] = mapped_column(DateTime)          # opens WhatsApp's 24-hour window
    last_sent: Mapped[datetime | None] = mapped_column(DateTime)
    last_advice: Mapped[str | None] = mapped_column(String(60))


class Review(Base):
    """An officer's decision on the advice of one mandal for one issue date."""
    __tablename__ = "reviews"
    issue: Mapped[date] = mapped_column(Date, primary_key=True)
    lgd: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(10))                          # approved, held
    note: Mapped[dict | None] = mapped_column(JSON)                          # {"te": ..., "hi": ..., "en": ...}
    officer: Mapped[str] = mapped_column(String(60))
    at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("subscriber_id", "issue"),)           # nobody gets the same day's advice twice
    id: Mapped[int] = mapped_column(primary_key=True)
    direction: Mapped[str] = mapped_column(String(3))                        # in, out
    subscriber_id: Mapped[int | None] = mapped_column(ForeignKey("subscribers.id", ondelete="SET NULL"))
    issue: Mapped[date | None] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(String(10))
    to: Mapped[str] = mapped_column(String(20))                              # masked
    lgd: Mapped[int | None] = mapped_column(Integer)
    lang: Mapped[str] = mapped_column(String(2))
    body: Mapped[str] = mapped_column(Text)
    parts: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(12))                          # queued, sent, delivered, read, failed, received
    provider: Mapped[str | None] = mapped_column(String(20))
    provider_id: Mapped[str | None] = mapped_column(String(120), index=True)
    error: Mapped[str | None] = mapped_column(String(300))
    at: Mapped[datetime] = mapped_column(DateTime, default=now)


class RainReport(Base):
    """What a farmer or officer saw. Ground truth for the village scale."""
    __tablename__ = "rain_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    lgd: Mapped[int] = mapped_column(Integer)
    village: Mapped[int | None] = mapped_column(Integer)
    rained: Mapped[bool] = mapped_column(Boolean)
    mm: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(10))                          # web, sms, whatsapp
    at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Feedback(Base):
    __tablename__ = "feedback"
    id: Mapped[int] = mapped_column(primary_key=True)
    topic: Mapped[str] = mapped_column(String(20))
    rating: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    page: Mapped[str] = mapped_column(String(120), default="")
    lang: Mapped[str] = mapped_column(String(2), default="en")
    at: Mapped[datetime] = mapped_column(DateTime, default=now)


@lru_cache(maxsize=1)
def engine():
    url = settings.database_url()
    e = create_engine(url, pool_pre_ping=True, **({"connect_args": {"timeout": 30}} if url.startswith("sqlite") else {}))
    if url.startswith("sqlite"):
        @event.listens_for(e, "connect")
        def _pragmas(conn, _):
            for q in ("PRAGMA journal_mode=WAL", "PRAGMA foreign_keys=ON"):
                conn.execute(q)
    Base.metadata.create_all(e)
    return e


@contextmanager
def session() -> Iterator[Session]:
    """Commits when the block ends well, rolls back when it does not."""
    with sessionmaker(engine(), expire_on_commit=False)() as s, s.begin():
        yield s


def get_session() -> Iterator[Session]:
    """FastAPI dependency."""
    with session() as s:
        yield s
