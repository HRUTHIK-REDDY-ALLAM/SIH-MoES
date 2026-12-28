"""
Varsha: one web server for everything.

  /        the website (frontend/out)
  /data    the forecast as JSON files, free to use
  /api     advice, joining, reports, officers (documentation at /api/docs)

uvicorn backend.main:app --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select

from backend import api, db, officers, publish, security, settings
from backend.advice import NoForecast, NoSuchDay
from backend.scheduler import Scheduler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("varsha")


def first_officer() -> None:
    """Create the officer named in the environment, once. There is no default account."""
    name, password = settings.get("VARSHA_ADMIN_USER").lower(), settings.get("VARSHA_ADMIN_PASSWORD")
    if not (name and password):
        return
    if len(password) < security.MIN_PASSWORD:
        log.error("VARSHA_ADMIN_PASSWORD needs at least %d characters; no officer was created", security.MIN_PASSWORD)
        return
    with db.session() as s:
        if s.scalar(select(db.Officer).where(db.Officer.username == name)) is None:
            s.add(db.Officer(username=name, name="Administrator", password=security.hash_password(password)))
            log.info("officer %s created", name)


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.engine()
    first_officer()
    scheduler = Scheduler()
    scheduler.start()
    yield
    scheduler.close()


app = FastAPI(
    title="Varsha: monsoon onset, dry spells and crop advice for every village of Telangana",
    description="Built by Team Utkarsh, Smart India Hackathon 2025 winners, for SIH 2026 problem statement 26086 (Ministry of Earth "
                "Sciences). Forecast files are at /data (latest.json, map.json, mandal/{LGD code}.json). All data comes from real, "
                "public observations and forecast models.",
    version="2.0.0", docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json", lifespan=lifespan)

CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self' data:; connect-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'")
DOCS_CSP = CSP                                                              # FastAPI's documentation page brings its viewer from elsewhere
for part, host in (("script-src", "https://cdn.jsdelivr.net"), ("style-src", "https://cdn.jsdelivr.net"), ("img-src", "https://fastapi.tiangolo.com")):
    DOCS_CSP = DOCS_CSP.replace(f"{part} 'self'", f"{part} 'self' {host}")


@app.middleware("http")
async def headers(request: Request, call_next):
    r = await call_next(request)
    path = request.url.path
    r.headers["Content-Security-Policy"] = DOCS_CSP if path == "/api/docs" else CSP
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    r.headers["Permissions-Policy"] = "geolocation=(self), camera=(), microphone=(), payment=()"
    if settings.public_url().startswith("https://"):
        r.headers["Strict-Transport-Security"] = "max-age=31536000"
    if path.startswith("/_next/static/"):
        r.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    else:
        r.headers["Cache-Control"] = "no-cache"                              # ask each time; unchanged files cost one small answer
    return r


app.add_middleware(GZipMiddleware, minimum_size=1000)
# The forecast is open data, so other websites may read /data and /api/advice. Cookies are never shared.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=[])


@app.exception_handler(NoForecast)
async def not_ready(_: Request, __: NoForecast):
    return JSONResponse({"detail": "The first forecast is being made. Please try again in a few minutes."}, 503, {"Retry-After": "120"})


@app.exception_handler(NoSuchDay)
async def no_such_day(_: Request, e: NoSuchDay):
    return JSONResponse({"detail": f"No forecast is published for {e}. The past dates are listed in /data/latest.json."}, 404)


@app.exception_handler(RequestValidationError)
async def bad_input(_: Request, e: RequestValidationError):
    """Short, readable, and without repeating what was sent."""
    return JSONResponse({"detail": "; ".join(f"{'.'.join(str(x) for x in i['loc'][1:])}: {i['msg']}" for i in e.errors()[:5])}, 422)


app.include_router(api.router)
app.include_router(officers.router)
app.mount("/data", StaticFiles(directory=publish.public_dir()), name="data")
if (settings.frontend_dir() / "index.html").exists():
    app.mount("/", StaticFiles(directory=settings.frontend_dir(), html=True), name="site")
else:
    @app.get("/", include_in_schema=False)
    def no_site():
        return {"service": "Varsha", "api": "/api/docs", "data": "/data/latest.json",
                "website": "not built; run npm run build in frontend/, or npm run dev for development"}
