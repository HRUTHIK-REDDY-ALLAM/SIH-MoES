"""
Varsha: commands for the person who runs the server.

  python -m backend.manage add-officer NAME [--full-name "..."] [--district Adilabad]
  python -m backend.manage officers
  python -m backend.manage reset-password NAME
  python -m backend.manage remove-officer NAME
  python -m backend.manage channels                      which message channels are set up
  python -m backend.manage test-message sms|whatsapp +91XXXXXXXXXX [--lang te]
  python -m backend.manage dlt-templates > templates.csv   every SMS text, ready for DLT registration
"""

from __future__ import annotations

import argparse
import csv
import getpass
import re
import sys

from sqlalchemy import select

from backend import advice as ad, gateway, security
from backend.db import Officer, session
from data import observations
from impact import advisory_engine as ae


def _password() -> str:
    while True:
        p = getpass.getpass(f"Password (at least {security.MIN_PASSWORD} characters): ")
        if len(p) < security.MIN_PASSWORD:
            print("Too short.")
        elif p != getpass.getpass("Again: "):
            print("The two are different.")
        else:
            return p


def _officer(db, name: str) -> Officer:
    o = db.scalar(select(Officer).where(Officer.username == name.lower()))
    if o is None:
        raise SystemExit(f"There is no officer called {name}.")
    return o


def add_officer(a) -> None:
    districts = sorted(set(observations.mandals().district))
    if a.district and a.district not in districts:
        raise SystemExit("Unknown district. Choose one of: " + ", ".join(districts))
    if not re.fullmatch(r"[a-z0-9._-]{3,60}", a.name.lower()):
        raise SystemExit("Use 3 to 60 letters, digits, dots or dashes for the user name.")
    with session() as db:
        if db.scalar(select(Officer).where(Officer.username == a.name.lower())):
            raise SystemExit("This user name is taken.")
        db.add(Officer(username=a.name.lower(), name=a.full_name or a.name, district=a.district, password=security.hash_password(_password())))
    print(f"Added {a.name.lower()} for {a.district or 'the whole state'}.")


def officers(_) -> None:
    with session() as db:
        for o in db.scalars(select(Officer).order_by(Officer.username)):
            print(f"{o.username:24} {o.name:30} {o.district or 'whole state':26} last sign-in {o.last_login or 'never'}")


def reset_password(a) -> None:
    with session() as db:
        _officer(db, a.name).password = security.hash_password(_password())
    print("Password changed.")


def remove_officer(a) -> None:
    with session() as db:
        db.delete(_officer(db, a.name))
    print("Removed.")


def channels(_) -> None:
    for k, v in gateway.channels().items():
        print(f"{k:10} {'set up: ' + v if v else 'not set up'}")


def test_message(a) -> None:
    text = ad.texts()["replies"]["test"][a.lang]
    if a.channel == "sms":
        r = gateway.send_sms(a.phone, text, "reply_test", a.lang, [])
    else:
        r = gateway.send_whatsapp(a.phone, text, "Varsha", in_window=not a.template)
    print(r.status, r.provider, r.provider_id or "", r.error or "")
    raise SystemExit(0 if r.status == "sent" else 1)


def dlt_rows() -> list[tuple[str, str, str]]:
    """(key, language, text) of everything that can be sent by SMS, with {#var#} for the blanks."""
    texts = {r: {lang: ad.sms_template(r, lang) for lang in ae.LANGS} for r in ae.RULES}
    texts |= {f"reply_{k}": v for k, v in ad.texts()["replies"].items()}
    return [(k, lang, re.sub(r"\{\w+\}", "{#var#}", t[lang])) for k, t in texts.items() for lang in ae.LANGS]


def dlt_templates(_) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(["key", "language", "sms_parts", "text"])
    for k, lang, t in dlt_rows():
        w.writerow([k, lang, ad.parts(t.replace("{#var#}", "000000")), t])


def main() -> None:
    p = argparse.ArgumentParser(description="Varsha server commands")
    sub = p.add_subparsers(required=True)

    def command(name, fn, *args):
        c = sub.add_parser(name)
        for flags, kw in args:
            c.add_argument(*flags, **kw)
        c.set_defaults(run=fn)

    name = (("name",), {})
    command("add-officer", add_officer, name, (("--full-name",), {"default": ""}), (("--district",), {}))
    command("officers", officers)
    command("reset-password", reset_password, name)
    command("remove-officer", remove_officer, name)
    command("channels", channels)
    command("test-message", test_message, (("channel",), {"choices": ["sms", "whatsapp"]}), (("phone",), {}),
            (("--lang",), {"choices": list(ae.LANGS), "default": "te"}), (("--template",), {"action": "store_true"}))
    command("dlt-templates", dlt_templates)
    a = p.parse_args()
    a.run(a)


if __name__ == "__main__":
    main()
