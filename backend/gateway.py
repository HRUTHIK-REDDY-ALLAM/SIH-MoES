"""
Varsha: the ways a message can leave this server. Each one is real; none is simulated.

  push      browser notifications, free, needs no account (Web Push with VAPID keys made on first use)
  whatsapp  Meta WhatsApp Cloud API, or Twilio
  sms       MSG91 with DLT-registered templates (India), or Twilio

A channel without its keys is "not set up": the site does not offer it and nothing pretends to be sent.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass
from functools import lru_cache

import httpx
import yaml

from backend import settings
from data.observations import runtime_dir
from data.paths import CONFIG_DIR

log = logging.getLogger("varsha.gateway")
GRAPH = "https://graph.facebook.com/v26.0"
TWILIO = "https://api.twilio.com/2010-04-01"
MSG91 = "https://control.msg91.com/api/v5/flow"
RETRY = (429, 500, 502, 503, 504)


@dataclass
class Sent:
    status: str                       # sent, failed, gone (the address no longer exists)
    provider: str
    provider_id: str | None = None
    error: str | None = None


def _env(*names: str) -> list[str] | None:
    v = [settings.get(n) for n in names]
    return v if all(v) else None


# --- What is set up -------------------------------------------------------------------------

def whatsapp_provider() -> str | None:
    if _env("WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_NUMBER"):
        return "meta"
    return "twilio" if _env("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_FROM") else None


def sms_provider() -> str | None:
    if _env("MSG91_AUTHKEY", "VARSHA_SMS_NUMBER", "VARSHA_INBOUND_KEY") and dlt_templates():
        return "msg91"
    return "twilio" if _env("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_SMS_FROM") else None


def channels() -> dict:
    """What visitors may use: the numbers to write to, and the key for browser notifications."""
    wa, text = whatsapp_provider(), sms_provider()
    return {
        "push": push_key(),
        "whatsapp": wa and (settings.get("WHATSAPP_NUMBER") if wa == "meta" else settings.get("TWILIO_WHATSAPP_FROM")),
        "sms": text and (settings.get("VARSHA_SMS_NUMBER") if text == "msg91" else settings.get("TWILIO_SMS_FROM"))}


@lru_cache(maxsize=1)
def dlt_templates() -> dict:
    """{rule: {lang: MSG91 template id}}, filled in after registration (python -m backend.manage dlt-templates)."""
    p = CONFIG_DIR / "dlt_templates.yaml"
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else {}


# --- HTTP ---------------------------------------------------------------------------------------

@lru_cache(maxsize=1)
def client() -> httpx.Client:
    return httpx.Client(timeout=20)


def _post(provider: str, url: str, read_id, **kw) -> Sent:
    """Two more tries when the provider is busy. A refused message is reported, never hidden."""
    error = ""
    for attempt in range(3):
        if attempt:
            time.sleep(2 ** attempt)
        try:
            r = client().post(url, **kw)
        except httpx.ConnectError as e:                                      # never reached the provider: safe to try again
            error = f"could not connect: {e}"
            continue
        except httpx.HTTPError as e:                                         # may have been accepted: a second try could send it twice
            return Sent("failed", provider, error=f"no answer: {type(e).__name__}")
        if r.status_code in RETRY:
            error = f"HTTP {r.status_code}"
            continue
        if r.is_success:
            try:
                return Sent("sent", provider, read_id(r.json()))
            except (ValueError, KeyError, IndexError, TypeError) as e:
                return Sent("failed", provider, error=f"unexpected answer: {type(e).__name__}")
        return Sent("failed", provider, error=f"HTTP {r.status_code}: {r.text[:200]}")
    return Sent("failed", provider, error=error)


def _twilio(to: str, sender: str, content: dict) -> Sent:
    sid, token = settings.get("TWILIO_ACCOUNT_SID"), settings.get("TWILIO_AUTH_TOKEN")
    data = {"To": to, "From": sender, **content}
    if settings.public_url().startswith("https://"):
        data["StatusCallback"] = f"{settings.public_url()}/api/hooks/twilio/status"
    return _post("twilio", f"{TWILIO}/Accounts/{sid}/Messages.json", lambda j: j["sid"], data=data, auth=(sid, token))


def send_whatsapp(phone: str, body: str, place: str, in_window: bool) -> Sent:
    """
    Free text within 24 hours of the farmer's last message, otherwise the approved template
    with two blanks: {{1}} the place, {{2}} the advice in one line.
    """
    provider, line = whatsapp_provider(), " ".join(body.replace("*", "").split())[:1000]
    if provider == "meta":
        phone_id, token, template = settings.get("WHATSAPP_PHONE_ID"), settings.get("WHATSAPP_TOKEN"), settings.get("WHATSAPP_TEMPLATE")
        msg = {"messaging_product": "whatsapp", "to": phone.lstrip("+")}
        if in_window:
            msg.update(type="text", text={"body": body[:4096]})
        elif template:
            name, _, code = template.partition(":")
            msg.update(type="template", template={"name": name, "language": {"code": code or "en"}, "components": [
                {"type": "body", "parameters": [{"type": "text", "text": place}, {"type": "text", "text": line}]}]})
        else:
            return Sent("failed", "meta", error="More than 24 hours since this person wrote, and WHATSAPP_TEMPLATE is not set.")
        return _post("meta", f"{GRAPH}/{phone_id}/messages", lambda j: j["messages"][0]["id"], json=msg,
                     headers={"Authorization": f"Bearer {token}"})
    if provider == "twilio":
        sender, content = settings.get("TWILIO_WHATSAPP_FROM"), settings.get("TWILIO_WHATSAPP_CONTENT_SID")
        if not in_window and not content:
            return Sent("failed", "twilio", error="More than 24 hours since this person wrote, and TWILIO_WHATSAPP_CONTENT_SID is not set.")
        what = {"Body": body[:1600]} if in_window else {"ContentSid": content, "ContentVariables": json.dumps({"1": place, "2": line})}
        return _twilio(f"whatsapp:{phone}", f"whatsapp:{sender}", what)
    return Sent("failed", "none", error="WhatsApp is not set up on this server.")


def send_sms(phone: str, body: str, rule: str | None = None, lang: str = "te", blanks: list[str] | None = None) -> Sent:
    """MSG91 may only send registered templates, so it gets the rule and the words for its blanks."""
    provider = sms_provider()
    if provider == "msg91":
        template = (dlt_templates().get(rule) or {}).get(lang)
        if not template:
            return Sent("failed", "msg91", error=f"No DLT template registered for '{rule}' in '{lang}'.")
        recipient = {"mobiles": phone.lstrip("+"), **{f"VAR{i + 1}": str(b) for i, b in enumerate(blanks or [])}}
        return _post("msg91", MSG91, lambda j: _msg91_id(j), json={"template_id": template, "short_url": "0", "recipients": [recipient]},
                     headers={"authkey": settings.get("MSG91_AUTHKEY"), "accept": "application/json"})
    if provider == "twilio":
        return _twilio(phone, settings.get("TWILIO_SMS_FROM"), {"Body": body[:1600]})
    return Sent("failed", "none", error="SMS is not set up on this server.")


def _msg91_id(j: dict) -> str:
    if j.get("type") != "success":
        raise ValueError(j.get("message", "refused"))
    return str(j.get("message", ""))[:120]


# --- Browser notifications -----------------------------------------------------------------------

@lru_cache(maxsize=1)
def _vapid():
    """This server's own key pair, made once and kept with the data."""
    from py_vapid import Vapid02

    p = runtime_dir() / "vapid.pem"
    if not p.exists():
        v = Vapid02()
        v.generate_keys()
        tmp = p.with_suffix(".tmp")
        tmp.write_bytes(v.private_pem())
        tmp.chmod(0o600)
        tmp.replace(p)
    return Vapid02.from_file(str(p))


