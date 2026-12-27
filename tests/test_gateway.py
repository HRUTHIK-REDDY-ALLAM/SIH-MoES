"""What leaves this server for Meta, Twilio, MSG91 and the browser push services, and what comes back."""

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import parse_qsl

import httpx
import pytest

from backend import gateway

PHONE = "+919000000001"
META = {"WHATSAPP_TOKEN": "token-1", "WHATSAPP_PHONE_ID": "1234", "WHATSAPP_APP_SECRET": "app-secret", "WHATSAPP_VERIFY_TOKEN": "hello", "WHATSAPP_NUMBER": "+919111111111"}
TWILIO = {"TWILIO_ACCOUNT_SID": "AC1", "TWILIO_AUTH_TOKEN": "12345", "TWILIO_WHATSAPP_FROM": "+14155550100", "TWILIO_SMS_FROM": "+14155550101"}
MSG91 = {"MSG91_AUTHKEY": "key-1", "VARSHA_SMS_NUMBER": "+919222222222", "VARSHA_INBOUND_KEY": "in-1"}


@pytest.fixture
def provider(monkeypatch):
    """The other end of the line: records every request and gives the answers put into `answers`."""
    p = SimpleNamespace(calls=[], answers=[], waits=[])

    def handle(request: httpx.Request) -> httpx.Response:
        p.calls.append(request)
        a = p.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return httpx.Response(a[0], json=a[1])

    def use(settings):
        for k, v in settings.items():
            monkeypatch.setenv(k, v)

    p.use = use
    monkeypatch.setattr(gateway, "client", lambda: httpx.Client(transport=httpx.MockTransport(handle)))
    monkeypatch.setattr(gateway, "time", SimpleNamespace(sleep=p.waits.append))
    return p


def test_without_keys_only_browser_notifications_are_offered():
    c = gateway.channels()
    assert c["whatsapp"] is None and c["sms"] is None and len(c["push"]) == 87
    assert gateway.send_sms(PHONE, "x").status == gateway.send_whatsapp(PHONE, "x", "y", True).status == "failed"


def test_half_a_set_up_does_not_count(provider):
    provider.use({k: v for k, v in META.items() if k != "WHATSAPP_APP_SECRET"})
    assert gateway.whatsapp_provider() is None


# --- WhatsApp from Meta -------------------------------------------------------------------------------------------

def test_meta_free_text_within_24_hours(provider):
    provider.use(META)
    provider.answers = [(200, {"messages": [{"id": "wamid.1"}]})]
    r = gateway.send_whatsapp(PHONE, "*Cotton: wait*\nLine two", "Hanwada", in_window=True)
    assert (r.status, r.provider, r.provider_id) == ("sent", "meta", "wamid.1")
    q = provider.calls[0]
    assert str(q.url) == "https://graph.facebook.com/v26.0/1234/messages" and q.headers["authorization"] == "Bearer token-1"
    assert json.loads(q.content) == {"messaging_product": "whatsapp", "to": "919000000001", "type": "text", "text": {"body": "*Cotton: wait*\nLine two"}}


def test_meta_template_after_24_hours(provider):
    provider.use(META)
    assert "24 hours" in gateway.send_whatsapp(PHONE, "x", "Hanwada", in_window=False).error and not provider.calls
    provider.use({"WHATSAPP_TEMPLATE": "varsha_advice:te"})
    provider.answers = [(200, {"messages": [{"id": "wamid.2"}]})]
    assert gateway.send_whatsapp(PHONE, "*Cotton: wait*\n\nLine   two", "Hanwada", in_window=False).status == "sent"
    t = json.loads(provider.calls[0].content)["template"]
    assert (t["name"], t["language"]) == ("varsha_advice", {"code": "te"})
    assert [p["text"] for p in t["components"][0]["parameters"]] == ["Hanwada", "Cotton: wait Line two"]      # Meta refuses line breaks here


# --- Twilio --------------------------------------------------------------------------------------------------------------

