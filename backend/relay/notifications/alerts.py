"""Notifications that follow the chat: to customers and to the delivery desk.

A notification is never an extra message. It only says that something in a chat
is waiting, and it goes only to a place its owner switched on: a browser that
gave permission, or an email address confirmed with a code.

Like TMS writes, notices go through an outbox: the row is stored in the same
transaction as the message, a leased pass sends it, and a crash is retried.
Everything is checked again just before sending. After STOP nothing goes to the
customer, and nobody is notified about a message they have already read.
"""

from __future__ import annotations

import hmac
import imaplib
import logging
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.message import EmailMessage

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from relay.conversation import templates
from relay.conversation.phrases import phrase
from relay.core import audit
from relay.core.capability import chat_path
from relay.core.clock import Clock, ist_now
from relay.core.config import Settings
from relay.core.crypto import Vault
from relay.db.models import Call, Conversation, Message, Ndr, Notice, Presence, Subscription
from relay.notifications.delivery import DeliveryError, Gone, TryLater
from relay.notifications.inbox import Inbox, automatic, own_words, sender
from relay.notifications.mailer import Mailer
from relay.notifications.webpush import WebPush, check_subscription

log = logging.getLogger("relay.alerts")

GRACE = timedelta(seconds=3)  # time for an open chat to show the message first
LEASE = timedelta(seconds=45)
BACKOFF_S = (5, 30, 120, 600)
STALE = timedelta(hours=24)
DAY = timedelta(hours=24)
CODE_TTL = timedelta(minutes=10)
CODE_TRIES = 5
# Anti-abuse limits per 24 hours. A code email carries only fixed text.
CODES_PER_ADDRESS = 4
CODES_PER_CHAT = 6
CODES_PER_PRACTICE_DESK = 10
CODES_IN_ALL = 150
NOTICES_PER_SUBSCRIPTION = 60
DESK_EMAIL_GAP = timedelta(minutes=15)
READ_MAIL = timedelta(seconds=10)  # between two looks into the mailbox
MAIL_REST = timedelta(minutes=5)  # after the mail server refused
ANSWERS_FOR = timedelta(days=3)  # after the last email to a customer
LONGEST_ANSWER = 4000  # as in the chat
NOTICE = re.compile(r"relay-notice-(\d{1,18})@")  # which of Relay's emails an answer belongs to
WATCHING = timedelta(seconds=45)  # an operator with the case on screen needs no alert

_ADDRESS = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._%+'-]{0,62}[A-Za-z0-9_%+-])?@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}")

# Why a case is with the team, for a notification an operator reads on a phone.
NEEDS = {
    "requested_agent": "The customer asked for a person.",
    "complaint": "The customer has a complaint.",
    "not_understood": "Relay could not understand the customer.",
    "no_reply": "The customer has not replied, after one reminder.",
    "brand_policy": "Brand settings send this change to your team.",
    "change_after_booking": "The customer wants to change a booked delivery.",
    "booked_elsewhere": "Another channel had already booked a different time.",
    "consent_changed": "The customer changed their mind while a booking was unconfirmed.",
    "booked_day_passed": "The booked time has passed and the customer is asking.",
    "says_arrived": "The customer says the parcel has arrived.",
    "duplicate_write_blocked": "A change is already recorded for this shipment.",
    "reason_not_automated_yet": "This delivery issue always goes to your team.",
    "asked_again": "The customer asked the same question twice.",
    "wrote_again": "The customer wrote again after the case was finished.",
    "shipment_state_changed": "The shipment changed in the TMS, so nothing was sent.",
    "write_failed": "The TMS refused the change.",
    "write_unconfirmed": "The TMS never confirmed the change.",
    "write_not_in_timeline": "The TMS accepted the change but does not show it.",
}


class Refused(Exception):
    """The request cannot be done; the text is for the person who asked."""


@dataclass(frozen=True)
class Outgoing:
    notice_id: int
    subscription_id: str
    channel: str
    target: str  # decrypted; never logged
    title: str
    text: str
    url: str
    topic: str
    attempts: int
    practice: bool
    language: str | None  # of the customer; the desk reads English


def chat_scope(conversation_id: str) -> str:
    return "chat:" + conversation_id


