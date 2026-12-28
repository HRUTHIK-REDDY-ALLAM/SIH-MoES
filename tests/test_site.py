"""The built website (npm run build in frontend/): complete, self-contained, with working links and the credits."""

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import pytest

ROOT = Path(__file__).parents[1]
OUT = ROOT / "frontend" / "out"
pytestmark = pytest.mark.skipif(not (OUT / "index.html").exists(), reason="the website is not built: npm run build in frontend/")
PAGES = ["", "maps", "farmer", "messages", "bulletin", "season", "accuracy", "about", "data-status", "help", "policies", "sitemap", "feedback", "officer"]


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.tags, self.text, self._skip = [], [], 0
        self.feed(path.read_text(encoding="utf-8"))

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        self._skip += tag in ("script", "style")

    def handle_endtag(self, tag):
        self._skip -= tag in ("script", "style")

    def handle_data(self, data):
        if not self._skip:
            self.text.append(data)

    def all(self, tag, key):
        return [a[key] for t, a in self.tags if t == tag and key in a]


@pytest.fixture(scope="module")
def pages():
    return {p: Page(OUT / p / "index.html") for p in PAGES} | {"404": Page(OUT / "404.html")}


def file_of(href):
    """The file a server sends for an address inside the site."""
    f = OUT / urlsplit(href).path.lstrip("/")
    return f / "index.html" if href.split("?")[0].split("#")[0].endswith("/") else f


def test_each_page_has_its_own_title_and_the_credits(pages):
    titles = [re.search("<title>(.*?)</title>", (OUT / p / "index.html").read_text(encoding="utf-8")).group(1) for p in PAGES]
    assert len(set(titles)) == len(titles) and all("Varsha" in t for t in titles)
    for name, p in pages.items():
        text = " ".join(p.text)
        assert "Team Utkarsh" in text and "Smart India Hackathon 2025" in text, name
        assert p.all("html", "lang") == ["en"] and [t for t, _ in p.tags].count("main") == 1 and p.all("meta", "content"), name


def test_it_never_claims_to_be_an_official_site(pages):
    for name, p in pages.items():
        assert re.search("not an official", " ".join(p.text), re.I), name


def test_links_lead_somewhere(pages):
    seen = {h for p in pages.values() for h in p.all("a", "href") if h.startswith("/") and not h.startswith(("/api/", "/data/"))}
    assert len(seen) > 12
    missing = [h for h in seen if not file_of(h).exists()]
    assert not missing
    ids = {name: {i for _, a in p.tags if (i := a.get("id"))} for name, p in pages.items()}
    for h in seen:
        u = urlsplit(h)
        if u.fragment:
            assert u.fragment in ids[u.path.strip("/")], h


def test_nothing_is_loaded_from_other_websites(pages):
    for name, p in pages.items():
        loaded = p.all("script", "src") + p.all("img", "src") + [a["href"] for t, a in p.tags if t == "link" and a.get("rel") in ("stylesheet", "preload", "icon", "manifest")]
        assert loaded and all(x.startswith(("/", "data:")) and not x.startswith("//") for x in loaded), name
        assert all(file_of(x).exists() for x in loaded if x.startswith("/")), name
    css = "".join(f.read_text(encoding="utf-8") for f in OUT.glob("_next/static/**/*.css"))
    assert len(css) > 10_000 and not re.search(r"url\(['\"]?(https?:)?//", css) and "@import" not in css


def test_it_can_be_installed_on_a_phone():
    m = json.loads((OUT / "manifest.webmanifest").read_text(encoding="utf-8"))
    assert m["name"] and m["display"] == "standalone" and all(file_of(i["src"]).exists() for i in m["icons"])
    assert {i["sizes"] for i in m["icons"]} >= {"192x192", "512x512"} and (OUT / "sw.js").exists()


def test_maps_draw_every_mandal():
    from data.paths import REFERENCE_DIR

    lgd = {line.split(",")[0] for line in (REFERENCE_DIR / "mandals.csv").read_text(encoding="utf-8").splitlines()[1:]}
    drawn = set(re.findall(r"\b\d+\b", (OUT / "geo" / "mandals.json").read_text(encoding="utf-8")))
    assert len(lgd) == 588 and lgd <= drawn


def test_the_server_delivers_the_site(db, monkeypatch):
    """backend.main in a new process of its own, because the site is looked up when the server starts."""
    import os
    import subprocess
    import sys

    code = """
from fastapi.testclient import TestClient
from backend.main import app
with TestClient(app, base_url="https://varsha.example") as c:
    home, page, moved, gone, data = c.get("/"), c.get("/farmer/?m=5226"), c.get("/farmer", follow_redirects=False), c.get("/nothing/"), c.get("/data/latest.json")
    assert home.status_code == page.status_code == data.status_code == 200 and "Varsha" in home.text and home.headers["cache-control"] == "no-cache"
    assert moved.status_code in (301, 307, 308) and gone.status_code == 404 and "Team Utkarsh" in gone.text
    script = home.text.split('src="/_next/static/')[1].split('"')[0]
    assert "immutable" in c.get("/_next/static/" + script).headers["cache-control"]
print("fine")
"""
    r = subprocess.run([sys.executable, "-W", "ignore", "-c", code], capture_output=True, text=True, cwd=ROOT, env={**os.environ, "VARSHA_FRONTEND_DIR": str(OUT)})
    assert r.stdout.strip() == "fine", r.stderr[-1500:]