def test_twilio_sms_and_whatsapp(provider):
    provider.use(TWILIO)
    provider.answers = [(201, {"sid": "SM1"}), (201, {"sid": "SM2"})]
    assert gateway.send_sms(PHONE, "వర్ష").provider_id == "SM1"
    assert gateway.send_whatsapp(PHONE, "hello", "Hanwada", in_window=True).provider_id == "SM2"
    sms, wa = (dict(parse_qsl(c.content.decode())) for c in provider.calls)
    assert str(provider.calls[0].url) == "https://api.twilio.com/2010-04-01/Accounts/AC1/Messages.json"
    assert provider.calls[0].headers["authorization"] == "Basic " + base64.b64encode(b"AC1:12345").decode()
    status = "https://varsha.example/api/hooks/twilio/status"
    assert sms == {"To": PHONE, "From": "+14155550101", "Body": "వర్ష", "StatusCallback": status}
    assert wa == {"To": f"whatsapp:{PHONE}", "From": "whatsapp:+14155550100", "Body": "hello", "StatusCallback": status}


def test_twilio_content_template_after_24_hours(provider):
    provider.use(TWILIO | {"TWILIO_WHATSAPP_CONTENT_SID": "HX1"})
    provider.answers = [(201, {"sid": "SM3"})]
    gateway.send_whatsapp(PHONE, "a\nb", "Hanwada", in_window=False)
    q = dict(parse_qsl(provider.calls[0].content.decode()))
    assert q["ContentSid"] == "HX1" and json.loads(q["ContentVariables"]) == {"1": "Hanwada", "2": "a b"} and "Body" not in q


# --- MSG91 -----------------------------------------------------------------------------------------------------------------

def test_msg91_sends_the_registered_template_with_its_blanks(provider, monkeypatch):
    provider.use(MSG91)
    assert gateway.sms_provider() is None                                    # keys alone are not enough: DLT templates are needed too
    monkeypatch.setattr(gateway, "dlt_templates", lambda: {"sow_now": {"te": "tmpl-9"}})
    provider.answers = [(200, {"type": "success", "message": "req-1"}), (200, {"type": "error", "message": "bad template"})]
    r = gateway.send_sms(PHONE, "text", "sow_now", "te", ["Hanwada", 62])
    assert (r.status, r.provider, r.provider_id) == ("sent", "msg91", "req-1")
    q = provider.calls[0]
    assert str(q.url) == "https://control.msg91.com/api/v5/flow" and q.headers["authkey"] == "key-1"
    assert json.loads(q.content) == {"template_id": "tmpl-9", "short_url": "0", "recipients": [{"mobiles": "919000000001", "VAR1": "Hanwada", "VAR2": "62"}]}
    assert gateway.send_sms(PHONE, "text", "sow_now", "te", []).status == "failed"
    assert "No DLT template" in gateway.send_sms(PHONE, "text", "wait_dry", "te", []).error


def test_every_sms_can_be_registered():
    """DLT templates have the same number of blanks as the values that will fill them."""
    from backend import advice as ad
    from backend.manage import dlt_rows
    from impact import advisory_engine as ae

    rows = dlt_rows()
    assert len(rows) == (len(ae.RULES) + len(ad.texts()["replies"])) * 3
    for key, lang, text in rows:
        source = ad.texts()["replies"][key[6:]][lang] if key.startswith("reply_") else ad.sms_template(key, lang)
        assert text.count("{#var#}") == len(ad.placeholders(source)) and "{" not in text.replace("{#var#}", "")


# --- When the provider has trouble ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("answers, status, calls, why", [
    ([(503, {}), (201, {"sid": "S"})], "sent", 2, None),
    ([(429, {}), (429, {}), (429, {})], "failed", 3, "HTTP 429"),
    ([httpx.ConnectError("x"), (201, {"sid": "S"})], "sent", 2, None),
    ([httpx.ReadTimeout("x")], "failed", 1, "no answer: ReadTimeout"),          # may have been accepted, so no second try
    ([(400, {"message": "not a phone number"})], "failed", 1, "HTTP 400"),
    ([(201, {"unexpected": 1})], "failed", 1, "unexpected answer")])
