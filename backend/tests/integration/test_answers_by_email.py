"""The customer answers from their mailbox. The mailbox is a small IMAP server over TLS
inside the test; every address is on example.com or example.org."""

from __future__ import annotations

import imaplib
import re
import socket
import ssl
import threading
from email.message import EmailMessage

import pytest
from sqlalchemy import select

from relay.conversation.languages import supported
from relay.conversation.phrases import phrase
from relay.core.config import load_settings
from relay.db.models import Conversation, Event, Message
from relay.notifications.inbox import Inbox
from tests.integration.test_alerts import (  # noqa: F401
    Mailbox,
    _certificate,
    client,
    email_on,
    later,
    mailbox,
    open_chat,
    say,
    service,
)

OURS = "relay.updates@example.com"
ASHA = "asha.rao@example.org"


class MailServer(threading.Thread):
    """Enough IMAP to look for mails and read parts of them. It counts what is opened."""

    def __init__(self, folder, password="right"):
        super().__init__(daemon=True)
        cert, key = _certificate()
        (folder / "cert.pem").write_bytes(cert)
        (folder / "key.pem").write_bytes(key)
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.load_cert_chain(folder / "cert.pem", folder / "key.pem")
        self.trust = ssl.create_default_context(cadata=cert.decode())
        self.password, self.mails, self.opened, self.commands, self.visits = password, [], [], [], 0
        self.socket = socket.create_server(("127.0.0.1", 0))
        self.port = self.socket.getsockname()[1]

    def run(self):
        while True:
            try:
                peer, _ = self.socket.accept()
                self.talk(self.tls.wrap_socket(peer, server_side=True).makefile("rwb"))
            except (OSError, ssl.SSLError):
                if self.socket.fileno() < 0:
                    return

    def talk(self, stream):
        self.visits += 1

        def tell(text):
            stream.write(text if isinstance(text, bytes) else text.encode() + b"\r\n")
            stream.flush()

        tell("* OK test")
        while line := stream.readline().decode().strip():
            mark, _, command = line.partition(" ")
            self.commands.append(re.sub(r"(LOGIN \S+).*", r"\1", command))
            if command == "CAPABILITY":
                tell("* CAPABILITY IMAP4rev1")
            elif command.startswith("LOGIN") and f'"{self.password}"' not in command:
                tell(f"{mark} NO [AUTHENTICATIONFAILED] Invalid credentials")
                continue
            elif command.startswith("EXAMINE"):
                tell(f"* {len(self.mails)} EXISTS")
            elif command.startswith("UID SEARCH"):
                tell("* SEARCH " + " ".join(str(n + 1) for n in range(len(self.mails))))
            elif found := re.match(r"UID FETCH ([\d,]+) \(BODY\.PEEK\[(.*?)\]", command):
                for number in map(int, found[1].split(",")):
                    mail = self.mails[number - 1]
                    if found[2]:
                        data = "".join(f"{k}: {v}\r\n" for k, v in mail.items() if k.upper() in ("TO", "CC", "DELIVERED-TO")).encode() + b"\r\n"
                    else:
                        self.opened.append(number)
                        data = mail.as_bytes()
                    # The number may stand before the text or after it.
                    before, after = (f"UID {number} ", "") if number % 2 else ("", f" UID {number}")
                    tell(f"* {number} FETCH ({before}BODY[{found[2]}] {{{len(data)}}}".encode() + b"\r\n" + data + after.encode() + b")\r\n")
            elif command.startswith("LOGOUT"):
                tell("* BYE")
                return tell(f"{mark} OK bye")
            tell(f"{mark} OK {'[READ-ONLY] ' * command.startswith('EXAMINE')}done")

    def arrive(self, text, *, to, sender=f"Asha Rao <{ASHA}>", mid=None, **headers):
        mail = EmailMessage()
        mail["From"], mail["To"], mail["Subject"] = sender, to, "Re: Your delivery"
        mail["Message-ID"] = mid or f"<{len(self.mails)}@mail.example.org>"
        for name, value in headers.items():
            mail[name.replace("_", "-")] = value
        mail.set_content(f"{text}\n\nOn Fri, 8 Jan 2027 at 10:00, Dellivery Relay <{OURS}> wrote:\n\n> When should we come?\n")
        self.mails.append(mail)