def desk_scope(tenant_id: str | None = None) -> str:
    """The company desk, or one visitor's practice desk."""
    return f"desk:{tenant_id}" if tenant_id else "desk"


def mask(address: str) -> str:
    name, _, domain = address.partition("@")
    return f"{name[0]}•••{name[-1] if len(name) > 1 else ''}@{domain}"


class Alerts:
    def __init__(
        self,
        sf: sessionmaker,
        vault: Vault,
        clock: Clock,
        settings: Settings,
        *,
        mailer: Mailer | None = None,
        push: WebPush | None = None,
        inbox: Inbox | None = None,
    ):
        self.sf, self.vault, self.clock, self.settings = sf, vault, clock, settings
        self.base_url = settings.public_url.rstrip("/")
        # Push services want a public address of whoever sends the notifications.
        contact = self.base_url if self.base_url.startswith("https://") else "https://github.com/broukrutha/relay-ndr"
        self.push = push or WebPush(settings.secret_key, contact)
        self.mailer = mailer
        if mailer is None and settings.smtp_user and settings.smtp_password:
            self.mailer = Mailer(
                settings.smtp_host,
                settings.smtp_port,
                settings.smtp_user,
                settings.smtp_password,
                settings.mail_from or settings.smtp_user,
            )
        self.inbox = inbox
        if inbox is None and settings.imap_host and settings.smtp_user and settings.smtp_password:
            self.inbox = Inbox(settings.imap_host, settings.smtp_user, settings.smtp_password)
        self._mail_read, self._mail_tries = 0, 0  # up to which mail, and how often the next one failed
        self._mail_due: datetime | None = None

    # -- what happened (called inside the caller's transaction) -----------------
    def message_sent(self, session: Session, conv: Conversation, message: Message) -> None:
        """Relay or an operator wrote to the customer."""
        if conv.channel != "eval":
            session.flush()
            said = select(Message.channel).where(Message.conversation_id == conv.id, Message.actor == "customer")
            by_mail = self.inbox and session.scalar(said.order_by(Message.id.desc()).limit(1)) == "email"
            self._queue(session, chat_scope(conv.id), conv.id, "message", message.id, timedelta(0) if by_mail else GRACE)

    def _in_the_chat(self, session: Session, conv: Conversation) -> bool:
        presence = session.get(Presence, conv.id)
        return bool(presence and presence.customer_at and presence.customer_at > self.clock.now() - WATCHING)

    def can_ring(self, session: Session, conv: Conversation) -> bool:
        """The customer has the chat open, or a device of theirs shows notifications."""
        push = select(Subscription.id).where(
            Subscription.scope == chat_scope(conv.id), Subscription.channel == "push", Subscription.status == "active"
        )
        return self._in_the_chat(session, conv) or session.scalar(push.limit(1)) is not None

    def calling(self, session: Session, conv: Conversation) -> None:
        """Relay rings. An open chat rings by itself; other devices get a notification at once."""
        wait = GRACE if self._in_the_chat(session, conv) else timedelta(0)
        self._queue(session, chat_scope(conv.id), conv.id, "call", None, wait, channel="push")

    def told_of(self, session: Session, conv: Conversation, since: datetime) -> bool:
        """A device of the customer was sent the notification of a ring. Most phones cannot say whether
        it was shown, so it counts as shown: a customer is never called and reminded as well."""
        sent = select(Notice.id).where(Notice.conversation_id == conv.id, Notice.kind == "call", Notice.status == "sent", Notice.created_at >= since)
        return session.scalar(sent.limit(1)) is not None

    def needs_person(self, session: Session, conv: Conversation) -> None:
        self._queue(session, self._desk_of(conv), conv.id, "escalated", None, GRACE)

    def customer_wrote(self, session: Session, conv: Conversation, message: Message) -> None:
        """The customer answered while an operator has the chat."""
        self._queue(session, self._desk_of(conv), conv.id, "wrote", message.id, GRACE)

    @staticmethod
    def _desk_of(conv: Conversation) -> str:
        return desk_scope(conv.tenant_id if conv.channel == "demo" else None)

    def _queue(
        self,
        session: Session,
        scope: str,
        conversation_id: str | None,
        kind: str,
        message_id: int | None,
        wait: timedelta,
        channel: str | None = None,
    ) -> None:
        now = self.clock.now()
        targets = select(Subscription.id).where(Subscription.scope == scope, Subscription.status == "active")
        if channel:
            targets = targets.where(Subscription.channel == channel)
        for subscription_id in session.scalars(targets):
            session.execute(
                insert(Notice)
                .values(
                    subscription_id=subscription_id,
                    conversation_id=conversation_id,
                    message_id=message_id,
                    kind=kind,
                    status="waiting",
                    next_attempt_at=now + wait,
                    created_at=now,
                )
                .on_conflict_do_nothing()
            )

    # -- sending ----------------------------------------------------------------
    def deliver(self, limit: int = 10) -> int:
        """Send what is due. Safe to run in several processes at once."""
        done = 0
        while done < limit:
            claimed, outgoing = self._claim()
            if not claimed:
                break
            done += 1
            if outgoing is not None:
                self._settle(outgoing, self._send(outgoing))
        return done

    def _claim(self) -> tuple[bool, Outgoing | None]:
        now = self.clock.now()
        with self.sf.begin() as session:
            notice = session.scalars(
                select(Notice)
                .where(Notice.status.in_(("waiting", "sending")), Notice.next_attempt_at <= now)
                .order_by(Notice.next_attempt_at, Notice.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            ).first()
            if notice is None:
                return False, None
            subscription = session.get(Subscription, notice.subscription_id)
            conv = session.get(Conversation, notice.conversation_id) if notice.conversation_id else None
            skip = self._not_needed(session, notice, subscription, conv, now)
            if skip:
                notice.status, notice.last_error = ("seen", None) if skip == "seen" else ("dropped", skip)
                notice.settled_at, notice.next_attempt_at = now, None
                return True, None
            notice.status = "sending"
            notice.attempts += 1
            notice.next_attempt_at = now + LEASE  # a sender that dies here is replaced after this
            title, text, url = self._words(session, notice, conv, subscription.channel)
            return True, Outgoing(
                notice_id=notice.id,
                subscription_id=subscription.id,
                channel=subscription.channel,
                target=self.vault.decrypt(subscription.target_enc),
                title=title,
                text=text,
                url=url,
                topic=re.sub(r"[^A-Za-z0-9_-]", "", conv.id if conv else "relay")[:32],
                attempts=notice.attempts,
                practice=bool(conv and conv.channel == "demo"),
                language=conv.language if conv and subscription.scope == chat_scope(conv.id) else None,
            )

    def _not_needed(
        self, session: Session, notice: Notice, subscription: Subscription, conv: Conversation | None, now: datetime
    ) -> str | None:
        """Why this notice must not go out now, checked at the last moment."""
        if subscription.status != "active":
            return "switched_off"
        if notice.created_at < now - STALE:
            return "too_old"
        if notice.kind == "hello":
            return "customer_stop" if conv and conv.opted_out else None
        assert conv is not None
        for_customer = notice.kind in ("message", "call")
        if for_customer and conv.opted_out:
            return "customer_stop"
        if notice.kind == "call":
            call = session.scalars(select(Call).where(Call.conversation_id == conv.id, Call.status == "ringing")).first()
            if call is None or call.received_at:
                return "seen" if call else "handled"
        presence = session.get(Presence, conv.id)
        if presence and notice.message_id:
            read = presence.customer_seen if for_customer else presence.desk_seen
            if read >= notice.message_id:
                return "seen"
        if not for_customer:
            if not (conv.human_takeover or conv.state == "escalated"):
                return "handled"
            if presence and presence.desk_at and presence.desk_at > now - WATCHING:
                return "seen"
        sent = select(func.count()).where(Notice.subscription_id == subscription.id, Notice.status == "sent")
        if session.scalar(sent.where(Notice.created_at > now - DAY)) >= NOTICES_PER_SUBSCRIPTION:
            return "limit"
        if subscription.channel == "email":
            if self.mailer is None:
                return "email_not_set_up"
            if not for_customer and session.scalar(
                sent.where(Notice.conversation_id == conv.id, Notice.settled_at > now - DESK_EMAIL_GAP)
            ):
                return "just_emailed"
            if self._emails_today(session, now) >= self.settings.mail_daily_limit:
                return "limit"
        return None

    @staticmethod
    def _emails_today(session: Session, now: datetime) -> int:
        return session.scalar(
            select(func.count())
            .select_from(Notice)
            .join(Subscription, Notice.subscription_id == Subscription.id)
            .where(Subscription.channel == "email", Notice.status == "sent", Notice.created_at > now - DAY)
        )

    def _words(self, session: Session, notice: Notice, conv: Conversation | None, channel: str = "push") -> tuple[str, str, str]:
        if conv is None:
            return "Alerts are on", "You will hear about cases that need a person.", self.base_url + "/desk"
        ndr = session.get(Ndr, conv.ndr_pk)
        assert ndr is not None
        if notice.kind in ("message", "call", "hello"):
            url = self.base_url + chat_path(self.vault, conv.id)
            name = phrase("title_brand", conv.language, brand=ndr.brand) if ndr.brand else phrase("title", conv.language)
            title = f"{name}, {ndr.awb}"
            if notice.kind == "hello":
                newest = select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.desc()).limit(1)
                open_question = session.scalars(newest).first() if channel == "email" else None
                asked = "\n\n" + self._shown(open_question) if open_question and open_question.actor != "customer" else ""
                return title, phrase("notice_on", conv.language) + asked, url
            if notice.kind == "call":
                return title, phrase("call_incoming", conv.language), url
            return title, self._shown(session.get(Message, notice.message_id)), url
        url = f"{self.base_url}/{'desk' if conv.channel == 'demo' else 'ops'}#{conv.id}"
        if notice.kind == "wrote":
            return f"{ndr.awb}: the customer replied", "Open the case to read the message.", url
        reason = conv.escalation_reason or ""
        text = "Relay does not speak this customer's language." if reason.startswith("unsupported_language") else NEEDS.get(
            reason, "Open the case to see what the customer needs."
        )
        return f"{ndr.awb} needs a person", text, url

    def _shown(self, message: Message) -> str:
        if message.template == "confirm_address":  # the address itself stays in the chat
            return templates.render("confirm_address", message.language, ist_now(self.clock), summary="…")
        return message.text

    def _send(self, out: Outgoing) -> DeliveryError | None:
        try:
            if out.channel == "push":
                self.push.send(
                    self.vault_json(out.target),
                    {"title": out.title, "body": out.text[:300], "url": out.url, "tag": out.topic},
                    topic=out.topic,
                )
            else:
                customer = "/chat#" in out.url
                practice = phrase("mail_practice", out.language) + " " if out.practice else ""
                answers = self.inbox.address(self._reply_tag(out.subscription_id)) if self.inbox and customer else None
                if answers:
                    practice = phrase("mail_reply", out.language) + " " + practice
                self.mailer.send(
                    out.target,
                    out.title,
                    out.text,
                    heading=out.title,
                    footer=practice + (phrase("mail_footer", out.language) if customer else "You asked for desk alerts."),
                    reference=f"relay-notice-{out.notice_id}",  # NOTICE finds it in the answer
                    url=out.url,
                    label=phrase("mail_open", out.language) if customer else "Open the case",
                    unsubscribe=self.stop_link(out.subscription_id),
                    unsubscribe_label=phrase("mail_stop", out.language),
                    reply_to=answers,
                    thread=f"relay-chat-{out.topic}" if customer else None,
                )
        except DeliveryError as problem:
            return problem
        return None

    @staticmethod
    def vault_json(text: str) -> dict[str, str]:
        endpoint, p256dh, auth = text.split("\n")
        return {"endpoint": endpoint, "p256dh": p256dh, "auth": auth}

    def _settle(self, out: Outgoing, problem: DeliveryError | None) -> None:
        now = self.clock.now()
        with self.sf.begin() as session:
            notice = session.get(Notice, out.notice_id, with_for_update=True)
            if notice.status != "sending" or notice.attempts != out.attempts:
                return  # another sender took over after our lease
            notice.last_error = str(problem)[:80] if problem else None
            if isinstance(problem, TryLater) and out.attempts <= len(BACKOFF_S):
                notice.status = "waiting"
                notice.next_attempt_at = now + timedelta(seconds=BACKOFF_S[out.attempts - 1])
                return
            notice.status = "failed" if problem else "sent"
            notice.settled_at, notice.next_attempt_at = now, None
            if isinstance(problem, Gone):
                self._stop(session, Subscription.id == out.subscription_id)
            log.info("notice %s by %s: %s", out.notice_id, out.channel, notice.status)
            if notice.kind == "message":
                conv = session.get(Conversation, notice.conversation_id)
                audit.record(
                    session,
                    self.clock,
                    kind="notice.failed" if problem else "notice.sent",
                    tenant_id=conv.tenant_id,
                    ndr_pk=conv.ndr_pk,
                    conversation_id=conv.id,
                    channel=out.channel,
                )

    # -- switching notifications on and off ---------------------------------------
    def state(self, session: Session, scope: str) -> dict:
        """What the page needs to offer notifications for this chat or desk."""
        email = session.scalars(
            select(Subscription)
            .where(Subscription.scope == scope, Subscription.channel == "email", Subscription.status != "stopped")
            .order_by((Subscription.status == "active").desc(), Subscription.updated_at.desc())
            .limit(1)
        ).first()
        return {
            "push_key": self.push.public_key,
            "email_offered": self.mailer is not None,
            "email": mask(self.vault.decrypt(email.target_enc)) if email else None,
            "email_on": bool(email and email.status == "active"),
        }

    def _save(self, session: Session, scope: str, channel: str, target: str, identity: str, **values) -> str:
        now = self.clock.now()
        return session.execute(
            insert(Subscription)
            .values(
                id="sub_" + secrets.token_urlsafe(18),
                scope=scope,
                channel=channel,
                target_enc=self.vault.encrypt(target),
                target_tag=self.vault.fingerprint(f"{channel}:{identity}"),
                created_at=now,
                updated_at=now,
                **values,
            )
            .on_conflict_do_update(
                constraint="uq_subscriptions_target",
                set_={"target_enc": self.vault.encrypt(target), "updated_at": now, **values},
            )
            .returning(Subscription.id)
        ).scalar_one()

    def _stop(self, session: Session, *where) -> None:
        session.execute(
            update(Subscription)
            .where(*where, Subscription.status != "stopped")
            .values(status="stopped", code_tag=None, updated_at=self.clock.now())
        )

    def _allowed(self, session: Session, conversation_id: str | None) -> None:
        if conversation_id and session.get(Conversation, conversation_id).opted_out:
            raise Refused("This chat is closed because you asked us to stop.")

    def push_on(self, scope: str, endpoint: str, p256dh: str, auth: str, *, conversation_id: str | None = None) -> None:
        try:
            target = check_subscription(endpoint, p256dh, auth)
        except ValueError:
            raise Refused("This browser's notifications are not supported.") from None
        with self.sf.begin() as session:
            self._allowed(session, conversation_id)
            before = session.scalar(
                select(Subscription.status).where(
                    Subscription.scope == scope,
                    Subscription.target_tag == self.vault.fingerprint("push:" + endpoint),
                )
            )
            sid = self._save(session, scope, "push", "\n".join(target.values()), endpoint, status="active")
            if before != "active":  # the first one is the proof that it works
                self._greet(session, sid, conversation_id)

    def _greet(self, session: Session, subscription_id: str, conversation_id: str | None) -> None:
        now = self.clock.now()
        session.add(
            Notice(
                subscription_id=subscription_id, conversation_id=conversation_id, kind="hello", status="waiting",
                attempts=0, next_attempt_at=now, created_at=now,
            )
        )

    def push_off(self, scope: str, endpoint: str) -> None:
        with self.sf.begin() as session:
            tag = self.vault.fingerprint("push:" + endpoint)
            self._stop(session, Subscription.scope == scope, Subscription.target_tag == tag)

    @staticmethod
    def _mailbox(address: str) -> str:
        """One mailbox, however it is written: limits must not be dodged with dots or +tags."""
        name, _, domain = address.lower().partition("@")
        if domain in ("gmail.com", "googlemail.com"):
            name, domain = name.partition("+")[0].replace(".", ""), "gmail.com"
        return f"{name}@{domain}"

    def email_start(self, scope: str, address: str, *, conversation_id: str | None = None, practice_tenant: str | None = None) -> str:
        """Send a code to the address. Nothing else is ever sent there before the code comes back."""
        if self.mailer is None:
            raise Refused("Email is not set up on this server.")
        address = address.strip()
        if len(address) > 200 or ".." in address or not _ADDRESS.fullmatch(address):
            raise Refused("Check the email address.")
        code = f"{secrets.randbelow(1_000_000):06d}"
        now = self.clock.now()
        with self.sf.begin() as session:
            # One request at a time, so parallel requests cannot pass the limits together.
            session.execute(select(func.pg_advisory_xact_lock(0x52454C41)))
            self._allowed(session, conversation_id)
            tag = self.vault.fingerprint("email:" + self._mailbox(address))
            codes = (
                select(func.count())
                .select_from(Notice)
                .join(Subscription, Notice.subscription_id == Subscription.id)
                .outerjoin(Conversation, Notice.conversation_id == Conversation.id)
                .where(Notice.kind == "code", Notice.created_at > now - DAY)
            )
            limits = [
                (Subscription.target_tag == tag, CODES_PER_ADDRESS),
                (Subscription.scope == scope, CODES_PER_CHAT),
                (Notice.id > 0, CODES_IN_ALL),
            ]
            if practice_tenant:
                mine = or_(Conversation.tenant_id == practice_tenant, Subscription.scope == desk_scope(practice_tenant))
                limits.append((mine, CODES_PER_PRACTICE_DESK))
            if any(session.scalar(codes.where(rule)) >= most for rule, most in limits):
                raise Refused("Too many codes were requested today. Try again tomorrow.")
            if self._emails_today(session, now) >= self.settings.mail_daily_limit:
                raise Refused("Email is resting for today. Phone notifications still work.")
            sid = self._save(
                session, scope, "email", address, self._mailbox(address), status="pending", code_tries=0,
                code_expires_at=now + CODE_TTL, code_tag=None,
            )
            session.get(Subscription, sid).code_tag = self.vault.fingerprint(f"code:{sid}:{code}")
            notice = Notice(
                subscription_id=sid, conversation_id=conversation_id, kind="code", status="sent",
                attempts=1, created_at=now, settled_at=now,
            )
            session.add(notice)
            session.flush()
            reference = f"relay-code-{notice.id}"
            conv = session.get(Conversation, conversation_id) if conversation_id else None
            language = conv.language if conv else None
        try:
            self.mailer.send(
                address,
                phrase("mail_code", language, code=code),
                code,
                heading=phrase("mail_code_title", language),
                footer=phrase("mail_code_note", language),
                reference=reference,
            )
        except DeliveryError as problem:
            log.warning("code email not sent: %s", problem)
            raise Refused(
                "This mailbox does not exist." if isinstance(problem, Gone) else "The email could not be sent just now. Try again."
            ) from None
        return mask(address)

    def email_confirm(self, scope: str, code: str) -> None:
        now = self.clock.now()
        with self.sf.begin() as session:
            sub = session.scalars(
                select(Subscription)
                .where(Subscription.scope == scope, Subscription.channel == "email", Subscription.status == "pending")
                .order_by(Subscription.updated_at.desc())
                .limit(1)
                .with_for_update()
            ).first()
            usable = sub and sub.code_tag and sub.code_expires_at > now and sub.code_tries < CODE_TRIES
            if usable:
                sub.code_tries += 1
                if hmac.compare_digest(sub.code_tag, self.vault.fingerprint(f"code:{sub.id}:{code.strip()}")):
                    # One address per chat or desk: the new one replaces the old.
                    self._stop(
                        session, Subscription.scope == scope, Subscription.channel == "email", Subscription.id != sub.id
                    )
                    sub.status, sub.code_tag, sub.updated_at = "active", None, now
                    if self.inbox and scope.startswith("chat:"):  # the first email of the thread, to answer at any time
                        cid = scope.removeprefix("chat:")
                        self._greet(session, sub.id, cid)
                    return
                left = CODE_TRIES - sub.code_tries
        if usable and left:
            raise Refused("That code is not right. Check the latest email.")
        raise Refused("This code no longer works. Ask for a new one.")

    def email_off(self, scope: str) -> None:
        with self.sf.begin() as session:
            self._stop(session, Subscription.scope == scope, Subscription.channel == "email")

    # -- the link in every email ----------------------------------------------------
    def _signature(self, subscription_id: str) -> str:
        return self.vault.fingerprint("stop-emails:" + subscription_id)[:32]

    def stop_link(self, subscription_id: str) -> str:
        return f"{self.base_url}/stop-emails/{subscription_id}.{self._signature(subscription_id)}"

    def stop_by_link(self, token: str, *, act: bool) -> str | None:
        """The language to answer in, or None for a link Relay did not make."""
        subscription_id, _, signature = token.partition(".")
        if not hmac.compare_digest(signature.encode(), self._signature(subscription_id).encode()):
            return None
        with self.sf.begin() as session:
            sub = session.get(Subscription, subscription_id)
            conv = session.get(Conversation, sub.scope.removeprefix("chat:")) if sub else None
            if act:
                self._stop(session, and_(Subscription.id == subscription_id, Subscription.channel == "email"))
            return conv.language if conv else "en"

    # -- answers by email -------------------------------------------------------------
    def _reply_tag(self, subscription_id: str) -> str:
        return "r" + self.vault.fingerprint("mail-answers:" + subscription_id)[:20]

    def read_answers(self, take: Callable[[str, str, str, int | None], object]) -> int:
        """Read new mail when somebody may have answered, and hand every answer to
        `take(conversation, text, ref, seen)`. The same mail always has the same `ref`,
        so it counts once however often it is read. `seen` is the message they answered."""
        now = self.clock.now()
        if self.inbox is None or (self._mail_due and now < self._mail_due):
            return 0
        self._mail_due = now + READ_MAIL
        with self.sf() as session:
            asked = select(Notice.id).join(Subscription, Notice.subscription_id == Subscription.id).where(
                Subscription.channel == "email", Subscription.scope.like("chat:%"), Notice.status == "sent",
                Notice.kind != "code", Notice.settled_at > now - ANSWERS_FOR,
            )
            if session.scalar(asked.limit(1)) is None:
                return 0
        taken = 0
        try:
            for number, tag, mail in self.inbox.answers(self._mail_read, now):
                try:
                    taken += self._take(tag, mail, take) if tag and mail else 0
                except Exception as problem:
                    self._mail_tries += 1
                    log.warning("an answer by email was not taken: %s", type(problem).__name__)
                    if self._mail_tries < 3:
                        return taken  # once more, before the mails after it
                self._mail_read, self._mail_tries = number, 0
        except (imaplib.IMAP4.error, OSError) as problem:
            self._mail_due = now + MAIL_REST
            log.warning("the mailbox cannot be read: %s", type(problem).__name__)
        return taken

    def _take(self, tag: str, mail: EmailMessage, take: Callable[[str, str, str, int | None], object]) -> int:
        """Two locks: the secret address Relay's emails are answered to, and the
        address of the sender, which has to be the one that was confirmed with a code."""
        who = self.vault.fingerprint("email:" + self._mailbox(sender(mail)))
        with self.sf() as session:
            theirs = session.execute(
                select(Subscription.id, Subscription.scope).where(
                    Subscription.channel == "email", Subscription.target_tag == who, Subscription.scope.like("chat:%")
                )
            ).all()
        scope = next((scope for sid, scope in theirs if hmac.compare_digest(self._reply_tag(sid), tag)), None)
        text = own_words(mail, self.inbox.user) if scope and not automatic(mail) else ""
        if not text:
            return 0
        ref = "mail-" + self.vault.fingerprint("mail:" + str(mail.get("Message-ID") or mail.get("Date", "")))[:40]
        case, notice = scope.removeprefix("chat:"), NOTICE.search(str(mail.get("In-Reply-To", "")))
        with self.sf() as session:
            shown = select(Notice.message_id).where(Notice.id == int(notice[1]), Notice.conversation_id == case) if notice else None
            seen = session.scalar(shown) if shown is not None else None
        take(case, text[:LONGEST_ANSWER], ref, seen)
        return 1
