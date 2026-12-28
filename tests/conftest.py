"""
pytest                        everything that needs no internet (about a minute)
pytest -m network             the live sources and today's forecast (downloads about 100 MB)
"""

import atexit
import os
import re
import shutil
import tempfile
from pathlib import Path

import pytest

TMP = Path(tempfile.mkdtemp(prefix="varsha-test-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)

# The tests never see the settings, the database or the message keys of this computer. An empty value also keeps .env out.
for name in re.findall(r"^([A-Z][A-Z0-9_]+)=", (Path(__file__).parents[1] / ".env.example").read_text(encoding="utf-8"), re.M):
    os.environ[name] = ""
URL = "https://varsha.example"
os.environ.update(VARSHA_RUNTIME_DIR=str(TMP / "runtime"), VARSHA_PUBLIC_DIR=str(TMP / "public"), VARSHA_PUBLIC_URL=URL,
                  VARSHA_RUN_AT="", VARSHA_FRONTEND_DIR=str(TMP / "no-site"))


def pytest_configure():
    import build

    build.strict_zip()


def pytest_collection_modifyitems(config, items):
    if "network" not in (config.option.markexpr or ""):
        for item in items:
            if "network" in item.keywords:
                item.add_marker(pytest.mark.skip(reason="needs the internet: pytest -m network"))


@pytest.fixture(scope="session")
def obs():
    from data import observations

    return observations.load(include_recent=False)


@pytest.fixture(scope="session")
def clim(obs):
    from models.climatology import Climatology

    return Climatology(obs)


@pytest.fixture(scope="session")
def published():
    """The folder with the forecast of 2 July 2026."""
    import build

    build.everything()
    return TMP / "public"


@pytest.fixture
def db(published):
    """An empty database."""
    from backend import db as store

    with store.session() as s:
        for table in reversed(store.Base.metadata.sorted_tables):
            s.execute(table.delete())
    return store


@pytest.fixture
def web(db):
    """The whole server, as a visitor's browser sees it."""
    from fastapi.testclient import TestClient

    from backend import api, officers
    from backend.main import app
    from backend.security import Limit

    limits = [d.dependency for r in api.router.routes for d in r.dependencies if isinstance(d.dependency, Limit)]
    assert len(limits) >= 4
    for limit in (*limits, officers._tries):
        limit.seen.clear()                                             # every test starts as a new visitor
    with TestClient(app, base_url=URL) as client:
        yield client