@pytest.fixture
def post(tmp_path, client):  # noqa: F811
    server = MailServer(tmp_path)
    server.start()
    client.engine.alerts.inbox = Inbox("localhost", OURS, "right", port=server.port, tls=server.trust)
    yield server
    server.socket.close()


@pytest.fixture
def asha(client, fake, tenant_key, mailbox, post, clock, sf):  # noqa: F811
    """A customer who gave their address in the chat and closed the page."""

    class Asha:
        def __init__(self, language="en", **ndr):
            self.chat = open_chat(client, fake, tenant_key, language=language, **ndr)
            email_on(client, f"/api/chat/{self.chat[0]}", self.chat[1], ASHA, mailbox)
            self.pass_by()
            self.reply_to = mailbox.sent[-1]["reply_to"]

        def pass_by(self, seconds=11):
            clock.advance(seconds=seconds)
            return client.engine.maintain()

        def writes(self, text, **mail):
            before = len(mailbox.sent)
            post.arrive(text, to=mail.pop("to", self.reply_to), **mail)
            self.pass_by()
            return [mail["text"] for mail in mailbox.sent[before:]]

        def said(self):
            with sf() as session:
                rows = session.scalars(select(Message).where(Message.conversation_id == self.chat[0]).order_by(Message.id))
                return [(row.actor, row.channel, row.text) for row in rows]

    return Asha


def test_a_delivery_is_booked_from_the_mailbox(asha, mailbox, fake, tenant_key, client):  # noqa: F811
    customer = asha()
    first = mailbox.sent[-1]
    assert first["to"] == ASHA and "Notifications are on" in first["text"] and "\n\n" in first["text"]  # and the open question
    assert first["footer"].startswith("You can answer this email in your own words.")
    assert re.fullmatch(r"relay\.updates\+r[0-9a-f]{20}@example\.com", first["reply_to"])
    [asked] = customer.writes("Monday evening please")
    assert "Mon, 11 Jan" in asked and "evening" in asked
    [done] = customer.writes("Yes")
    assert "Mon, 11 Jan" in done
    [booking] = fake.bookings(tenant_key)
    assert (booking["date"], booking["slot"]) == ("2027-01-11", "evening")
    assert [(who, how, text) for who, how, text in customer.said() if who == "customer"] == [
        ("customer", "email", "Monday evening please"), ("customer", "email", "Yes")
    ]
    assert len({mail["thread"] for mail in mailbox.sent[-3:]}) == 1  # one conversation in the mailbox
    shown = client.get(f"/api/chat/{customer.chat[0]}", headers=customer.chat[1]).json()["messages"]
    assert [m["email"] for m in shown if m["actor"] == "customer"] == [True, True]


def test_a_yes_answers_the_question_in_its_own_mail(asha, mailbox, fake, tenant_key):  # noqa: F811
    """Two answers to the first mail: the second one was written before the question about the evening arrived."""
    customer = asha(reason="COD_NOT_READY")
    customer.writes("I will pay online, bring it tomorrow evening")
    first = f"<{mailbox.sent[-1]['reference']}@gmail.com>"
    customer.writes("Yes", In_Reply_To=first)
    assert "evening" in mailbox.sent[-1]["text"]
    customer.writes("Yes", In_Reply_To=first)
    assert not fake.bookings(tenant_key)
    customer.writes("Yes", In_Reply_To=f"<{mailbox.sent[-1]['reference']}@gmail.com>")
    assert len(fake.bookings(tenant_key)) == 1


def test_every_mail_counts_once(asha, post, client):  # noqa: F811
    customer = asha()
    customer.writes("Monday evening please", mid="<one@mail.example.org>")
    client.engine.alerts._mail_read = 0  # another server, or this one after a restart
    customer.pass_by()
    post.arrive("Monday evening please", to=customer.reply_to, mid="<one@mail.example.org>")  # delivered twice
    customer.pass_by()
    assert [who for who, _, _ in customer.said()].count("customer") == 1


def test_only_the_owner_of_the_address_can_answer(asha, post, fake, tenant_key):
    customer = asha()
    tag = customer.reply_to
    assert customer.writes("Monday evening", sender="Someone <someone@example.net>") == []
    assert customer.writes("Monday evening", to="relay.updates+r00000000000000000000@example.com") == []
    assert customer.writes("I am away until Monday evening", Auto_Submitted="auto-replied") == []
    assert customer.writes("", to=tag) == []
    assert [who for who, _, _ in customer.said()].count("customer") == 0
    assert customer.writes("Monday evening", sender="asha.rao@example.org", to=f"Relay <{tag.upper()}>")  # written another way


