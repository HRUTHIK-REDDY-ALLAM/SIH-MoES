"""
Varsha: settings from the environment (or a .env file next to the README).

Everything works without any of them. Message providers are switched on by
giving their keys; until then the site says that they are not set up.
See .env.example for what each one means.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from data.observations import runtime_dir
from data.paths import ROOT

load_dotenv(ROOT / ".env")


def get(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def public_url() -> str:
    """Address people use to reach this site, without a final slash."""
    return get("VARSHA_PUBLIC_URL", "http://localhost:8000").rstrip("/")


def database_url() -> str:
    return get("VARSHA_DATABASE_URL") or f"sqlite:///{(runtime_dir() / 'app.db').as_posix()}"


def review_first() -> bool:
    """True: an officer approves the advice of a mandal before it is sent. False: it is sent straight after the daily run."""
    return get("VARSHA_SEND", "reviewed").lower() != "auto"


def run_times() -> list[tuple[int, int]]:
    """Daily run times, Indian time. Empty switches the built-in scheduler off."""
    raw = os.environ.get("VARSHA_RUN_AT", "07:00,11:00,15:00,19:00")
    return sorted((int(h), int(m)) for h, m in (t.split(":") for t in raw.replace(" ", "").split(",") if t))


def frontend_dir() -> Path:
    return Path(get("VARSHA_FRONTEND_DIR") or ROOT / "frontend" / "out")