@lru_cache(maxsize=1)
def push_key() -> str:
    """Public key for the browser's PushManager (uncompressed point, base64url)."""
    from cryptography.hazmat.primitives import serialization as ser

    raw = _vapid().public_key.public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def send_push(endpoint: str, keys: dict, payload: dict, days: int = 3) -> Sent:
    from pywebpush import WebPushException, webpush

    contact = settings.get("VARSHA_CONTACT") or settings.public_url()
    claims = {"sub": contact if contact.startswith(("mailto:", "https:")) else "mailto:admin@localhost"}
    try:
        webpush({"endpoint": endpoint, "keys": keys}, json.dumps(payload, ensure_ascii=False), vapid_private_key=_vapid(),
                vapid_claims=claims, ttl=days * 86400, timeout=20)
        return Sent("sent", "webpush")
    except WebPushException as e:
        code = getattr(e, "status_code", None) or getattr(getattr(e, "response", None), "status_code", None)
        if code in (404, 410):
            return Sent("gone", "webpush", error="This browser has switched notifications off.")
        return Sent("failed", "webpush", error=f"The push service answered HTTP {code}." if code else str(e)[:200])
    except Exception as e:  # noqa: BLE001  a bad key or an unreachable push service must not stop the others
        return Sent("failed", "webpush", error=f"{type(e).__name__}: {e}"[:200])


# --- Is this really the provider calling? ----------------------------------------------------------

def twilio_signed(url: str, form: dict[str, str], signature: str) -> bool:
    text = url + "".join(k + form[k] for k in sorted(form))
    want = base64.b64encode(hmac.new(settings.get("TWILIO_AUTH_TOKEN").encode(), text.encode(), hashlib.sha1).digest()).decode()
    return bool(settings.get("TWILIO_AUTH_TOKEN")) and hmac.compare_digest(want, signature or "")


def meta_signed(raw: bytes, signature: str) -> bool:
    secret = settings.get("WHATSAPP_APP_SECRET")
    want = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return bool(secret) and hmac.compare_digest(want, signature or "")