def test_other_mail_stays_closed_and_nothing_changes_in_the_mailbox(asha, post):
    customer = asha()
    post.arrive("A private letter", to="relay.updates@example.com")
    post.arrive("Another", to="somebody+else@example.com")
    customer.writes("Monday evening")
    assert post.opened == [3] and sum("HEADER.FIELDS" in c for c in post.commands) == 1  # the address lines, in one request
    words = {command.split()[0] + " " + (command.split() + [""])[1] for command in post.commands}
    assert not any(word in " ".join(words) for word in ("STORE", "SELECT", "COPY", "EXPUNGE", "APPEND", "DELETE"))


def test_stop_by_email_ends_everything(asha, mailbox, fake, tenant_key):  # noqa: F811
    customer = asha()
    assert customer.writes("STOP") == [] and len(fake.opt_outs(tenant_key)) == 1
    assert customer.writes("Monday evening") == [] and fake.bookings(tenant_key) == []


def test_a_person_who_took_over_reads_it_and_answers_to_the_mailbox(asha, client, mailbox):  # noqa: F811
    customer = asha()
    cid = customer.chat[0]
    client.engine.set_takeover(cid, "Meera", True)
    assert customer.writes("Can you leave it with my neighbour?") == []
    answer = client.post(f"/api/ops/conversations/{cid}/reply", headers={"Authorization": "Bearer ops-test-token"}, json={"text": "Yes, we will."})
    assert answer.status_code == 200
    customer.pass_by()
    assert mailbox.sent[-1]["text"] == "Yes, we will." and customer.said()[-1][0] == "agent"


def test_the_mailbox_is_read_only_when_somebody_may_answer(client, fake, tenant_key, post, clock):  # noqa: F811
    open_chat(client, fake, tenant_key)
    clock.advance(seconds=30)
    client.engine.maintain()
    assert post.visits == 0


def test_a_mail_server_that_refuses_is_left_alone_for_a_while(asha, post, client, caplog):  # noqa: F811
    customer = asha()
    post.password, before = "changed", post.visits
    for _ in range(10):
        customer.pass_by()
    assert post.visits == before + 1 and "right" not in caplog.text and ASHA not in caplog.text
    post.password = "right"
    customer.pass_by(300)
    assert post.visits == before + 2 and customer.writes("Monday evening")


def test_a_turn_that_fails_is_tried_again_and_then_left(asha, post, client, monkeypatch):  # noqa: F811
    customer, tries = asha(), []
    turn = client.engine.handle_customer_message
    monkeypatch.setattr(client.engine, "handle_customer_message", lambda *a, **k: tries.append(1) or 1 / 0)
    customer.writes("Monday evening")
    for _ in range(4):
        customer.pass_by()
    assert len(tries) == 3
    monkeypatch.setattr(client.engine, "handle_customer_message", turn)
    assert customer.writes("Tomorrow evening")


@pytest.mark.parametrize("language", supported())
def test_the_email_says_so_in_every_language(asha, mailbox, language, sf):  # noqa: F811
    customer = asha(language=language)
    with sf() as session:
        spoken = session.get(Conversation, customer.chat[0]).language  # "hi" opens in Hindi with Latin letters
        assert mailbox.sent[-1]["footer"].startswith(phrase("mail_reply", spoken))
        assert not any(ASHA in str(event.detail) for event in session.scalars(select(Event)))


def test_gmail_is_read_with_the_same_two_settings(monkeypatch, settings):
    monkeypatch.setenv("RELAY_SECRET_KEY", settings.secret_key)
    for name in ("SMTP_HOST", "IMAP_HOST"):
        monkeypatch.delenv(name, raising=False)
    assert load_settings().imap_host == "imap.gmail.com"
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    assert load_settings().imap_host is None  # answers are not promised where they cannot be read
    monkeypatch.setenv("IMAP_HOST", "imap.example.com")
    assert load_settings().imap_host == "imap.example.com"


def test_a_mailbox_that_does_not_exist_is_an_error_not_a_hang(post):
    inbox = Inbox("localhost", OURS, "wrong", port=post.port, tls=post.trust)
    with pytest.raises(imaplib.IMAP4.error):
        list(inbox.answers(0, __import__("datetime").datetime(2027, 1, 8)))
