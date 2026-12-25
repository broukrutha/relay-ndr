"""Notifications: who gets one, when, and above all who does not.

Push messages are decrypted here with an independent receiver; email goes over
a real TLS connection to a small mail server inside the test. Every address is
on example.com or example.org.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import socket
import ssl
import struct
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from relay.api.app import create_app
from relay.conversation.phrases import phrase
from relay.core.capability import chat_key
from relay.db.models import Conversation, Event, Notice, Subscription
from relay.notifications import alerts as rules
from relay.notifications.delivery import Gone, Rejected, TryLater
from relay.notifications.mailer import Mailer
from relay.notifications.webpush import WebPush, b64, check_subscription, encrypt, unb64
from tests.acceptance.utterances import t
from tests.support.factories import practice_chat, seed_ndr

OPS = {"Authorization": "Bearer ops-test-token"}


# ---------------------------------------------------------------- a browser

class Browser:
    """The receiving end of Web Push, written from RFC 8291 and RFC 8188."""

    def __init__(self, name="one"):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = b"0123456789abcdef"
        self.endpoint = f"https://fcm.googleapis.com/fcm/send/{name}"

    @property
    def public(self):
        return self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )

    @property
    def subscription(self):
        return {"endpoint": self.endpoint, "p256dh": b64(self.public), "auth": b64(self.auth)}

    @staticmethod
    def _hmac(key, data):
        mac = hmac.HMAC(key, hashes.SHA256())
        mac.update(data)
        return mac.finalize()

    def read(self, body: bytes) -> dict:
        salt, (size, length) = body[:16], struct.unpack("!IB", body[16:21])
        sender, sealed = body[21:21 + length], body[21 + length:]
        assert len(sealed) <= size
        shared = self.key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), sender))
        ikm = self._hmac(self._hmac(self.auth, shared), b"WebPush: info\0" + self.public + sender + b"\x01")
        prk = self._hmac(salt, ikm)
        key = self._hmac(prk, b"Content-Encoding: aes128gcm\0\x01")[:16]
        nonce = self._hmac(prk, b"Content-Encoding: nonce\0\x01")[:12]
        plain = AESGCM(key).decrypt(nonce, sealed, None)
        assert plain.endswith(b"\x02")
        return json.loads(plain[:-1])


class PushService(httpx.BaseTransport):
    def __init__(self):
        self.requests, self.answers = [], []

    def handle_request(self, request):
        self.requests.append(request)
        answer = self.answers.pop(0) if self.answers else 201
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer, request=request)

    def to(self, browser: Browser) -> list[dict]:
        return [browser.read(r.content) for r in self.requests if str(r.url) == browser.endpoint]


class Mailbox:
    """Stands in for the mailer; `answers` makes the next sends fail."""

    def __init__(self):
        self.sent, self.answers = [], []

    def send(self, to, subject, text, **extra):
        if self.answers and (problem := self.answers.pop(0)):
            raise problem
        self.sent.append({"to": to, "subject": subject, "text": text, **extra})

    def code(self) -> str:
        return self.sent[-1]["text"]


@pytest.fixture
def service():
    return PushService()


@pytest.fixture
def mailbox():
    return Mailbox()


@pytest.fixture
def client(settings, sf, clock, transport, service, mailbox):
    app = create_app(
        replace(settings, public_url="https://relay.example.com"), session_factory=sf, clock=clock, public_demo=True,
        tms_transport=transport,
    )
    alerts = app.state.engine.alerts
    alerts.push = WebPush(settings.secret_key, "https://relay.example.com", transport=service)
    alerts.mailer = mailbox
    with TestClient(app) as test_client:
        test_client.engine = app.state.engine
        yield test_client


@pytest.fixture
def chat(client, fake, tenant_key):
    return open_chat(client, fake, tenant_key)


def open_chat(client, fake, tenant_key, **ndr):
    engine = client.engine
    awb = seed_ndr(fake, tenant_key, **{"language": "en", **ndr})["awb"]
    cid, _ = engine.start_conversation(tenant_key, awb, channel="chat")
    return cid, {"Authorization": "Bearer " + chat_key(engine.vault, cid)}


def say(client, chat, words):
    response = client.post(f"/api/chat/{chat[0]}", headers=chat[1], json={"text": words})
    assert response.status_code == 200, response.text
    return response.json()["chat"]["messages"]


def desk(client, chat, button, **body):
    response = client.post(f"/api/ops/conversations/{chat[0]}/{button}", headers=OPS, json=body)
    assert response.status_code == 200, response.text


def push_on(client, path, headers, browser):
    response = client.post(path + "/alerts/push", headers=headers, json=browser.subscription)
    assert response.status_code == 200, response.text
    client.engine.alerts.deliver()


def email_on(client, path, headers, address, mailbox):
    asked = client.post(path + "/alerts/email", headers=headers, json={"address": address})
    assert asked.status_code == 200, asked.text
    done = client.post(path + "/alerts/email/confirm", headers=headers, json={"code": mailbox.code()})
    assert done.status_code == 200 and done.json()["email_on"], done.text


def later(client, clock, seconds=4):
    clock.advance(seconds=seconds)
    client.engine.alerts.deliver()


# ---------------------------------------------------------------- push: the protocol

def test_encryption_matches_the_example_in_the_standard():
    """RFC 8291, section 5."""
    sender = ec.derive_private_key(int.from_bytes(unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw")), ec.SECP256R1())
    sealed = encrypt(
        b"When I grow up, I want to be a watermelon",
        unb64("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"),
        unb64("BTBZMqHH6r4Tts7J_aSIgg"), sender=sender, salt=unb64("DGv6ra1nlYgDCS1FRnbzlw"),
    )
    assert b64(sealed) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tlz"
        "AC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )


def test_push_requests_identify_the_server(settings, service):
    browser = Browser()
    push = WebPush(settings.secret_key, "https://relay.example.com", transport=service)
    push.send(browser.subscription, {"title": "नमस्ते"}, topic="cnv_1")
    [request] = service.requests
    assert browser.read(request.content) == {"title": "नमस्ते"}
    token, key = re.fullmatch(r"vapid t=([^,]+), k=(\S+)", request.headers["authorization"]).groups()
    assert push.verify(token) and key == push.public_key == WebPush(settings.secret_key, "x").public_key
    claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))
    assert claims["aud"] == "https://fcm.googleapis.com" and claims["sub"] == "https://relay.example.com"
    assert 0 < claims["exp"] - datetime.now().timestamp() <= 24 * 3600
    assert request.headers["content-encoding"] == "aes128gcm" and int(request.headers["ttl"]) > 0
    assert WebPush("another-secret-key-of-32-characters", "x").public_key != push.public_key


@pytest.mark.parametrize("endpoint", [
    "http://fcm.googleapis.com/x", "https://localhost/x", "https://169.254.169.254/latest", "https://evil.example/x",
    "https://fcm.googleapis.com.evil.example/x", "https://fcm.googleapis.com@evil.example/x",
    "https://evil.example/fcm.googleapis.com", "https://fcm.googleapis.com:8443/x", "file:///etc/passwd", "",
    "https://user@fcm.googleapis.com/x", "https://[::1]/x", "https://fcm.googleapis.com:bad/x",
])
def test_push_only_goes_to_the_browser_vendors(client, chat, service, endpoint):
    body = {**Browser().subscription, "endpoint": endpoint}
    answer = client.post(f"/api/chat/{chat[0]}/alerts/push", headers=chat[1], json=body)
    assert answer.status_code == 409 and service.requests == []


def test_real_push_services_are_accepted_and_bad_keys_are_not():
    good = Browser().subscription
    for host in ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com", "wns2-sg2p.notify.windows.com"):
        assert check_subscription(f"https://{host}/abc", good["p256dh"], good["auth"])
    for bad in ({"p256dh": "AAAA"}, {"p256dh": "!"}, {"auth": "AAAA"}, {"p256dh": b64(b"\x04" + b"\x01" * 64)}):
        with pytest.raises(ValueError):
            check_subscription(**{**good, **bad})


# ---------------------------------------------------------------- customers

def test_a_customer_away_from_the_chat_is_notified_once(client, chat, service, clock):
    browser = Browser()
    push_on(client, f"/api/chat/{chat[0]}", chat[1], browser)
    [hello] = service.to(browser)
    assert "on" in hello["body"].lower()
    desk(client, chat, "takeover")
    desk(client, chat, "reply", text="Your parcel is at the hub.")
    client.engine.alerts.deliver()
    assert len(service.to(browser)) == 1  # an open chat gets a moment to show it first
    later(client, clock)
    later(client, clock)
    [_, notice] = service.to(browser)
    assert notice["body"] == "Your parcel is at the hub."
    assert notice["url"] == f"https://relay.example.com/chat#{chat[0]}.{chat[1]['Authorization'][7:]}"


def test_a_customer_who_is_reading_is_not_notified(client, chat, service, clock):
    browser = Browser()
    push_on(client, f"/api/chat/{chat[0]}", chat[1], browser)
    newest = say(client, chat, "tomorrow evening")[-1]["id"]
    client.get(f"/api/chat/{chat[0]}/updates", headers=chat[1], params={"seen": newest})
    later(client, clock)
    assert len(service.to(browser)) == 1


def test_the_one_reminder_reaches_a_customer_who_left(client, chat, service, clock, sf):
    browser = Browser()
    push_on(client, f"/api/chat/{chat[0]}", chat[1], browser)
    clock.advance(minutes=31)
    client.engine.maintain()
    later(client, clock)
    for minutes in (1, 61):
        clock.advance(minutes=minutes)
        client.engine.maintain()
        later(client, clock)
    # Hello, then the ring. A ring their phone showed is the one reminder: no message follows, and the desk takes over.
    assert [n["body"] for n in service.to(browser)][1:] == ["We are calling about your delivery"]
    with sf() as db:
        assert db.get(Conversation, chat[0]).escalation_reason == "no_reply"


def test_a_ring_that_no_phone_was_told_of_becomes_the_reminder_message(client, chat, service, clock):
    browser = Browser()
    push_on(client, f"/api/chat/{chat[0]}", chat[1], browser)
    clock.advance(minutes=31)
    service.answers = [503] * 20  # the push service is down while Relay rings
    client.engine.maintain()
    later(client, clock)
    later(client, clock, 60)
    service.answers = []
    client.engine.maintain()
    later(client, clock)
    assert [n["body"][:10] for n in service.to(browser)][-1] == "Still need"


def test_stop_ends_every_notification(client, chat, service, mailbox, clock, sf):
    path, browser = f"/api/chat/{chat[0]}", Browser()
    push_on(client, path, chat[1], browser)
    email_on(client, path, chat[1], "a@example.com", mailbox)
    say(client, chat, "tomorrow evening")  # a notice is waiting
    before = len(service.requests), len(mailbox.sent)
    say(client, chat, "STOP")
    for _ in range(5):
        later(client, clock, 60)
        client.engine.maintain()
    assert (len(service.requests), len(mailbox.sent)) == before
    with sf() as db:
        assert set(db.scalars(select(Notice.last_error).where(Notice.status == "dropped"))) == {"customer_stop"}
    again = client.post(path + "/alerts/push", headers=chat[1], json=browser.subscription)
    assert again.status_code == 409 and "stop" in again.json()["detail"]
    assert client.post(path + "/alerts/email", headers=chat[1], json={"address": "b@example.com"}).status_code == 409


def test_switching_off_stops_a_notice_that_is_already_waiting(client, chat, service, clock):
    path, browser = f"/api/chat/{chat[0]}", Browser()
    push_on(client, path, chat[1], browser)
    say(client, chat, "tomorrow evening")
    client.post(path + "/alerts/push/off", headers=chat[1], json={"endpoint": browser.endpoint})
    later(client, clock)
    assert len(service.to(browser)) == 1
    push_on(client, path, chat[1], browser)  # and it can be switched on again
    assert len(service.to(browser)) == 2


def test_an_address_is_never_put_in_a_notification(client, fake, tenant_key, service, clock):
    chat = open_chat(client, fake, tenant_key, reason="ADDRESS_ISSUE")
    browser = Browser()
    push_on(client, f"/api/chat/{chat[0]}", chat[1], browser)
    shown = say(client, chat, "Flat 12B, Test Lane 4, near Green Park Metro, Hyderabad, 500001")[-1]["text"]
    later(client, clock)
    body = service.to(browser)[-1]["body"]
    assert "Test Lane" in shown and "Test Lane" not in body and "500001" not in body and body


@pytest.mark.parametrize("language", ("te", "ur"))
def test_notifications_and_emails_are_in_the_customers_language(client, fake, tenant_key, service, mailbox, clock, language):
    chat = open_chat(client, fake, tenant_key, language=language)
    browser, path = Browser(), f"/api/chat/{chat[0]}"
    push_on(client, path, chat[1], browser)
    email_on(client, path, chat[1], "a@example.com", mailbox)
    say(client, chat, t("01.request", language))
    later(client, clock)
    name = phrase("title_brand", language, brand="Acme Test")
    hello, news = service.to(browser)[0], service.to(browser)[-1]
    assert hello["title"].startswith(name) and hello["body"] == phrase("notice_on", language)
    assert news["title"].startswith(name)
    code, mail = mailbox.sent[0], mailbox.sent[-1]
    assert code["heading"] == phrase("mail_code_title", language) and code["footer"] == phrase("mail_code_note", language)
    assert mail["footer"] == phrase("mail_footer", language) and mail["label"] == phrase("mail_open", language)
    assert mail["unsubscribe_label"] == phrase("mail_stop", language)
    page = client.get(mail["unsubscribe"].removeprefix("https://relay.example.com")).text
    assert phrase("stop_title", language) in page and ('dir="rtl"' in page) == (language == "ur")


def test_evaluator_conversations_never_notify(client, fake, tenant_key, sf):
    cid, _ = client.engine.start_conversation(tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    me = {"Authorization": "Bearer " + chat_key(client.engine.vault, cid)}
    push_on(client, f"/api/chat/{cid}", me, Browser())
    client.engine.handle_customer_message(cid, "tomorrow evening")
    with sf() as db:
        assert db.scalars(select(Notice.kind)).all() == ["hello"]


# ---------------------------------------------------------------- the desk

def test_the_desk_hears_about_a_case_that_needs_a_person(client, chat, service, clock, fake, tenant_key):
    browser = Browser("desk")
    push_on(client, "/api/ops", OPS, browser)
    say(client, chat, "tomorrow evening")
    later(client, clock)
    assert len(service.to(browser)) == 1  # nothing for a case Relay handles
    say(client, chat, "I want to talk to a person")
    later(client, clock)
    alert = service.to(browser)[-1]
    assert "needs a person" in alert["title"] and "asked for a person" in alert["body"]
    assert alert["url"] == f"https://relay.example.com/ops#{chat[0]}"
    desk(client, chat, "takeover")
    say(client, chat, "my number is 9000004242")
    later(client, clock)
    assert "replied" in service.to(browser)[-1]["title"] and "9000004242" not in json.dumps(service.to(browser))


def test_an_operator_with_the_case_open_or_done_is_left_alone(client, chat, service, clock, fake, tenant_key):
    browser = Browser("desk")
    push_on(client, "/api/ops", OPS, browser)
    client.get("/api/ops/updates", headers=OPS, params={"case": chat[0], "seen": 1})
    say(client, chat, "I want to talk to a person")
    later(client, clock)
    other = open_chat(client, fake, tenant_key)
    say(client, other, "I want to talk to a person")
    desk(client, other, "done")
    later(client, clock)
    assert len(service.to(browser)) == 1


def test_practice_and_company_desks_do_not_hear_each_other(client, service, clock, chat):
    visitor, company = Browser("visitor"), Browser("company")
    _, mine, _, send = practice_chat(client, "CUSTOMER_NOT_REACHABLE", "en")
    push_on(client, "/api/preview", mine, visitor)
    push_on(client, "/api/ops", OPS, company)
    send("I want to talk to a person")
    later(client, clock)
    assert len(service.to(visitor)) == 2 and len(service.to(company)) == 1
    say(client, chat, "I want to talk to a person")
    later(client, clock)
    assert len(service.to(visitor)) == 2 and len(service.to(company)) == 2
    assert service.to(visitor)[-1]["url"].startswith("https://relay.example.com/desk#")
    nobody = {"Authorization": "Bearer demo_" + "f" * 32}
    assert client.post("/api/preview/alerts/push", headers=nobody, json=visitor.subscription).status_code == 409


def test_desk_emails_about_one_case_are_spaced_out(client, chat, mailbox, clock):
    email_on(client, "/api/ops", OPS, "desk@example.com", mailbox)
    say(client, chat, "I want to talk to a person")
    later(client, clock)
    desk(client, chat, "takeover")
    for n in range(4):
        say(client, chat, f"hello {n}")
        later(client, clock)
    assert [m["subject"] for m in mailbox.sent[1:]] == [mailbox.sent[1]["subject"]]
    clock.advance(minutes=16)
    say(client, chat, "still there?")
    later(client, clock)
    assert len(mailbox.sent) == 3 and "still there" not in mailbox.sent[-1]["text"]


# ---------------------------------------------------------------- when sending fails

@pytest.mark.parametrize("problem", [503, 429, 500, httpx.ConnectError("x"), httpx.ReadTimeout("x")])
def test_a_push_that_fails_for_now_is_sent_later(client, chat, service, clock, problem):
    browser = Browser()
    push_on(client, f"/api/chat/{chat[0]}", chat[1], browser)
    service.answers = [problem]
    say(client, chat, "tomorrow evening")
    for _ in range(3):
        later(client, clock, 10)
    assert len(service.requests) == 3 and "Please confirm" in service.to(browser)[-1]["body"]


def test_a_push_that_keeps_failing_is_given_up_and_recorded(client, chat, service, clock, sf):
    push_on(client, f"/api/chat/{chat[0]}", chat[1], Browser())
    service.answers = [500] * 50
    say(client, chat, "tomorrow evening")
    for _ in range(40):
        later(client, clock, 120)
    assert len(service.requests) == 1 + 1 + len(rules.BACKOFF_S)
    with sf() as db:
        assert db.scalars(select(Event.kind).where(Event.kind.like("notice.%"))).all() == ["notice.failed"]


@pytest.mark.parametrize("answer", [404, 410])
def test_a_browser_that_cancelled_is_never_asked_again(client, chat, service, clock, sf, answer):
    push_on(client, f"/api/chat/{chat[0]}", chat[1], Browser())
    service.answers = [answer]
    say(client, chat, "tomorrow evening")
    later(client, clock)
    say(client, chat, "yes")
    later(client, clock)
    assert len(service.requests) == 2
    with sf() as db:
        assert db.scalars(select(Subscription.status)).all() == ["stopped"]


def test_a_redirect_is_not_followed(client, chat, service, clock):
    push_on(client, f"/api/chat/{chat[0]}", chat[1], Browser())
    service.answers = [302]
    say(client, chat, "tomorrow evening")
    later(client, clock)
    assert len(service.requests) == 2


def test_a_sender_that_dies_is_replaced_and_the_mailbox_can_drop_the_copy(client, chat, mailbox, clock):
    email_on(client, f"/api/chat/{chat[0]}", chat[1], "a@example.com", mailbox)
    say(client, chat, "tomorrow evening")
    clock.advance(seconds=4)
    alerts = client.engine.alerts
    _, lost = alerts._claim()
    alerts._send(lost)  # sent, but the process died before writing that down
    alerts.deliver()
    assert len(mailbox.sent) == 2
    later(client, clock, 50)
    alerts._settle(lost, None)  # the old process wakes up: too late to change anything
    assert len(mailbox.sent) == 3 and mailbox.sent[1]["reference"] == mailbox.sent[2]["reference"]


def test_two_workers_send_a_notice_once(client, chat, service, clock):
    push_on(client, f"/api/chat/{chat[0]}", chat[1], Browser())
    say(client, chat, "tomorrow evening")
    clock.advance(seconds=4)
    workers = [threading.Thread(target=client.engine.alerts.deliver) for _ in range(6)]
    [w.start() for w in workers]
    [w.join() for w in workers]
    assert len(service.requests) == 2


# ---------------------------------------------------------------- email addresses

def test_an_address_gets_nothing_until_its_owner_enters_the_code(client, chat, mailbox, clock):
    path = f"/api/chat/{chat[0]}/alerts"
    assert client.get(path, headers=chat[1]).json()["email_offered"]
    asked = client.post(path + "/email", headers=chat[1], json={"address": " Asha.K@example.com "}).json()
    assert asked["sent_to"] == "A•••K@example.com" and not asked["email_on"]
    [mail] = mailbox.sent
    assert mail["to"] == "Asha.K@example.com" and re.fullmatch(r"\d{6}", mail["text"])
    assert not mail.get("url") and "Acme" not in json.dumps(mail)  # fixed words only
    say(client, chat, "tomorrow evening")
    later(client, clock)
    assert len(mailbox.sent) == 1
    done = client.post(path + "/email/confirm", headers=chat[1], json={"code": f" {mailbox.code()} "}).json()
    assert done["email_on"] and done["email"] == "A•••K@example.com"
    say(client, chat, "yes")
    later(client, clock)
    assert len(mailbox.sent) == 2 and mailbox.sent[-1]["url"].startswith("https://relay.example.com/chat#")
    client.post(path + "/email/off", headers=chat[1])
    say(client, chat, "thanks")
    later(client, clock)
    assert len(mailbox.sent) == 2 and not client.get(path, headers=chat[1]).json()["email_on"]


def test_codes_expire_and_cannot_be_guessed(client, chat, mailbox, clock):
    path = f"/api/chat/{chat[0]}/alerts/email"
    ask = lambda: client.post(path, headers=chat[1], json={"address": "a@example.com"})  # noqa: E731
    enter = lambda code: client.post(path + "/confirm", headers=chat[1], json={"code": code}).status_code  # noqa: E731
    assert enter("000000") == 409  # nothing was asked for
    ask()
    right = mailbox.code()
    wrong = [f"{(int(right) + n) % 10**6:06d}" for n in range(1, 6)]
    assert [enter(code) for code in wrong] == [409] * 5
    assert enter(right) == 409  # five wrong codes end it
    ask()
    clock.advance(minutes=11)
    assert enter(mailbox.code()) == 409
    ask()
    old = mailbox.code()
    ask()
    if old != mailbox.code():
        assert enter(old) == 409  # only the latest code counts
    assert enter(mailbox.code()) == 200
    assert enter(mailbox.code()) == 409  # and only once


def test_one_address_cannot_be_flooded_from_many_chats(client, fake, tenant_key, mailbox, clock):
    spellings = ["victim@gmail.com", "v.i.c.t.i.m@gmail.com", "Victim+1@gmail.com", "victim@googlemail.com"]
    codes = []
    for n in range(8):
        cid, me = open_chat(client, fake, tenant_key)
        answer = client.post(f"/api/chat/{cid}/alerts/email", headers=me, json={"address": spellings[n % 4]})
        codes.append(answer.status_code)
    assert codes == [200] * rules.CODES_PER_ADDRESS + [409] * (8 - rules.CODES_PER_ADDRESS)
    clock.advance(minutes=24 * 60 + 1)
    assert client.post(f"/api/chat/{cid}/alerts/email", headers=me, json={"address": spellings[0]}).status_code == 200


def test_code_limits_per_chat_practice_desk_and_day(client, chat, mailbox, monkeypatch):
    ask = lambda path, headers, n: client.post(  # noqa: E731
        path + "/alerts/email", headers=headers, json={"address": f"p{n}@example.com"}
    ).status_code
    path = f"/api/chat/{chat[0]}"
    assert [ask(path, chat[1], n) for n in range(8)] == [200] * 6 + [409] * 2
    _, mine, _, _ = practice_chat(client, "CUSTOMER_NOT_REACHABLE", "en")
    monkeypatch.setattr(rules, "CODES_PER_PRACTICE_DESK", 3)
    codes = []
    for n in range(5):
        cid, _, _, _ = practice_chat(client, "CUSTOMER_NOT_REACHABLE", "en")
        me = {"Authorization": "Bearer " + chat_key(client.engine.vault, cid)}
        codes.append(ask(f"/api/chat/{cid}", me, 100 + n))
    assert codes == [200] * 3 + [409] * 2 and ask("/api/preview", mine, 200) == 409
    monkeypatch.setattr(rules, "CODES_IN_ALL", 0)
    assert ask("/api/ops", OPS, 300) == 409


@pytest.mark.parametrize("address", [
    "nobody", "a@b", "a b@example.com", "a@example.com\r\nBcc: c@example.com", "a@example.com,b@example.com",
    "<a@example.com>", "a@-example.com", ".a@example.com", "a..b@example.com", "a@example..com", '"a"@example.com', "@example.com",
])
def test_bad_addresses_are_refused(client, chat, mailbox, address):
    answer = client.post(f"/api/chat/{chat[0]}/alerts/email", headers=chat[1], json={"address": address})
    assert answer.status_code in (409, 422) and mailbox.sent == []


def test_a_code_that_could_not_be_sent_is_said_so(client, chat, mailbox):
    mailbox.answers = [TryLater("x"), Gone("x"), Rejected("x")]
    ask = lambda: client.post(f"/api/chat/{chat[0]}/alerts/email", headers=chat[1], json={"address": "a@example.com"})  # noqa: E731
    assert [ask().json()["detail"][:22] for _ in range(3)] == [
        "The email could not be", "This mailbox does not ", "The email could not be"
    ]


def test_without_a_mail_server_email_is_not_offered(client, chat):
    client.engine.alerts.mailer = None
    path = f"/api/chat/{chat[0]}/alerts"
    assert client.get(path, headers=chat[1]).json()["email_offered"] is False
    refused = client.post(path + "/email", headers=chat[1], json={"address": "a@example.com"})
    assert refused.status_code == 409 and "not set up" in refused.json()["detail"]


def test_the_daily_email_limit_holds(client, chat, mailbox, clock, settings):
    email_on(client, f"/api/chat/{chat[0]}", chat[1], "a@example.com", mailbox)
    client.engine.alerts.settings = replace(settings, mail_daily_limit=2)
    for words in ("tomorrow evening", "no", "day after tomorrow morning"):
        say(client, chat, words)
        later(client, clock)
    assert len(mailbox.sent) == 2


# ---------------------------------------------------------------- the link in every email

def test_the_stop_link_asks_first_and_then_stops(client, chat, mailbox, clock):
    email_on(client, f"/api/chat/{chat[0]}", chat[1], "a@example.com", mailbox)
    say(client, chat, "tomorrow evening")
    later(client, clock)
    link = mailbox.sent[-1]["unsubscribe"].removeprefix("https://relay.example.com")
    assert "Stop these emails?" in client.get(link).text  # mail scanners open links: nothing changes
    say(client, chat, "yes")
    later(client, clock)
    assert len(mailbox.sent) == 3
    assert client.post(link, data={"List-Unsubscribe": "One-Click"}).status_code == 200
    assert client.post(link).status_code == 200  # twice is fine
    say(client, chat, "thank you")
    later(client, clock)
    assert len(mailbox.sent) == 3
    for bad in (link[:-1] + ("0" if link[-1] != "0" else "1"), "/stop-emails/x", "/stop-emails/sub_x.", "/stop-emails/é.é"):
        assert client.post(bad).status_code == 404


# ---------------------------------------------------------------- what is kept, what is logged

def test_addresses_are_encrypted_at_rest_and_never_logged(client, chat, mailbox, clock, sf, caplog):
    caplog.set_level(logging.DEBUG)
    browser = Browser("very-private-endpoint")
    push_on(client, f"/api/chat/{chat[0]}", chat[1], browser)
    mailbox.answers = [TryLater("x")]
    client.post(f"/api/chat/{chat[0]}/alerts/email", headers=chat[1], json={"address": "private.person@example.com"})
    email_on(client, f"/api/chat/{chat[0]}", chat[1], "private.person@example.com", mailbox)
    code = mailbox.code()
    say(client, chat, "tomorrow evening")
    later(client, clock)
    client.post(f"/api/chat/{chat[0]}/alerts/email", headers=chat[1], json={"address": "private.person@"})
    with sf() as db:
        stored = " ".join(
            db.scalar(text(f"SELECT coalesce(string_agg(to_jsonb(r)::text, ' '), '') FROM {table} r"))
            for table in ("subscriptions", "notices", "events")
        )
    for secret in ("private.person", "very-private-endpoint", code, browser.subscription["p256dh"]):
        assert secret not in stored and secret not in caplog.text, secret


# ---------------------------------------------------------------- a real mail server

def _certificate():
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(1).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    return cert.public_bytes(pem), key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


class MailServer(threading.Thread):
    """Enough SMTP for one message per connection, with TLS from the start (as port 465)
    or after STARTTLS."""

    def __init__(self, folder, *, starttls=False, password="right", rcpt="250 ok"):
        super().__init__(daemon=True)
        cert, key = _certificate()
        (folder / "cert.pem").write_bytes(cert)
        (folder / "key.pem").write_bytes(key)
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(folder / "cert.pem", folder / "key.pem")
        self.trust = ssl.create_default_context(cadata=cert.decode())
        self.starttls, self.password, self.rcpt = starttls, password, rcpt
        self.mails, self.clear_text = [], b""
        self.socket = socket.create_server(("127.0.0.1", 0))
        self.port = self.socket.getsockname()[1]

    def run(self):
        while True:
            try:
                peer, _ = self.socket.accept()
                self.talk(peer if self.starttls else self.tls.wrap_socket(peer, server_side=True), secure=not self.starttls)
            except (OSError, ssl.SSLError):
                if self.socket.fileno() < 0:
                    return

    def talk(self, peer, secure):
        stream = peer.makefile("rwb")
        say = lambda line: (stream.write(line.encode() + b"\r\n"), stream.flush())  # noqa: E731
        if secure and not self.starttls or not secure:
            say("220 test")
        while line := stream.readline():
            if not secure:
                self.clear_text += line
            word = line[:4].upper()
            if word == b"EHLO":
                say("250-test")
                say("250 AUTH PLAIN" if secure else "250 STARTTLS")
            elif word == b"STAR":
                say("220 go")
                return self.talk(self.tls.wrap_socket(peer, server_side=True), secure=True)
            elif word == b"AUTH":
                good = base64.b64encode(f"\0sender@example.org\0{self.password}".encode()) in line
                say("235 ok" if good else "535 no")
            elif word == b"RCPT":
                say(self.rcpt)
            elif word == b"DATA":
                say("354 go")
                body = b""
                while (part := stream.readline()) != b".\r\n":
                    body += part
                self.mails.append(message_from_bytes(body, policy=policy.default))
                say("250 ok")
            elif word == b"QUIT":
                say("221 bye")
                return None
            else:
                say("250 ok")
        return None


class SmtpsMailer(Mailer):
    """Port 465 means TLS from the first byte; the test server has another port."""

    def _connect(self):
        import smtplib
        return smtplib.SMTP_SSL("localhost", self.port, timeout=5, context=self.tls)


@pytest.fixture
def mail_server(tmp_path):
    servers = []

    def build(**options):
        server = MailServer(tmp_path, **options)
        server.start()
        servers.append(server)
        kind = Mailer if options.get("starttls") else SmtpsMailer
        return server, kind("localhost", server.port, "sender@example.org", "right", "sender@example.org", tls=server.trust)

    yield build
    for server in servers:
        server.socket.close()


MAIL = dict(heading="Acme <b>", footer="Footer", reference="relay-notice-7", url="https://relay.example.com/chat#a.b",
            label="Open the chat", unsubscribe="https://relay.example.com/stop-emails/x.y")


@pytest.mark.parametrize("starttls", [False, True])
def test_a_mail_over_tls_is_complete(mail_server, starttls):
    server, mailer = mail_server(starttls=starttls)
    mailer.send("asha@example.com", "Acme\r\nBcc: x@example.com", "कल शाम <script>alert(1)</script>\n.\nend", **MAIL)
    [mail] = server.mails
    assert mail["To"] == "asha@example.com" and mail["Bcc"] is None and mail["Subject"] == "Acme Bcc: x@example.com"
    assert mail["From"] == "Dellivery Relay <sender@example.org>"
    assert mail["Message-ID"] == "<relay-notice-7@example.org>"
    assert mail["List-Unsubscribe"] == "<https://relay.example.com/stop-emails/x.y>"
    assert mail["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    plain = mail.get_body(("plain",)).get_content()
    page = mail.get_body(("html",)).get_content()
    assert "कल शाम" in plain and "https://relay.example.com/chat#a.b" in plain and "stop-emails" in plain
    assert "कल शाम" in page and "<script>" not in page and "Acme &lt;b&gt;" in page
    assert b"right" not in server.clear_text and b"AUTH" not in server.clear_text


@pytest.mark.parametrize(("options", "problem"), [
    ({"password": "other"}, Rejected), ({"rcpt": "550 no such user"}, Gone), ({"rcpt": "450 later"}, TryLater),
    ({"rcpt": "550 no such user", "starttls": True}, Gone),
])
def test_what_the_mail_server_refuses_is_understood(mail_server, options, problem):
    server, mailer = mail_server(**options)
    with pytest.raises(problem) as why:
        mailer.send("asha@example.com", "s", "t", **MAIL)
    assert server.mails == [] and "asha" not in str(why.value) and "right" not in str(why.value)


def test_a_server_that_is_not_the_right_one_gets_no_password(mail_server):
    server, mailer = mail_server(starttls=True)
    mailer.tls = ssl.create_default_context()  # does not trust this certificate
    with pytest.raises(TryLater):
        mailer.send("asha@example.com", "s", "t", **MAIL)
    server.socket.close()
    with pytest.raises(TryLater):
        mailer.send("asha@example.com", "s", "t", **MAIL)
    assert b"AUTH" not in server.clear_text and server.mails == []


def test_gmail_needs_only_an_address_and_an_app_password(monkeypatch, settings):
    from relay.core.config import load_settings

    for name in ("SMTP_HOST", "SMTP_PORT", "SMTP_FROM", "RELAY_PUBLIC_URL", "VERCEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RELAY_SECRET_KEY", settings.secret_key)
    monkeypatch.setenv("SMTP_USER", "sender@example.org")
    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")
    loaded = load_settings()
    assert (loaded.smtp_host, loaded.smtp_port, loaded.smtp_password) == ("smtp.gmail.com", 465, "abcdefghijklmnop")
    assert "abcdefgh" not in repr(loaded) and loaded.public_url == "http://localhost:8000"
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "relay-ndr.vercel.app")
    monkeypatch.setenv("VERCEL_URL", "relay-abc.vercel.app")
    assert load_settings().public_url == "https://relay-ndr.vercel.app"
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("VERCEL_BRANCH_URL", "relay-git-x.vercel.app")
    assert load_settings().public_url == "https://relay-git-x.vercel.app"


def test_the_team_hears_of_a_customer_who_wrote_and_closed_the_page(settings, sf, clock, transport, service, fake, tenant_key):
    """Serverless: no worker, and no other page is open to keep the work going."""
    app = create_app(
        replace(settings, public_url="https://relay.example.com", serverless=True),
        session_factory=sf, clock=clock, tms_transport=transport,
    )
    app.state.engine.alerts.push = WebPush(settings.secret_key, "https://relay.example.com", transport=service)

    async def pause(seconds):
        clock.advance(seconds=seconds)

    app.state.caretaker.pause = pause
    client, operator = TestClient(app), Browser("operator")
    client.engine = app.state.engine
    push_on(client, "/api/ops", OPS, operator)
    chat = open_chat(client, fake, tenant_key)
    say(client, chat, "I want to talk to a person")
    assert len(service.to(operator)) == 1  # the welcome
    assert client.post(f"/api/chat/{chat[0]}/presence", headers=chat[1], json={"left": True}).status_code == 204
    assert "needs a person" in service.to(operator)[-1]["title"]