def test_retries(provider, answers, status, calls, why):
    provider.use(TWILIO)
    provider.answers = list(answers)
    r = gateway.send_sms(PHONE, "x")
    assert r.status == status and len(provider.calls) == calls and len(provider.waits) == calls - 1
    assert r.error is None if why is None else why in r.error


# --- Is it really the provider calling? ---------------------------------------------------------------------------------------

def test_twilio_signature(monkeypatch):
    """The example of Twilio's own library."""
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "12345")
    form = {"CallSid": "CA1234567890ABCDE", "Digits": "1234", "From": "+14158675309", "To": "+18005551212", "Caller": "+14158675309"}
    url, right = "https://mycompany.com/myapp.php?foo=1&bar=2", "RSOYDt4T1cUTdK1PDd93/VVr8B8="
    assert gateway.twilio_signed(url, form, right)
    assert not gateway.twilio_signed(url, {**form, "Digits": "9"}, right) and not gateway.twilio_signed(url, form, "")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "")
    assert not gateway.twilio_signed(url, form, right)


def test_meta_signature(monkeypatch):
    import hashlib
    import hmac

    body = b'{"entry":[]}'
    good = "sha256=" + hmac.new(b"app-secret", body, hashlib.sha256).hexdigest()
    assert not gateway.meta_signed(body, "sha256=" + hmac.new(b"", body, hashlib.sha256).hexdigest())            # no secret set: nobody gets in
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    assert gateway.meta_signed(body, good) and not gateway.meta_signed(body + b" ", good) and not gateway.meta_signed(body, "")


# --- Browser notifications, decrypted the way a browser does it ------------------------------------------------------------------

@pytest.fixture(scope="module")
def browser():
    """A browser with its own keys, and its push service."""
    import http_ece
    from cryptography.hazmat.primitives import serialization as ser
    from cryptography.hazmat.primitives.asymmetric import ec

    key, auth, got = ec.generate_private_key(ec.SECP256R1()), b"0123456789abcdef", []

    class Service(BaseHTTPRequestHandler):
        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            status = {"/gone": 410, "/refused": 400}.get(self.path, 201)
            if status == 201:
                got.append(({k.lower(): v for k, v in self.headers.items()}, json.loads(http_ece.decrypt(raw, private_key=key, auth_secret=auth, version="aes128gcm"))))
            self.send_response(status)
            self.end_headers()

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
    public = key.public_key().public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint)
    yield SimpleNamespace(url=f"http://127.0.0.1:{server.server_port}", keys={"p256dh": b64(public), "auth": b64(auth)}, got=got)
    server.shutdown()


def test_push_arrives_encrypted_and_signed(browser, monkeypatch):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

    monkeypatch.setenv("VARSHA_CONTACT", "mailto:help@varsha.example")
    payload = {"title": "హన్వాడ: ఆగండి", "body": "వర్షం", "url": "https://varsha.example/farmer/?m=5226", "lang": "te"}
    assert gateway.send_push(f"{browser.url}/ok", browser.keys, payload).status == "sent"
    headers, data = browser.got[-1]
    assert data == payload and headers["ttl"] == str(3 * 86400)
    token = headers["authorization"].removeprefix("vapid ").split(",")[0].strip().removeprefix("t=")
    un64 = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
    head, claims, signature = token.split(".")
    said = json.loads(un64(claims))
    assert said["aud"] == browser.url and said["sub"] == "mailto:help@varsha.example"
    sig = un64(signature)
    ours = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), un64(gateway.push_key()))                # the key the website gives to browsers
    ours.verify(encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")), f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))


def test_push_to_a_browser_that_left(browser):
    assert gateway.send_push(f"{browser.url}/gone", browser.keys, {}).status == "gone"
    r = gateway.send_push(f"{browser.url}/refused", browser.keys, {})
    assert r.status == "failed" and "400" in r.error
    assert gateway.send_push("http://127.0.0.1:9/ok", browser.keys, {}).status == "failed"
    assert gateway.send_push(f"{browser.url}/ok", {"p256dh": "nonsense", "auth": "x"}, {}).status == "failed"
