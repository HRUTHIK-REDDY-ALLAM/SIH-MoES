"""Promises of the README that can be checked by reading the code."""

import json
import re
import subprocess
import sys

from backend.main import CSP
from data.paths import ROOT

CODE = [p for d in ("backend", "data", "impact", "models", "scripts") for p in (ROOT / d).rglob("*.py")]


def test_no_made_up_numbers():
    """Random numbers only pick training rows (models/train.py) and repeat past months for an uncertainty range (models/verify.py)."""
    found = {p.relative_to(ROOT).as_posix() for p in CODE if re.search(r"\brandom\b|\brandn?\(|default_rng|\bfaker\b", p.read_text(encoding="utf-8"), re.I)}
    assert found <= {"models/train.py", "models/verify.py", "scripts/prove_data.py"}, found
    site = [p for p in (ROOT / "frontend" / "app").rglob("*.js") if "Math.random" in p.read_text(encoding="utf-8")]
    assert not site


def test_every_setting_is_documented():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    used = {n for p in CODE for n in re.findall(r'"((?:VARSHA|TWILIO|WHATSAPP|MSG91)_[A-Z0-9_]+)"', p.read_text(encoding="utf-8"))}
    used |= set(re.findall(r"\$\{(VARSHA_[A-Z_]+)", (ROOT / "docker-compose.yml").read_text(encoding="utf-8")))
    internal = {"VARSHA_PUBLIC_DIR", "VARSHA_FRONTEND_DIR", "VARSHA_PUSH_HOSTS"}                  # for tests and special set-ups
    assert used - internal == set(re.findall(r"^([A-Z][A-Z0-9_]+)=", text, re.M))


def test_no_secrets_in_git():
    files = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    assert not [f for f in files if re.search(r"(^|/)(\.env$|\.vercel|\.claude|.*\.pem$|.*\.db$)", f)]
    keys = re.compile(r"\bAC[0-9a-f]{32}\b|\bEAA[A-Za-z0-9]{60,}|BEGIN [A-Z ]*PRIVATE KEY|\bgh[pousr]_[A-Za-z0-9]{30,}")
    for f in files:
        p = ROOT / f
        if p.suffix in (".py", ".js", ".mjs", ".md", ".yaml", ".yml", ".json", ".example", "") and p.is_file() and p.stat().st_size < 2_000_000:
            assert not keys.search(p.read_text(encoding="utf-8", errors="ignore")), f


def test_the_data_check_needs_no_extra_packages():
    """scripts/prove_data.py is in the README, so it has to run with requirements.txt alone, without the map libraries."""
    code = ("import sys; sys.modules.update(dict.fromkeys(('shapely', 'pyproj', 'pyarrow', 'tifffile'))); "
            "import scripts.prove_data, scripts.build_crops, scripts.check_villages")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-500:]


def test_a_copy_without_server_sends_the_same_security_rules():
    first = json.loads((ROOT / "vercel.json").read_text(encoding="utf-8"))["headers"][0]
    assert first["source"] == "/(.*)" and {"key": "Content-Security-Policy", "value": CSP} in first["headers"]
