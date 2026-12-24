"""Conversation engine: one deterministic state machine for chat, eval and ops.

States: opened -> collecting -> awaiting_confirmation -> booking -> resolved
        plus escalated (desk owns it) and opted_out (STOP).

The language layer only extracts fields. Everything consequential is decided
here and in policy.py: a write happens only after an explicit "yes" to the
current proposal version, the date is re-validated at that moment, and any
change of date or slot creates a new proposal that needs a fresh "yes".
"""

from __future__ import annotations

import logging
import secrets
import uuid
from collections.abc import Callable, Iterator, Sequence
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from relay.conversation import consent, intents, languages, model, questions, spoken, templates
from relay.conversation.address import address_fields
from relay.conversation.calls import NOBODY_ASKED, Calls
from relay.conversation.nlu import Parsed, parse
from relay.conversation.policy import SLOTS, check_booking, eligible_dates, open_slots
from relay.conversation.scripts import normalise
from relay.core import audit
from relay.core.clock import IST, Clock, ist_now
from relay.core.config import Settings
from relay.core.crypto import Vault
from relay.core.privacy import mask_payment_data
from relay.core.tenants import TenantKeyExpired, get_or_create_tenant
from relay.db.models import (
    LIVE_ACTION_STATUSES,
    Action,
    BrandSetting,
    Conversation,
    Event,
    Message,
    Ndr,
    Notice,
    Tenant,
)
from relay.ingestion.poller import upsert_ndr
from relay.integrations.tms.client import TmsClient
from relay.live import presence
from relay.notifications.alerts import Alerts
from relay.writeback.runner import SETTLED, STALE_PREFIX, ActionRunner

log = logging.getLogger("relay.engine")

REATTEMPT_REASONS = {"CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED"}
OPENERS = {"CUSTOMER_NOT_REACHABLE": "opener_not_reachable", "FUTURE_DELIVERY_REQUESTED": "opener_future"}
# reasons that start with something other than a new day and slot
WORKFLOWS = {"ADDRESS_ISSUE": "address", "COD_NOT_READY": "prepaid", "CUSTOMER_REFUSED": "refusal"}
MAX_UNCLEAR = 3
LANGUAGE_CHANGES_PER_MINUTE = 10
MODEL_READS_PER_CHAT = 8  # in 24 hours
MODEL_LOCK = 0x4D4F444C  # advisory lock: reads are counted one at a time
# escalation_reason of a case an operator marked done: a new request reopens it.
CLOSED_BY_DESK = "closed_by_desk"
# Escalations about the write itself: a later confirmation by the TMS ends them.
WRITE_REASONS = ("write_unconfirmed", "write_not_in_timeline", "write_failed", "shipment_state_changed")
# States in which the bot is waiting for the customer (silence timer applies).
ACTIVE_STATES = ("opened", "collecting", "awaiting_confirmation")
# Messages that name one exact change and ask for a yes. A yes to anything else
# ("today or tomorrow?", "please don't share card numbers") agrees to nothing.
YES_OR_NO = (
    "propose", "only_slot", "instead", "reconfirm", "reminder_proposal", "confirm_address", "confirm_prepaid", "confirm_rto",
)
FLOW_INTENT = {"address": "address", "prepaid": "prepaid", "refusal": "rto", "rto": "rto"}  # the request each flow is about
# What the address, payment and refusal flows ask, repeated after an answer to a question.
FLOW_QUESTIONS = {
    "address": ("address", "house", "landmark", "city", "pin", "pin_missing", "pin_wait"),
    "prepaid": ("prepaid",),
    "refusal": ("refusal",),
    "rto": ("refusal",),
}


class _AskModel(Exception):
    """Ends a turn that has to wait for the language model."""

    def __init__(self, text: str, private: list[str]):
        super().__init__()  # neither may show up in a log
        self.text, self.private = text, private


def model_rests(session: Session, now: datetime) -> bool:
    """Whether the last reads all failed, a moment ago."""
    last = session.scalars(
        select(Event).where(Event.kind == "model.read", Event.created_at > now - timedelta(seconds=model.REST_S))
        .order_by(Event.id.desc()).limit(model.FAILURES)
    ).all()
    return len(last) == model.FAILURES and all(event.detail.get("problem") for event in last)


# Conversations about test shipments: the evaluator's and the practice desk's.
TEST_CHANNELS = ("eval", "demo")


def same_contact(ndr: Ndr, channel: str):
    """SQL: the other conversations a customer's STOP covers.

    In real outreach that is everyone behind the same phone number. The TMS
    sandbox gives every test shipment one shared phone number, so between two
    test conversations only the same shipment counts as the same customer."""
    contact = and_(Ndr.tenant_id == ndr.tenant_id, Ndr.contact_tag == ndr.contact_tag)
    if channel in TEST_CHANNELS:
        contact = and_(contact, or_(Ndr.awb == ndr.awb, Conversation.channel.not_in(TEST_CHANNELS)))
    return contact


def last_said(session: Session, conversation_id: str) -> str | None:
    """The template of the last message the customer was sent (None for an operator's)."""
    return session.scalars(
        select(Message.template)
        .where(Message.conversation_id == conversation_id, Message.actor != "customer")
        .order_by(Message.id.desc())
        .limit(1)
    ).first()


class ConversationNotFound(Exception):
    pass


class NoOpenNdr(Exception):
    pass


def opening_language(preferred: str | None) -> str:
    """Language of the first message, from the TMS preference ("ta", "bn-IN")."""
    code = (preferred or "").strip().lower().replace("_", "-").partition("-")[0]
    # 'hi' customers open in Roman Hinglish (most northern customers reply in it);
    # the engine switches to Devanagari as soon as the customer writes in it.
    code = {"hi": "hinglish", "od": "or"}.get(code, code)
    return code if code in languages.supported() else "en"


def outside_quiet_hours(at: datetime, policy: BrandSetting | None) -> datetime:
    """Move a customer reminder out of the brand's quiet hours (IST) to the
    hour they end. Equal start and end hours mean no quiet hours."""
    if policy is None or policy.quiet_start_hour == policy.quiet_end_hour:
        return at
    local = at.astimezone(IST)
    start, end = policy.quiet_start_hour, policy.quiet_end_hour
    quiet = start <= local.hour < end if start < end else (local.hour >= start or local.hour < end)
    if not quiet:
        return at
    resume = local.replace(hour=end, minute=0, second=0, microsecond=0)
    if resume <= local:
        resume += timedelta(days=1)
    return resume.astimezone(at.tzinfo)


def _values(data: Any) -> Iterator[str]:
    """Every text in nested personal data."""
    if isinstance(data, dict):
        for value in data.values():
            yield from _values(value)
    elif data:
        yield str(data)


class Engine:
    def __init__(
        self,
        sf: sessionmaker,
        vault: Vault,
        clock: Clock,
        settings: Settings,
        tms_for_tenant: Callable[[Tenant], TmsClient],
        *,
        worker_id: str | None = None,
    ):
        self.sf = sf
        self.vault = vault
        self.clock = clock
        self.settings = settings
        self.tms_for_tenant = tms_for_tenant
        self.alerts = Alerts(sf, vault, clock, settings)
        self.calls = Calls(self)
        self.model_transport: httpx.BaseTransport | None = None  # tests put a stand-in here
        self.speech_transport: httpx.BaseTransport | None = None  # and here
        self.runner = ActionRunner(
            sf,
            clock,
            tms_for_tenant,
            lease_seconds=settings.lease_seconds,
            max_attempts=settings.action_max_attempts,
            worker_id=worker_id,
            on_settled=self.on_action_settled,
            decrypt_payload=self.vault.decrypt_json,
        )

    # ------------------------------------------------------------------
    # conversation start
    # ------------------------------------------------------------------
    def start_conversation(
        self, tms_api_key: str, awb: str, *, channel: str = "eval", language: str | None = None
    ) -> tuple[str, list[str]]:
        """Open (or return) the conversation for the current open NDR of `awb`.
        `channel` (eval | chat) is recorded; behaviour is identical."""
        with self.sf.begin() as session:
            tenant = get_or_create_tenant(
                session, self.vault, self.clock, tms_api_key, self.settings.tenant_key_ttl_hours
            )
            session.expunge(tenant)
        with self.tms_for_tenant(tenant) as client:
            items = client.find_ndrs_by_awb(awb)
        candidates = [i for i in items if str(i.get("awb")) == awb and (i.get("status") in (None, "open"))]
        if not candidates:
            raise NoOpenNdr(awb)
        item = max(candidates, key=lambda i: (i.get("attempt_no") or 0, str(i.get("attempted_at") or "")))

        return self.open_case(tenant.id, item, channel=channel, source="lookup", language=language)

    def open_case(
        self, tenant_id: str, item: dict[str, Any], *, channel: str, source: str, language: str | None = None
    ) -> tuple[str, list[str]]:
        """Open (or return) the conversation for one NDR as the TMS describes it.
        `language` is one a person picked by name; otherwise the TMS preference decides."""
        with self.sf.begin() as session:
            ndr, _ = upsert_ndr(session, self.vault, self.clock, tenant_id, item, source=source)
            conv_id = self._create_conversation(session, ndr, channel=channel, language=language)
            # A duplicate start may arrive after a STOP or a desk takeover.
            conv = session.get(Conversation, conv_id, with_for_update=True)
            assert conv is not None
            if channel == "eval" and conv.channel == "demo":
                # Started from the desk of this account; whoever holds its TMS key may play the customer.
                conv.channel = channel
            if not self._can_message(conv):
                return conv_id, []
            first = session.scalars(
                select(Message)
                .where(Message.conversation_id == conv_id, Message.actor == "bot")
                .order_by(Message.id)
            ).first()
            return conv_id, [first.text] if first else []

    def _create_conversation(
        self, session: Session, ndr: Ndr, *, channel: str = "chat", language: str | None = None
    ) -> str:
        now = self.clock.now()
        if language not in languages.supported():
            language = opening_language(ndr.preferred_language)
        suppressed = bool(
            ndr.contact_tag
            and session.scalar(
                select(Conversation.id)
                .join(Ndr, Conversation.ndr_pk == Ndr.id)
                .where(same_contact(ndr, channel), Conversation.opted_out.is_(True))
                .limit(1)
            )
        )
        workflow = WORKFLOWS.get(ndr.reason_code)
        automated = workflow is not None or ndr.reason_code in REATTEMPT_REASONS
        policy = self.brand_policy(session, ndr.tenant_id, ndr.brand)
        opener = "opener_" + workflow if workflow else OPENERS.get(ndr.reason_code, "opener_other")
        if workflow == "prepaid" and not self._policy_allows(policy, language, "prepaid"):
            workflow, opener = None, "opener_cash"  # the brand takes cash only: offer another day
        brand_name = (policy.display_name if policy else None) or ndr.brand or "Dellivery"
        conv_id = "cnv_" + secrets.token_urlsafe(18)
        inserted = session.execute(
            insert(Conversation)
            .values(
                id=conv_id,
                tenant_id=ndr.tenant_id,
                ndr_pk=ndr.id,
                opted_out=suppressed,
                state="opted_out" if suppressed else ("opened" if automated else "escalated"),
                language=language,
                draft={},
                workflow=workflow or "reattempt",
                followup_due_at=self._reminder_due(policy, now) if automated else None,
                proposal_version=0,
                channel=channel,
                escalation_reason=None if automated else "reason_not_automated_yet",
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_conversations_ndr")
            .returning(Conversation.id)
        ).scalar_one_or_none()
        if inserted is None:
            return session.scalars(select(Conversation.id).where(Conversation.ndr_pk == ndr.id)).one()
        conv = session.get(Conversation, conv_id)
        assert conv is not None
        audit.record(
            session,
            self.clock,
            tenant_id=ndr.tenant_id,
            ndr_pk=ndr.id,
            conversation_id=conv_id,
            kind="conversation.started",
            language=language,
            reason_code=ndr.reason_code,
        )
        if suppressed:
            conv.followup_due_at = None
            audit.record(
                session, self.clock, kind="message.suppressed", reason="contact_opt_out", **self._ctx(conv)
            )
            return conv_id
        # The brand, the AWB tail and, where the text names it, the courier's
        # reason (mapped to fixed wording, never echoed raw).
        self._say(
            session,
            conv,
            opener,
            tone=policy.tone if policy else "friendly",
            brand=brand_name,
            tail=ndr.awb[-4:],
            reason=templates.remark_reason(ndr.reason_code, ndr.courier_remark, language),
        )
        if not automated:
            audit.record(
                session,
                self.clock,
                tenant_id=ndr.tenant_id,
                ndr_pk=ndr.id,
                conversation_id=conv_id,
                kind="conversation.escalated",
                reason="reason_not_automated_yet",
            )
            self.alerts.needs_person(session, conv)
        return conv_id

    # ------------------------------------------------------------------
    # customer messages
    # ------------------------------------------------------------------
    def handle_customer_message(
        self,
        conversation_id: str,
        text: str,
        *,
        channel: str | None = None,
        ref: str | None = None,
        wait_s: float | None = None,
    ) -> list[str]:
        """Process one customer turn from any channel; returns the bot replies.
        `channel` labels the stored message (defaults to the conversation's).
        `wait_s` is how long to wait for a TMS write before saying that it is
        still being confirmed (default: the evaluator's deadline).

        An empty turn means the customer stayed silent (evaluators replay
        silence this way): it is handled like the silence timer, never parsed.

        An earlier write left unconfirmed (a serverless instance stopped
        mid-turn) is finished first, and what that settlement told the
        customer leads this turn's reply, so no confirmation is lost.

        `ref` identifies one customer message across resends: a message
        whose ref is already stored is not processed again."""
        with self.sf() as db:
            row = db.execute(
                select(Conversation.channel, Conversation.language).where(Conversation.id == conversation_id)
            ).one_or_none()
        if row is None or (row.channel == "demo" and channel is None):
            raise ConversationNotFound(conversation_id)  # practice chats are not open to the evaluator
        if text.strip() and parse(text, ist_now(self.clock), row.language).stop:
            # STOP first: an older write settled afterwards is recorded, but
            # its confirmation is never sent in reply to a STOP.
            replies = self._customer_turn(conversation_id, text, channel=channel, ref=ref, wait_s=wait_s)
            self._finish_open_writes(conversation_id)
            return replies
        recovered = self._finish_open_writes(conversation_id)
        if not text.strip():
            return recovered + self.silence(conversation_id)
        return recovered + self._customer_turn(conversation_id, text, channel=channel, ref=ref, wait_s=wait_s)

    def _customer_turn(
        self, conversation_id: str, text: str, *, channel: str | None, ref: str | None, wait_s: float | None
    ) -> list[str]:
        """One turn. When only the model can read the message, the turn is undone,
        the model is asked with nothing locked or open, and the turn runs again
        on the chat as it is by then: a STOP or an operator may have come first."""
        try:
            return self._run_turn(conversation_id, text, channel=channel, ref=ref, wait_s=wait_s)
        except _AskModel as ask:
            heard = self._ask_model(conversation_id, ask)
        return self._run_turn(conversation_id, text, channel=channel, ref=ref, wait_s=wait_s, heard=heard)

    def _run_turn(
        self, conversation_id: str, text: str, *, channel: str | None, ref: str | None, wait_s: float | None, heard: str | None = None
    ) -> list[str]:
        action_id: uuid.UUID | None = None
        stop_reply: list[str] = []
        with self.sf.begin() as session:
            conv = session.get(Conversation, conversation_id, with_for_update=True)
            if conv is None:
                raise ConversationNotFound(conversation_id)
            if ref and session.scalar(
                select(Message.id).where(Message.conversation_id == conv.id, Message.client_ref == ref)
            ):
                # Resent after a lost reply: the first delivery was processed.
                audit.record(session, self.clock, kind="message.duplicate_ignored", **self._ctx(conv))
                return []
            ndr = session.get(Ndr, conv.ndr_pk)
            assert ndr is not None
            now = self.clock.now()
            call = self.calls.open(session, conv.id)
            if call and call.status == "ringing":
                self.calls.stop(session, conv, "wrote")  # they answered in the chat
            # Payment secrets are masked before the text is stored, parsed or
            # shown on the desk; the turn then gets a safety notice only.
            text, payment_data = mask_payment_data(text)
            parsed = parse(text, ist_now(self.clock), conv.language)
            message = Message(
                conversation_id=conv.id,
                actor="customer",
                text=text,
                language=parsed.language,
                channel=channel or conv.channel,
                created_at=now,
                client_ref=ref,
            )
            session.add(message)
            session.flush()
            presence.sent(session, conv.id, "customer")
            conv.followup_due_at = None
            conv.last_customer_at = now
            conv.updated_at = now
            ctx = self._ctx(conv)
            audit.record(
                session,
                self.clock,
                kind="message.received",
                channel=message.channel,
                actor="customer",
                chars=len(text),
                language=parsed.language,
                **ctx,
            )

            if payment_data:
                audit.record(session, self.clock, kind="privacy.payment_data_masked", **ctx)
            if conv.opted_out:
                audit.record(session, self.clock, kind="message.suppressed", reason="opted_out", **ctx)
                return []
            if parsed.stop:
                if parsed.language and parsed.language != conv.language:
                    conv.language = parsed.language
                in_call = call is not None and call.status == "live"  # STOP ends it
                action_id = self._opt_out(session, conv, ndr)
                if (
                    action_id is not None
                    and self.settings.stop_acknowledgement == "confirm_once"
                    and not conv.human_takeover
                ):
                    # One acknowledgement, tied to the opt-out write; nothing after it.
                    stop_reply = [self._say(session, conv, "opt_out_ack", action_id=action_id, in_call=in_call)]
            elif conv.human_takeover:
                audit.record(session, self.clock, kind="message.suppressed", reason="human_takeover", **ctx)
                self.alerts.customer_wrote(session, conv, message)
                return []
            elif payment_data:
                reply = self._say(session, conv, "no_payment_details")
                self._schedule_followup(session, conv, ndr, now)
                return [reply]
            elif parsed.unsupported and conv.state not in ("resolved", "booking"):
                return self._unsupported_language(session, conv, message, parsed.unsupported)
            else:
                if parsed.unsupported:  # after a booking: read like any words Relay does not know
                    audit.record(session, self.clock, kind="language.unsupported", language=parsed.unsupported, **ctx)
                    heard = ""
                if parsed.language and parsed.language != conv.language:
                    audit.record(
                        session,
                        self.clock,
                        kind="language.switched",
                        previous=conv.language,
                        current=parsed.language,
                        **ctx,
                    )
                    conv.language = parsed.language
                if questions.is_note(parsed.message) or heard == model.SAYS["note_for_delivery_person"]:
                    audit.record(session, self.clock, kind="customer.note", message=message.id, **ctx)
                key, kwargs, action_id = self._route(session, conv, ndr, parsed, text.strip(), heard)
                # Synchronous replies belong only to this turn. Another
                # confirmation may settle before this caller reads its response.
                if key:
                    said = [kwargs.pop("first")] if "first" in kwargs else []
                    replies = [self._say(session, conv, k, **values) for k, values in [*said, (key, kwargs)]]
                    self._schedule_followup(session, conv, ndr, now)
                    return replies

        if action_id is None:
            return []
        action = self.runner.run_until_settled(
            action_id, self.settings.eval_write_deadline_s if wait_s is None else wait_s
        )
        if action.kind == "opt_out":
            return stop_reply
        if action.status not in SETTLED and not action.escalated:
            self._pending_notice(conversation_id, action_id)

        with self.sf() as session:
            conv = session.get(Conversation, conversation_id)
            if conv is None or not self._can_message(conv):
                return []
            rows = session.scalars(
                select(Message.text)
                .where(
                    Message.conversation_id == conversation_id,
                    Message.action_id == action_id,
                    Message.actor == "bot",
                )
                .order_by(Message.id)
            ).all()
            return list(rows)

    def _route(self, session, conv, ndr, parsed, text, heard=None):
        """`heard`: what the model made of the message, "" for nothing, None when it was not asked."""
        if self._may_take_back(session, conv, parsed):
            self._take_back(session, conv)
        if conv.state == "escalated":
            newest = select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.desc()).limit(1)
            self.alerts.customer_wrote(session, conv, session.scalars(newest).one())
            return self._with_team(session, conv, ndr, parsed)
        done_by_desk = conv.state == "closed" and conv.escalation_reason == CLOSED_BY_DESK
        if conv.state == "resolved" and conv.workflow in ("address", "prepaid") and self._goes_on(session, conv, ndr, parsed):
            conv.workflow, conv.state, conv.draft, conv.unclear_count = "reattempt", "collecting", {}, 0
        if done_by_desk or (conv.state == "resolved" and conv.workflow != "reattempt"):
            if not self._new_request(parsed):
                topic = questions.topic(parsed)
                if topic == "thanks":
                    return "welcome", {}, None
                if parsed.no and not done_by_desk:
                    if conv.workflow not in ("address", "prepaid"):  # "no" to a return that is on its way
                        self._escalate(session, conv, "wrote_again")
                        return "handoff", {}, None
                    conv.draft = {}  # "which day suits you?" was answered: none for now
                    return "no_problem", {"then": [("anything_else", {})]}, None
                done = None if done_by_desk else session.scalars(
                    select(Action)
                    .where(Action.conversation_id == conv.id, Action.kind != "opt_out", Action.status.in_(("acknowledged", "verified")))
                    .order_by(Action.created_at.desc())
                    .limit(1)
                ).first()
                if done is None or done.kind == "reattempt":
                    greet = topic == "greeting" and not self._just_greeted(session, conv)
                    return "anything_else", {"lead": [("hello", {})]} if greet else {}, None
                again = {"action_id": done.id, "then": self._ask_time_next(conv)}
                return "done_" + done.kind, again, None  # said again, on the same evidence
            self._escalate(session, conv, "wrote_again")
            return "handoff", {}, None
        if conv.state == "closed":  # Relay ended the chat after abuse. A calmer message opens it again.
            if intents.intent(parsed) == "close_politely":
                return "close_politely", {}, None
            audit.record(session, self.clock, kind="conversation.taken_back", reason="closed", **self._ctx(conv))
            conv.state, conv.draft, conv.unclear_count = "collecting", {}, 0
        if conv.workflow != "reattempt" and conv.state == "booking":
            return "processing", {}, None
        if conv.state in ("resolved", "booking"):
            if heard is None and conv.state == "resolved" and self._nothing_read(parsed):
                self._let_model_read(ndr, text)
            return self._after_booking(session, conv, parse(heard, ist_now(self.clock), "en") if heard else parsed)
        intent = intents.intent(parsed)
        if intent == "handoff" and ndr.courier_enc and intents.wants_courier_number(parsed):
            intent = None  # the name and number are in the chat
        named_time = parsed.has_fields or parsed.slot_any or parsed.day_any or (parsed.other_time and not parsed.past_day)
        wanted = intent == "recognised"  # "my order, where is it?" also says that the order is theirs
        agreed = conv.state == "awaiting_confirmation" and consent.agrees(parsed, conv.workflow or "reattempt")
        topic = None if (intent and not wanted) or named_time or agreed else self._topic(conv, parsed, text)
        # A "no" answers an offer. In a longer message before one, it is part of something else.
        refused = parsed.no and (
            conv.state == "awaiting_confirmation" or (conv.workflow or "reattempt") != "reattempt" or len(parsed.message.words) <= 3
        )
        if not (intent or named_time or parsed.yes or refused) and topic in (None, "other") and conv.workflow != "address":
            if heard is None:
                self._let_model_read(ndr, text)
            if heard:
                return self._route(session, conv, ndr, parse(heard, ist_now(self.clock), "en"), heard, "")
        if topic and not wanted:
            return self._answer(session, conv, ndr, topic, parsed.message.has("nobody_came"))
        if (
            conv.state == "awaiting_confirmation"
            and parsed.yes
            and not (parsed.has_fields or parsed.other_time or parsed.changes or any(c.isdigit() for c in text))
            and intent in (None, FLOW_INTENT.get(conv.workflow or "reattempt"))
            and not agreed
            and not self._corrects_address(conv, parsed)
        ):
            return self._not_yet(session, conv, parsed)
        if intent == "recognised":
            flow = conv.workflow or "reattempt"
            if flow in ("refusal", "rto"):
                # The order is wanted after all: drop any pending return, offer delivery.
                if conv.state == "awaiting_confirmation":
                    self._clear_proposal(session, conv, reason="order_recognised")
                conv.workflow, conv.state, conv.draft = "reattempt", "collecting", {}
                if not parsed.has_fields and not topic:
                    return "ask_both", {}, None
            elif conv.state != "awaiting_confirmation" and not parsed.has_fields and not topic:
                # "don't cancel my order": the parcel is wanted, so ask for what is missing
                if flow == "address" and not any(c.isdigit() for c in text):
                    return "address", {}, None
                if flow == "reattempt":
                    return self._open_question(session, conv)
            if topic:
                return self._answer(session, conv, ndr, topic, parsed.message.has("nobody_came"))
            intent = None
        if intent in ("close_politely", "no_promise", "redirect", "handoff"):
            if conv.state == "awaiting_confirmation":
                self._clear_proposal(session, conv, reason="topic_changed")
                conv.state = "collecting"
                conv.draft = {}
            if intent == "close_politely":
                conv.state = "closed"
            if intent == "handoff":
                return self._hand_over(session, conv, parsed)
            return intent, {}, None
        flow = conv.workflow or "reattempt"
        if (
            flow == "address"
            and not parsed.yes
            and not any(x.isdigit() for x in text)
            and not intent
            and parsed.has_fields
        ):
            if WORKFLOWS.get(ndr.reason_code) == "address" or self._address_begun(conv):
                return "address", {}, None
            flow = "reattempt"  # "to my office", then "tomorrow afternoon at home then"
            conv.workflow, conv.state, conv.draft = flow, "collecting", {}
        if flow == "address" and intent != "rto":
            return self._address(session, conv, ndr, parsed, text)
        if intent == "address" and flow != "address":
            if "address" in self._live_kinds(session, conv):  # corrected once already
                self._escalate(session, conv, "wrote_again")
                return "handoff", {}, None
            conv.workflow, conv.state, conv.draft = "address", "collecting", {}
            self._clear_proposal(session, conv, reason="address_change")
            return self._address(session, conv, ndr, parsed, text)
        if parsed.has_fields and intent != "rto":
            if flow != "reattempt":
                conv.workflow, conv.state, conv.draft = "reattempt", "collecting", {}
            return self._answer_too(session, conv, ndr, questions.topic(parsed), self._decide(session, conv, ndr, parsed))
        if intent == "prepaid" and flow != "prepaid":
            if "prepaid" in self._live_kinds(session, conv):  # the link is on its way: say so, once
                return self._answer(session, conv, ndr, "amount")
            # A new payment request always needs its own explicit confirmation.
            flow, conv.state = "prepaid", "collecting"
        if intent == "rto" or flow in ("prepaid", "refusal", "rto"):
            kind = "rto" if intent == "rto" or flow in ("refusal", "rto") else "prepaid"
            if conv.state == "awaiting_confirmation" and conv.workflow == kind:
                asked = last_said(session, conv.id) in YES_OR_NO
                if asked and not parsed.has_fields and not parsed.other_time and consent.agrees(parsed, kind):
                    payload = (
                        {"mode": "prepaid"} if kind == "prepaid" else {"reason": "Customer confirmed refusal"}
                    )
                    return self._enqueue(session, conv, ndr, kind, payload)
                if parsed.no and not intent:
                    conv.state, conv.workflow = "collecting", "reattempt"
                    return "unsent", {}, None
                return "confirm_" + kind, {}, None
            if not intent and not (kind == "prepaid" and parsed.yes and not parsed.no):
                conv.unclear_count += 1
                if conv.unclear_count >= MAX_UNCLEAR:
                    self._escalate(session, conv, "not_understood")
                    return "handoff", {}, None
                return ("refusal" if kind == "rto" else "prepaid"), {}, None
            self._clear_proposal(session, conv, reason="new_resolution")
            conv.workflow, conv.draft = kind, {}
            return self._offer(session, conv, kind)
        return self._decide(session, conv, ndr, parsed)

    @staticmethod
    def _live_kinds(session: Session, conv: Conversation) -> set[str]:
        """The changes that are made, or still on their way to the TMS."""
        return set(session.scalars(select(Action.kind).where(Action.ndr_pk == conv.ndr_pk, Action.status.in_(LIVE_ACTION_STATUSES))))

    def _goes_on(self, session: Session, conv: Conversation, ndr: Ndr, parsed: Parsed) -> bool:
        """The address or the payment is settled, but the parcel has no delivery
        date. The customer can still choose one, or make the other change. A
        second correction, a complaint or a finished parcel is for a person."""
        made = self._live_kinds(session, conv)
        if made & {"reattempt", "rto"}:
            return False
        intent = intents.intent(parsed)
        if intent in ("address", "prepaid", "rto"):
            return intent not in made and self._brand_allows(session, conv, ndr, intent)
        waits = questions.topic(parsed) in (("time", "where") if conv.workflow == "address" else ("time",))
        waits = waits or intent == "recognised"  # "I want my delivery"
        soon = any(mention.label == "now" for mention in parsed.message.mentions)
        names_time = parsed.has_fields or parsed.slot_any or parsed.day_any or parsed.other_time or soon
        return intent in (None, "recognised") and (names_time or waits) and self._brand_allows(session, conv, ndr, "reattempt")

    @staticmethod
    def _ask_time_next(conv: Conversation) -> tuple[tuple[str, dict[str, Any]], ...]:
        """What follows "your address has been updated": nothing, or which day suits them."""
        return (("ask_both", {}),) if (conv.draft or {}).get("time_next") else ()

    def _may_take_back(self, session: Session, conv: Conversation, p: Parsed) -> bool:
        """Whether Relay goes on with a case that waits for the team. It does when
        nobody asked for a person: someone who did not reply has now written, or
        someone Relay did not understand says that they want the parcel, or when."""
        if conv.state != "escalated" or conv.human_takeover or not self._relay_can_book(conv):
            return False
        if conv.escalation_reason != "no_reply":
            wants = p.date or p.slot or p.day_any or p.slot_any or intents.intent(p) == "recognised"
            if not wants or session.scalar(select(Action.id).where(Action.ndr_pk == conv.ndr_pk).limit(1)):
                return False
        return not self._person_spoke_last(session, conv) and not presence.view(session, self.clock, conv.id, "desk")["typing"]

    @staticmethod
    def _relay_can_book(conv: Conversation) -> bool:
        reason = conv.escalation_reason or ""
        return reason in NOBODY_ASKED or reason.startswith("unsupported_language")

    @staticmethod
    def _person_spoke_last(session: Session, conv: Conversation) -> bool:
        last = select(Message.actor).where(Message.conversation_id == conv.id, Message.actor != "customer")
        return session.scalar(last.order_by(Message.id.desc()).limit(1)) == "agent"

    def _take_back(self, session: Session, conv: Conversation) -> None:
        """Relay has the case again. Someone who only came back late finds the
        question that was open: their yes still answers it."""
        audit.record(session, self.clock, kind="conversation.taken_back", reason=conv.escalation_reason, **self._ctx(conv))
        draft = dict(conv.draft or {})
        was = draft.pop("was", None)
        if conv.escalation_reason != "no_reply" or was not in ACTIVE_STATES:
            self._resume(session, conv)
            return
        conv.state, conv.draft = was, draft
        conv.escalation_reason, conv.unclear_count = None, 0

    def _with_team(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed):
        """The team has the case. The customer hears that the message arrived, and
        what Relay can tell from the shipment itself. Once a person has answered,
        that person goes on."""
        if self._person_spoke_last(session, conv):
            return None, {}, None
        topic, values = questions.topic(p), {}
        booked = session.scalars(
            select(Action).where(
                Action.ndr_pk == ndr.id, Action.kind == "reattempt", Action.status.in_(("acknowledged", "verified"))
            )
        ).first()
        if booked and topic in ("time", "where"):
            when = {"date": date.fromisoformat(booked.payload["date"]), "slot": booked.payload["slot"]}
            values["lead"] = [("already_booked", when)]
        elif topic in questions.KNOWN and not (topic == "greeting" and self._just_greeted(session, conv)):
            answer = self._reply_to(session, conv, ndr, topic)
            values = {"first": answer} if answer[0] == "courier_known" else {"lead": [answer]}
        can_book = self._relay_can_book(conv) and not self._live_kinds(session, conv) and self._brand_allows(session, conv, ndr, "reattempt")
        return "with_team_day" if can_book else "with_team", values, None

    def _let_model_read(self, ndr: Ndr, text: str) -> None:
        """Stops this turn to ask the model, when it may see the message."""
        if self.settings.model_mode != "sarvam" or not self.settings.sarvam_api_key:
            return
        private = list(_values(self.vault.decrypt_json(ndr.pii_enc))) if ndr.pii_enc else []
        if model.shareable(text, private):
            raise _AskModel(text, private)

    @staticmethod
    def _nothing_read(p: Parsed) -> bool:
        """The rules found nothing in a message that came after the booking."""
        said = (p.yes, p.no, p.has_fields, p.date_negated, p.slot_unavailable, p.past_day, p.changes, p.message.has("sooner_later"))
        return not any(said) and intents.intent(p) is None and questions.topic(p) in (None, "other")

    def _ask_model(self, conversation_id: str, ask: _AskModel) -> str:
        """One of the fixed sentences of model.py, or "" without an answer."""
        with self.sf.begin() as session:
            session.execute(select(func.pg_advisory_xact_lock(MODEL_LOCK)))
            conv = session.get(Conversation, conversation_id)
            if conv is None or not self._model_is_free(session, conv):
                return ""
            ctx = self._ctx(conv)
            audit.record(session, self.clock, kind="model.asked", **ctx)
        reading = model.read(self.settings, ask.text, ask.private, transport=self.model_transport)
        with self.sf.begin() as session:
            audit.record(
                session, self.clock, kind="model.read", understood=reading.says, tokens=reading.tokens,
                problem=reading.problem, ms=reading.ms, **ctx,
            )
        return reading.says or ""

    def _model_is_free(self, session: Session, conv: Conversation) -> bool:
        """Within today's limits, and not resting after an outage."""
        today = select(func.count()).select_from(Event).where(
            Event.kind == "model.asked", Event.created_at > self.clock.now() - timedelta(hours=24)
        )
        limit = self.settings.model_daily_limit
        if session.scalar(today.where(Event.conversation_id == conv.id)) >= MODEL_READS_PER_CHAT:
            return False
        if conv.channel == "demo":  # open to anyone, so it gets a small part
            limit //= 4
            today = today.join(Conversation, Event.conversation_id == Conversation.id).where(Conversation.channel == "demo")
        return session.scalar(today) < limit and not model_rests(session, self.clock.now())

    @staticmethod
    def _topic(conv: Conversation, parsed: Parsed, text: str) -> str | None:
        """What an ordinary question or greeting is about, unless the message
        answers Relay: "yes, thanks" confirms, "behind temple where bus stops"
        is part of an address."""
        topic = questions.topic(parsed)
        told = topic in (*questions.REMARKS, "note") and conv.workflow != "address"
        if topic is None or (any(c.isdigit() for c in text) and not told):  # "I leave for work at 9" is told, not asked
            return None
        asked = questions.asks(parsed.message)
        if topic in questions.SMALL_TALK:
            answers = parsed.no or (parsed.yes and conv.state == "awaiting_confirmation")
            return None if answers else topic  # "ok thanks" with nothing to agree to is thanks
        if topic in questions.REMARKS:
            return None if conv.state == "awaiting_confirmation" and (parsed.yes or parsed.no) else topic
        if topic == "note":  # "yes, and leave it with security" is a yes
            agreed = parsed.yes and conv.state == "awaiting_confirmation" and questions.agrees_first(parsed.message)
            return None if agreed else topic
        if conv.workflow == "address" and not asked and (topic == "other" or len(text.split()) > 4):
            return None
        if topic == "other":  # nothing Relay can answer; a yes or no in it still counts
            return topic if asked and not (parsed.yes or parsed.no) else None
        return topic

    def _answer(self, session: Session, conv: Conversation, ndr: Ndr, topic: str, disputed: bool = False):
        """Answer from the shipment's own facts, then repeat the open question,
        so that a yes or a day still fits. Asked twice, a person answers."""
        draft = dict(conv.draft or {})
        told = list(draft.get("told", ()))
        if disputed and topic in told and "disputed" not in told:
            # "nobody called me", then "I was home all day": the reason was given, nothing was asked
            conv.draft = {**draft, "told": [*told, "disputed"]}
            key, values, _ = self._open_question(session, conv)
            return key, {**values, "lead": [("sorry", {})]}, None
        if topic in told or (topic in ("other", "confused", "unhappy") and conv.unclear_count + 1 >= MAX_UNCLEAR):
            self._escalate(session, conv, "asked_again" if topic in told else "not_understood")
            return "handoff", {}, None
        if topic == "days" and (conv.workflow or "reattempt") == "reattempt":
            return "ask_both", {}, None
        if topic in ("other", "confused", "unhappy"):
            conv.unclear_count += 1
        elif topic not in (*questions.SMALL_TALK, *questions.REMARKS, "note"):
            conv.draft = {**draft, "told": [*told, topic]}
        if disputed:  # the desk sees that the customer contradicts the courier
            audit.record(session, self.clock, kind="attempt.disputed", **self._ctx(conv))
        if topic == "confused":  # said once more, in full
            waiting = conv.state == "awaiting_confirmation" or (conv.workflow or "reattempt") != "reattempt"
            return self._open_question(session, conv) if waiting else ("ask_both", {}, None)
        key, values, _ = self._open_question(session, conv)
        if topic == "greeting" and self._just_greeted(session, conv):
            return key, values, None
        lead = self._reply_to(session, conv, ndr, topic)
        if lead[0] == "courier_known":  # names a person: a message of its own
            return key, {**values, "first": lead}, None
        return key, {**values, "lead": [lead]}, None

    def _just_greeted(self, session: Session, conv: Conversation) -> bool:
        """Relay introduced itself in its last message: a second "Hi" needs no second introduction."""
        last = select(Message.text).where(Message.conversation_id == conv.id, Message.actor == "bot")
        said = session.scalar(last.order_by(Message.id.desc()).limit(1))
        return bool(said) and said.startswith(templates.render("hello", conv.language, ist_now(self.clock)))

    def _answer_too(self, session: Session, conv: Conversation, ndr: Ndr, topic: str | None, decided: tuple):
        """"tomorrow evening, how much is it?": the day is taken up as always, and
        the question is answered in front of that reply, once."""
        key, values, action_id = decided
        draft = dict(conv.draft or {})
        told = list(draft.get("told", ()))
        open_still = key and not action_id and conv.state in ("opened", "collecting", "awaiting_confirmation")
        if topic not in questions.WITH_A_DAY or topic in told or not open_still or "lead" in values:
            return decided
        if topic != "note":
            conv.draft = {**draft, "told": [*told, topic]}
        lead = self._reply_to(session, conv, ndr, topic)
        extra = {"first": lead} if lead[0] == "courier_known" else {"lead": [lead]}
        return key, {**values, **extra}, None

    def _reply_to(self, session: Session, conv: Conversation, ndr: Ndr, topic: str) -> tuple[str, dict[str, Any]]:
        if topic == "amount" and session.scalar(
            select(Action.id).where(
                Action.ndr_pk == ndr.id, Action.kind == "prepaid", Action.status.in_(("acknowledged", "verified"))
            )
        ):
            return "done_prepaid", {}
        return questions.answer(topic, ndr, self.courier_message(conv, ndr))

    def courier_message(self, conv: Conversation, ndr: Ndr) -> dict[str, str] | None:
        """Who brings the parcel, in the customer's language. The number is on the
        page, never in a message: messages also go out as notifications."""
        if not ndr.courier_enc:
            return None
        courier, now = self.vault.decrypt_json(ndr.courier_enc), ist_now(self.clock)
        text = templates.render("courier_known", conv.language, now, name=courier["name"])
        return {"text": f"{text} {templates.render('courier_call', conv.language, now)}" if courier.get("phone") else text}

    def _open_question(self, session: Session, conv: Conversation) -> tuple[str, dict[str, Any], None]:
        """What Relay is waiting for, asked again in few words."""
        flow = conv.workflow or "reattempt"
        waiting = conv.state == "awaiting_confirmation"
        if flow == "reattempt":
            if waiting:
                return "reconfirm", {"date": conv.proposal_date, "slot": conv.proposal_slot}, None
            draft = conv.draft or {}
            return self._ask(session, conv) if "date" in draft or "slot" in draft else ("when", {}, None)
        if waiting:
            if flow == "address":
                return "confirm_address", {"summary": self._summary(self.vault.decrypt_json(conv.draft["sealed"]))}, None
            return "confirm_" + ("prepaid" if flow == "prepaid" else "rto"), {}, None
        asked = last_said(session, conv.id)
        return asked if asked in FLOW_QUESTIONS[flow] else FLOW_QUESTIONS[flow][0], {}, None

    @staticmethod
    def _summary(fields: dict[str, Any]) -> str:
        return ", ".join(fields[k] for k in ("line1", "landmark", "city", "pincode"))

    @staticmethod
    def _new_request(parsed: Parsed) -> bool:
        """After a case is finished: "thanks" needs nobody, a request or a question does."""
        asks = intents.intent(parsed) in ("handoff", "address", "prepaid", "rto") or questions.asks(parsed.message)
        topic = questions.topic(parsed)
        told = topic is None and not parsed.yes and len(parsed.message.words) >= 3  # "link nahi aaya"
        return asks or told or parsed.has_fields or topic not in (None, "note", *questions.SMALL_TALK)

    @staticmethod
    def _corrects_address(conv: Conversation, parsed: Parsed) -> bool:
        """"yes, near the temple": part of an address, not doubt about it."""
        return conv.workflow == "address" and any(
            parsed.message.has(name) for name in ("place_near", "place_beside", "place_words", "place_house")
        )

    def _not_yet(self, session: Session, conv: Conversation, parsed: Parsed):
        """A yes with something else beside it: nothing is written, and Relay asks
        for a plain yes. Someone who needs time gets it, the rest reach a person in the end."""
        if not (intents.conditional(parsed) or parsed.message.has("pause_request")):
            conv.unclear_count += 1
            if conv.unclear_count >= MAX_UNCLEAR:
                self._escalate(session, conv, "not_understood")
                return "handoff", {}, None
        return self._open_question(session, conv)

    def _offer(self, session, conv, kind, **kwargs):
        if not self._permitted(session, conv, session.get(Ndr, conv.ndr_pk), kind):
            return "handoff", {}, None
        conv.state = "awaiting_confirmation"
        conv.proposal_version += 1
        audit.record(
            session,
            self.clock,
            kind="proposal.created",
            action=kind,
            version=conv.proposal_version,
            **self._ctx(conv),
        )
        return "confirm_" + kind, kwargs, None

    def _address(self, session, conv, ndr, parsed, text):
        from relay.integrations.tms.client import TmsError

        if not self._permitted(session, conv, ndr, "address"):
            return "handoff", {}, None
        fields = self.vault.decrypt_json(conv.draft["sealed"]) if "sealed" in conv.draft else {}
        confirming = conv.state == "awaiting_confirmation"
        if (
            confirming
            and consent.agrees(parsed, "address")
            and not any(c.isdigit() for c in text)
            and not parsed.has_fields
            and not parsed.other_time
        ):
            if last_said(session, conv.id) in YES_OR_NO:
                return self._enqueue(session, conv, ndr, "address", conv.draft)
            return self._offer_address(session, conv, fields)
        conv.state = "collecting"
        if confirming and parsed.no and len(text.split()) == 1:
            conv.draft = {}
            return "address", {}, None
        original = self.vault.decrypt_json(ndr.pii_enc) if ndr.pii_enc else {}
        city = (original.get("address") or {}).get("city")
        known, (fields, missing) = fields, address_fields(text, fields, city)
        conv.draft = {"sealed": self.vault.encrypt_json(fields)}
        if missing:
            conv.unclear_count = conv.unclear_count + 1 if fields == (known or {"city": city}) else 0
            if conv.unclear_count > MAX_UNCLEAR:  # asked often enough
                self._escalate(session, conv, "not_understood")
                return "handoff", {}, None
            return missing, {}, None
        try:
            with self.tms_for_tenant(session.get(Tenant, conv.tenant_id)) as client:
                result = client.check_pincode(fields["pincode"])
            if not isinstance(result, dict) or "serviceable" not in result:
                return "pin_wait", {}, None
            if result.get("valid", True) is not True or result["serviceable"] is not True:
                fields.pop("pincode")
                conv.draft = {"sealed": self.vault.encrypt_json(fields)}
                return "pin", {}, None
        except (TmsError, TenantKeyExpired, ValueError):
            return "pin_wait", {}, None
        return self._offer_address(session, conv, fields)

    def _address_begun(self, conv: Conversation) -> bool:
        fields = self.vault.decrypt_json(conv.draft["sealed"]) if "sealed" in (conv.draft or {}) else {}
        return bool(fields.get("line1") or fields.get("pincode"))

    def _offer_address(self, session, conv, fields):
        return self._offer(session, conv, "address", summary=self._summary(fields))

    def brand_policy(self, session: Session, tenant_id: str, brand: str | None) -> BrandSetting | None:
        """The brand's own row for this tenant, else its platform-wide row (set
        from the desk), else None: built-in behaviour."""
        if not brand:
            return None
        rows = session.scalars(
            select(BrandSetting).where(
                BrandSetting.brand == brand,
                # A demo starts from built-in defaults, never an operator's private configuration.
                or_(
                    BrandSetting.tenant_id == tenant_id,
                    and_(
                        BrandSetting.tenant_id.is_(None),
                        ~select(Tenant.id).where(Tenant.id == tenant_id, Tenant.practice_tag.is_not(None)).exists(),
                    ),
                ),
            )
        ).all()
        return next((r for r in rows if r.tenant_id == tenant_id), rows[0] if rows else None)

    def _reminder_due(self, policy: BrandSetting | None, now: datetime) -> datetime:
        minutes = policy.reminder_minutes if policy else self.settings.reminder_after_minutes
        return outside_quiet_hours(now + timedelta(minutes=minutes), policy)

    @staticmethod
    def _policy_allows(policy: BrandSetting | None, language: str, kind: str) -> bool:
        return policy is None or (
            kind in policy.actions_enabled and (not policy.languages or language in policy.languages)
        )

    def _brand_allows(self, session: Session, conv: Conversation, ndr: Ndr, kind: str) -> bool:
        return self._policy_allows(self.brand_policy(session, conv.tenant_id, ndr.brand), conv.language, kind)

    def _permitted(self, session, conv, ndr, kind):
        """Asked before a change is offered, and again before it is stored: the
        settings may change while the customer is typing."""
        allowed = self._brand_allows(session, conv, ndr, kind)
        if not allowed:
            self._escalate(session, conv, "brand_policy")
        return allowed

    def _enqueue(self, session, conv, ndr, kind, payload):
        if not self._permitted(session, conv, ndr, kind):
            return "handoff", {}, None
        now = self.clock.now()
        action = Action(
            id=uuid.uuid4(),
            tenant_id=conv.tenant_id,
            conversation_id=conv.id,
            ndr_pk=ndr.id,
            awb=ndr.awb,
            kind=kind,
            proposal_version=conv.proposal_version,
            idempotency_key=uuid.uuid4(),
            payload=payload,
            status="pending",
            attempt_count=0,
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(action)
        conv.state = "booking"
        for event in ("proposal.confirmed", "action.requested"):
            audit.record(
                session,
                self.clock,
                kind=event,
                action_id=action.id,
                action=kind,
                version=conv.proposal_version,
                **self._ctx(conv),
            )
        return None, {}, action.id

    def _ask(self, session: Session, conv: Conversation) -> tuple[str, dict[str, Any], None]:
        """The question for what the draft still misses. It names only what can
        be booked now; with one slot left on that day, it offers that slot."""
        draft = conv.draft or {}
        if "date" in draft:
            day = date.fromisoformat(draft["date"])
            free = open_slots(day, ist_now(self.clock))
            wanted = [s for s in free if s not in draft.get("without", ())] or list(free)
            if len(wanted) == 1:
                key = "only_slot" if len(free) == 1 else "propose"
                return self._propose(session, conv, day, wanted[0], key)
            return "ask_slot", {"date": day, "open": wanted}, None
        return ("ask_date", {"slot": draft["slot"]}, None) if "slot" in draft else ("ask_both", {}, None)

    def _instead(self, session: Session, conv: Conversation, day: date, gone: str):
        """The slot has started today. Offer the one still open; when they ask
        for the same slot again, or none is left, offer it on the next day."""
        now = ist_now(self.clock)
        free = open_slots(day, now)
        insists = (conv.draft or {}).get("gone") == gone
        conv.draft = {"date": day.isoformat(), "gone": gone}
        conv.state = "collecting"
        if free and not insists:
            if len(free) == 1:
                return self._propose(session, conv, day, free[0], "instead", gone=gone)
            return "slot_passed", {"slot": gone, "slots": list(free)}, None
        later = next(d for d in eligible_dates(day, now, gone) if d > day)
        return self._propose(session, conv, later, gone, "instead", gone=gone)

    def _decide(
        self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed
    ) -> tuple[str | None, dict[str, Any], uuid.UUID | None]:
        now = ist_now(self.clock)
        today = now.date()
        state = conv.state
        if state not in ("opened", "collecting", "awaiting_confirmation"):
            return None, {}, None

        draft = dict(conv.draft or {})
        # A day or slot the customer rules out is dropped, also when it was their own.
        ruled_out = [v.isoformat() if isinstance(v, date) else v for v in p.excludes]
        for name in ("date", "slot"):
            if draft.get(name) in ruled_out:
                del draft[name]
        not_on = sorted({*draft.pop("not_on", ()), *(d for d in ruled_out if d not in SLOTS)} - {p.date and p.date.isoformat()})
        if not_on:
            draft["not_on"] = not_on  # "I'm away from tomorrow": not offered again
        without = sorted({*draft.pop("without", ()), *(s for s in ruled_out if s in SLOTS)} - {p.slot})
        if without:
            draft["without"] = without  # "any time except the morning"
        if p.date_ambiguous:
            # "kal" just after midnight: the coming day or the day after?
            readings = [d for d in (today, today + timedelta(days=1)) if check_booking(d, None, now) is None]
            if p.slot:
                draft["slot"] = p.slot
            if len(readings) != 1:  # another day is wanted, so the open proposal is off
                draft.pop("date", None)
                if state == "awaiting_confirmation":
                    self._clear_proposal(session, conv, reason="customer_requested_other_day")
                conv.state = "collecting"
            conv.draft = draft
            if len(readings) == 2:
                return "clarify_kal", {"today": readings[0], "tomorrow": readings[1]}, None
            if len(readings) == 1:
                # Only one reading is bookable (the other is a Sunday). Treat it as the
                # date; the proposal shows the absolute date and still needs a "yes".
                p.date, p.date_kind = readings[0], "relative"
            else:
                return "sunday", {}, None

        if self._agrees(session, conv, p):
            return self._confirm(session, conv, ndr, now)
        issue = "past" if p.past_day else None
        if p.date is not None:
            issue = check_booking(p.date, None, now)
            if issue:
                draft.pop("date", None)
            else:
                draft["date"] = p.date.isoformat()
        if p.day_any and p.date is None and "date" not in draft:
            # "any day", "whenever you can": offer the first day still open
            p.date = eligible_dates(today, now, p.slot or draft.get("slot"), not_on)[0]
            draft["date"] = p.date.isoformat()
        if "gone" in draft and draft.get("date") != today.isoformat() and p.date and not (p.slot or p.slot_any):
            draft["slot"] = draft.pop("gone")  # "today's afternoon is closed" - "then tomorrow"
        any_slot = p.slot_any and (p.date is not None or state != "awaiting_confirmation")
        if p.slot:
            draft["slot"] = p.slot
            draft.pop("any", None)
        elif any_slot:
            draft["any"] = True
        elif p.slot_unavailable or p.hour_ambiguous:
            draft.pop("slot", None)  # "tomorrow night": an earlier choice no longer holds
            draft.pop("any", None)
        if draft.get("any"):
            # "any time": offer the earliest slot still open; it needs a "yes" like any other
            day = date.fromisoformat(draft["date"]) if "date" in draft else None
            free = open_slots(day, now) if day else SLOTS
            draft["slot"] = next((s for s in free if s not in without), free[0])
        changed = (p.date is not None and issue is None) or p.slot is not None or any_slot
        conv.draft = draft

        if issue:
            if state == "awaiting_confirmation":
                self._clear_proposal(session, conv, reason=f"customer_requested_{issue}")
            conv.state = "collecting"
            return issue, {}, None

        if state == "awaiting_confirmation" and not changed:
            if p.no or p.changes or {conv.proposal_date, conv.proposal_slot} & set(p.excludes):
                self._clear_proposal(session, conv, reason="customer_declined")
                conv.draft = {"not_on": not_on} if not_on else {}
                conv.state = "collecting"
                return "declined", {}, None
            if p.slot_unavailable or p.hour_ambiguous:
                self._clear_proposal(session, conv, reason="customer_requested_slot_unavailable")
                conv.state = "collecting"
                return "slot_unavailable", {}, None
            return self._unclear(session, conv, None)

        if changed:
            if "date" in draft and "slot" in draft:
                day = date.fromisoformat(draft["date"])
                if check_booking(day, draft["slot"], now) == "slot_passed":
                    # e.g. "aaj subah" at 11:00: keep the day, offer a slot still open
                    if state == "awaiting_confirmation":
                        self._clear_proposal(session, conv, reason="customer_requested_slot_passed")
                    return self._instead(session, conv, day, draft["slot"])
                return self._propose(session, conv, day, draft["slot"])
            if state == "awaiting_confirmation":  # "not saturday, but evening is fine"
                self._clear_proposal(session, conv, reason="customer_declined")
            conv.state = "collecting"
            if "date" in draft and p.slot_unavailable:
                return "slot_unavailable", {}, None
            return self._ask(session, conv)

        if p.slot_unavailable or p.hour_ambiguous:
            if "date" in draft and not p.slot_unavailable:
                return self._ask(session, conv)
            return "slot_unavailable", {}, None
        if p.date_negated or p.no:
            conv.state = "collecting"
            left = {d.isoformat() for d in eligible_dates(today, now)} - set(not_on)
            return "ask_both" if left else "too_far", {}, None
        if p.yes:  # "yes" with nothing proposed yet: ask for what is missing
            return self._unclear(session, conv, None)
        return self._unclear(session, conv, "unclear")

    def _hand_over(self, session: Session, conv: Conversation, p: Parsed):
        """To a person, because the customer asked for one or has a complaint."""
        complaint = p.message.has("complaint")
        self._escalate(session, conv, "complaint" if complaint else "requested_agent")
        return "handoff", {"lead": [("sorry", {})]} if complaint else {}, None

    def _after_booking(self, session: Session, conv: Conversation, p: Parsed):
        """The delivery is booked, or being booked. "Thanks" and "when will it
        come?" get the booking; a person handles everything else they ask for,
        because the TMS may book a second attempt when a change is sent."""
        booked = {"date": conv.proposal_date, "slot": conv.proposal_slot}
        intent = intents.intent(p)
        if intent == "handoff":
            return self._hand_over(session, conv, p)
        if intent == "no_promise":
            return "no_promise", {}, None
        if conv.state == "booking":
            return "still_confirming", booked, None
        other_time = p.date not in (None, conv.proposal_date) or p.slot not in (None, conv.proposal_slot)
        topic = questions.topic(p)
        if topic == "note" and not (other_time or p.date_negated or p.changes or intent):
            return "noted", {}, None
        if topic == "thanks" and not (other_time or p.no or p.changes):
            return "already_booked", {**booked, "lead": [("welcome", {})]}, None
        ruled_out = p.no or p.date_negated or p.slot_unavailable or p.past_day or p.message.has("sooner_later")
        if other_time or ruled_out or p.changes or intent in ("rto", "address", "prepaid"):
            self._escalate(session, conv, "change_after_booking")
            return "change_after_booking", booked, None
        told = list((conv.draft or {}).get("told", ()))
        if topic in ("about", "amount", "what", "courier", "why"):
            if topic in told:
                self._escalate(session, conv, "asked_again")
                return "handoff", {}, None
            conv.draft = {**(conv.draft or {}), "told": [*told, topic]}
            ndr = session.get(Ndr, conv.ndr_pk)
            assert ndr is not None
            return (*self._reply_to(session, conv, ndr, topic), None)
        if not (p.yes or p.has_fields or topic in questions.SMALL_TALK):
            conv.unclear_count = (conv.unclear_count or 0) + 1
            if conv.unclear_count > 1:  # the booking did not answer them
                self._escalate(session, conv, "wrote_again")
                return "handoff", {}, None
            if topic == "other" and questions.asks(p.message):
                return "already_booked", {**booked, "lead": [("cant_answer", {})]}, None
        return "already_booked", booked, None

    def _agrees(self, session: Session, conv: Conversation, p: Parsed) -> bool:
        """A plain yes to the open proposal. It may repeat the proposed day and
        slot ("yes, tomorrow morning"), but not name another time ("yes, at
        night") or only rule one out ("any day except saturday is fine"), and
        the same message arriving twice is not an answer."""
        if conv.state != "awaiting_confirmation" or not consent.agrees(p, "reattempt"):
            return False
        if last_said(session, conv.id) not in YES_OR_NO:
            return False
        if p.date_ambiguous or p.past_day or p.slot_unavailable or p.hour_ambiguous:
            return False
        if p.date not in (None, conv.proposal_date) or p.slot not in (None, conv.proposal_slot):
            return False
        if p.excludes and not p.has_fields:
            return False
        if not p.has_fields:
            return True
        last = session.scalars(
            select(Message.text)
            .where(Message.conversation_id == conv.id, Message.actor == "customer")
            .order_by(Message.id.desc())
            .limit(2)
        ).all()
        words = [[w for w in normalise(text).split() if w != ","] for text in last]
        return len(words) < 2 or words[0] != words[1]

    def _propose(self, session: Session, conv: Conversation, day: date, slot: str, key: str = "propose", **values: Any):
        if not self._permitted(session, conv, session.get(Ndr, conv.ndr_pk), "reattempt"):
            return "handoff", {}, None  # the team has the day and the slot in the chat
        conv.proposal_version += 1
        conv.proposal_date = day
        conv.proposal_slot = slot
        conv.state = "awaiting_confirmation"
        conv.unclear_count = 0
        audit.record(
            session,
            self.clock,
            kind="proposal.created",
            version=conv.proposal_version,
            date=day.isoformat(),
            slot=slot,
            **self._ctx(conv),
        )
        return key, {**values, "date": day, "slot": slot}, None

    def _confirm(self, session: Session, conv: Conversation, ndr: Ndr, now: datetime):
        ctx = self._ctx(conv)
        day, slot = conv.proposal_date, conv.proposal_slot
        assert day is not None and slot is not None
        issue = check_booking(day, slot, now)
        if issue:
            # e.g. confirmed after IST midnight, or after today's slot started:
            # the proposal is no longer allowed and is never sent
            audit.record(
                session,
                self.clock,
                kind="proposal.invalidated",
                version=conv.proposal_version,
                reason=issue,
                **ctx,
            )
            self._clear_proposal(session, conv, reason=f"revalidation_{issue}")
            conv.state = "collecting"
            if issue == "slot_passed":
                conv.draft = {}
                return self._instead(session, conv, day, slot)
            conv.draft = {"slot": slot}
            return issue, {}, None

        now = self.clock.now()
        if not self._permitted(session, conv, ndr, "reattempt"):
            return "handoff", {}, None
        action_id = uuid.uuid4()
        # The TMS echoes the note into the shipment timeline; the reference lets
        # reconciliation recognise this exact write after a lost response.
        reference = f"RL-{action_id.hex[:12]}"
        payload = {
            "date": day.isoformat(),
            "slot": slot,
            "note": f"Customer confirmed by chat. Ref {reference}",
        }
        action = Action(
            id=action_id,
            tenant_id=conv.tenant_id,
            conversation_id=conv.id,
            ndr_pk=ndr.id,
            awb=ndr.awb,
            kind="reattempt",
            proposal_version=conv.proposal_version,
            idempotency_key=uuid.uuid4(),
            payload=payload,
            status="pending",
            attempt_count=0,
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
        )
        try:
            with session.begin_nested():
                session.add(action)
                session.flush()
        except IntegrityError:
            # A live write already exists for this NDR: never create a second one.
            audit.record(
                session, self.clock, kind="action.duplicate_blocked", version=conv.proposal_version, **ctx
            )
            self._escalate(session, conv, "duplicate_write_blocked")
            return "handoff", {}, None
        audit.record(session, self.clock, kind="proposal.confirmed", version=conv.proposal_version, **ctx)
        audit.record(
            session,
            self.clock,
            kind="action.requested",
            action_id=action.id,
            action="reattempt",
            idempotency_key=str(action.idempotency_key),
            payload={"date": payload["date"], "slot": slot},
            **ctx,
        )
        conv.state = "booking"
        return None, {}, action.id

    def _clear_proposal(self, session: Session, conv: Conversation, reason: str) -> None:
        if conv.proposal_date is not None:
            audit.record(
                session,
                self.clock,
                kind="proposal.withdrawn",
                version=conv.proposal_version,
                reason=reason,
                **self._ctx(conv),
            )
        conv.proposal_date = None
        conv.proposal_slot = None

    def _unclear(self, session: Session, conv: Conversation, lead: str | None):
        """Ask the open question again, with `lead` in front of it."""
        conv.unclear_count += 1
        if conv.unclear_count >= MAX_UNCLEAR:
            self._escalate(session, conv, "not_understood")
            return "handoff", {}, None
        if conv.state == "awaiting_confirmation":
            key, values = "reconfirm", {"date": conv.proposal_date, "slot": conv.proposal_slot}
        else:
            key, values, _ = self._ask(session, conv)
            key = "when" if key == "ask_both" else key
        return key, ({**values, "lead": [(lead, {})]} if lead else values), None

    def _unsupported_language(self, session: Session, conv: Conversation, message: Message, code: str) -> list[str]:
        """A language Relay recognises but does not converse in: a fixed notice in
        that language, and a person takes it (the reason names the language)."""
        audit.record(session, self.clock, kind="language.unsupported", language=code, **self._ctx(conv))
        if conv.state == "escalated" and conv.escalation_reason != "no_reply":
            self.alerts.customer_wrote(session, conv, message)
            if self._person_spoke_last(session, conv):
                return []
        else:
            if conv.proposal_date is not None:
                self._clear_proposal(session, conv, reason="unsupported_language")
            self._escalate(session, conv, f"unsupported_language_{code}")
        return [self._say(session, conv, "unsupported_language", text=templates.unsupported_notice(code))]

    def _escalate(self, session: Session, conv: Conversation, reason: str) -> None:
        if reason == "no_reply":  # they may still answer
            conv.draft = {**(conv.draft or {}), "was": conv.state}
        conv.state = "escalated"
        conv.escalation_reason = reason
        audit.record(session, self.clock, kind="conversation.escalated", reason=reason, **self._ctx(conv))
        self.alerts.needs_person(session, conv)

    def _opt_out(self, session: Session, conv: Conversation, ndr: Ndr) -> uuid.UUID | None:
        """STOP: suppress first, then cancel unsent writes, then record the opt-out in the TMS."""
        ctx = self._ctx(conv)
        now = self.clock.now()
        self.calls.stop(session, conv, "stop")
        if ndr.contact_tag:
            others = session.scalars(
                select(Conversation)
                .join(Ndr, Conversation.ndr_pk == Ndr.id)
                .where(same_contact(ndr, conv.channel), Conversation.id != conv.id)
                .with_for_update(of=Conversation)
            )
            for other in others:
                other.opted_out = True
                other.followup_due_at = None
                self.calls.stop(session, other, "stop")
                if other.state != "resolved":
                    other.state = "opted_out"
                audit.record(
                    session,
                    self.clock,
                    kind="message.suppressed",
                    reason="contact_opt_out",
                    **self._ctx(other),
                )
        conv.opted_out = True
        conv.state = "opted_out"
        audit.record(session, self.clock, kind="conversation.opted_out", **ctx)
        for action in session.scalars(
            select(Action).where(Action.ndr_pk == ndr.id, Action.kind != "opt_out").with_for_update()
        ):
            if action.status == "pending":
                action.status = "cancelled"
                action.settled_at = now
                action.next_attempt_at = None
                audit.record(
                    session,
                    self.clock,
                    kind="action.cancelled",
                    reason="customer_stop",
                    action_id=action.id,
                    **ctx,
                )
            elif action.status in ("in_flight", "uncertain", "acknowledged"):
                audit.record(
                    session,
                    self.clock,
                    kind="stop.write_already_sent",
                    status=action.status,
                    action_id=action.id,
                    **ctx,
                )
        opt = Action(
            tenant_id=conv.tenant_id,
            conversation_id=conv.id,
            ndr_pk=ndr.id,
            awb=ndr.awb,
            kind="opt_out",
            proposal_version=0,
            idempotency_key=uuid.uuid4(),
            payload={},
            status="pending",
            attempt_count=0,
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
        )
        try:
            with session.begin_nested():
                session.add(opt)
                session.flush()
        except IntegrityError:
            return None
        audit.record(
            session,
            self.clock,
            kind="action.requested",
            action_id=opt.id,
            action="opt_out",
            idempotency_key=str(opt.idempotency_key),
            **ctx,
        )
        return opt.id

    # ------------------------------------------------------------------
    # write outcomes (called by the runner inside its transaction)
    # ------------------------------------------------------------------
    def on_action_settled(self, session: Session, action: Action) -> None:
        if action.kind == "opt_out" or action.conversation_id is None:
            return
        conv = session.get(Conversation, action.conversation_id, with_for_update=True)
        if conv is None:
            return
        ctx = self._ctx(conv)
        if action.status in ("acknowledged", "verified"):
            if action.status == "acknowledged" and action.escalated:
                # The TMS returned 2xx but the write never appeared in the
                # timeline: an operator must check it, so the case goes to the desk.
                if not conv.opted_out and conv.state != "escalated":
                    self._escalate(session, conv, "write_not_in_timeline")
            elif not conv.opted_out and (conv.state == "booking" or self._waits_for_write(conv)):
                conv.state = "resolved"
                if action.kind in ("address", "prepaid"):
                    self._beside_a_booking(session, conv)
                audit.record(session, self.clock, kind="conversation.resolved", action_id=action.id, **ctx)
            if not action.customer_notified:
                action.customer_notified = True
                if self._can_message(conv) and action.kind != "reattempt":
                    self._say(session, conv, "done_" + action.kind, action_id=action.id, then=self._ask_time_next(conv))
                elif self._can_message(conv):
                    self._say(
                        session,
                        conv,
                        "booked",
                        action_id=action.id,
                        date=date.fromisoformat(action.payload["date"]),
                        slot=action.payload["slot"],
                    )
        elif action.status == "failed" and (action.last_error or "") == STALE_PREFIX + "opted_out":
            # The TMS says the customer opted out (another channel): that is
            # authoritative. Suppress everything; no failure notice is sent.
            action.customer_notified = True
            if not conv.opted_out:
                conv.opted_out = True
                conv.state = "opted_out"
                conv.followup_due_at = None
                audit.record(session, self.clock, kind="conversation.opted_out", source="tms", **ctx)
        elif action.status == "failed" or action.escalated:
            if action.status == "failed" and (action.last_error or "").startswith(STALE_PREFIX):
                reason = "shipment_state_changed"
            else:
                reason = "write_failed" if action.status == "failed" else "write_unconfirmed"
            if not conv.opted_out and conv.state != "escalated":
                self._escalate(session, conv, reason)
            if not action.customer_notified:
                action.customer_notified = True
                # An operator who sent this sees the refusal and decides what to say.
                by_desk = session.scalar(
                    select(Event.id).where(Event.action_id == action.id, Event.actor == "agent").limit(1)
                )
                if self._can_message(conv) and not by_desk:
                    self._say(
                        session,
                        conv,
                        "failed" if action.status == "failed" else "handoff",
                        action_id=action.id,
                    )

    def _beside_a_booking(self, session: Session, conv: Conversation) -> None:
        """After an address or payment change: go back to the delivery that is
        booked, or ask which day suits the customer when none is."""
        ndr = session.get(Ndr, conv.ndr_pk)
        assert ndr is not None
        booked = session.scalars(
            select(Action).where(Action.ndr_pk == ndr.id, Action.kind == "reattempt", Action.status.in_(LIVE_ACTION_STATUSES))
        ).first()
        if booked:
            conv.workflow = "reattempt"
            conv.proposal_date, conv.proposal_slot = date.fromisoformat(booked.payload["date"]), booked.payload["slot"]
            return
        conv.draft = {"time_next": True} if self._brand_allows(session, conv, ndr, "reattempt") else {}

    @staticmethod
    def _waits_for_write(conv: Conversation) -> bool:
        """With the desk only because of the write. A customer who asked for a
        person still gets one after the TMS confirms."""
        return conv.state == "escalated" and conv.escalation_reason in WRITE_REASONS

    def _pending_notice(self, conversation_id: str, action_id: uuid.UUID) -> None:
        with self.sf.begin() as session:
            conv = session.get(Conversation, conversation_id, with_for_update=True)
            action = session.get(Action, action_id)
            if conv is None or action is None or action.status in SETTLED or action.customer_notified:
                return
            if conv.state == "booking" and self._can_message(conv):
                self._say(
                    session,
                    conv,
                    "pending" if action.kind == "reattempt" else "processing",
                    action_id=action_id,
                )

    # ------------------------------------------------------------------
    # desk actions
    # ------------------------------------------------------------------
    def poll_page(self, key: str, page: int):
        with self.sf.begin() as session:
            tenant = get_or_create_tenant(
                session, self.vault, self.clock, key, self.settings.tenant_key_ttl_hours
            )
            session.expunge(tenant)
        with self.tms_for_tenant(tenant) as client:
            result = client.list_ndrs(page=page)
        for item in result.items:
            if item.get("status", "open") != "open":
                continue
            with self.sf.begin() as session:
                ndr, _ = upsert_ndr(session, self.vault, self.clock, tenant.id, item, source="poll")
                self._create_conversation(session, ndr)
        return result.next_page

    def followups(self, limit: int = 100) -> int:
        """Silence timer: one reminder, then hand the case to the desk."""
        now = self.clock.now()
        with self.sf.begin() as session:
            rows = session.scalars(
                select(Conversation)
                .where(Conversation.followup_due_at <= now)
                .order_by(Conversation.followup_due_at)
                .limit(limit)
                .with_for_update(skip_locked=True)
            ).all()
            for conv in rows:
                conv.followup_due_at = None
                self._handle_silence(session, conv, now, timer=True)
            return len(rows)

    def silence(self, conversation_id: str) -> list[str]:
        """The customer let a turn pass without replying (empty message)."""
        with self.sf.begin() as session:
            conv = session.get(Conversation, conversation_id, with_for_update=True)
            if conv is None:
                raise ConversationNotFound(conversation_id)
            audit.record(session, self.clock, kind="customer.silent", actor="customer", **self._ctx(conv))
            text = self._handle_silence(session, conv, self.clock.now())
            return [text] if text else []

    def _handle_silence(
        self, session: Session, conv: Conversation, now: datetime, *, timer: bool = False
    ) -> str | None:
        """One reminder per conversation, re-checking STOP and takeover first;
        a second silence goes to the desk without another message.

        A timer-driven reminder that falls in the brand's quiet hours waits
        until they end (settings can change after it was scheduled)."""
        if not self._can_message(conv) or conv.state not in ACTIVE_STATES:
            conv.followup_due_at = None
            return None
        if timer and self.calls.open(session, conv.id):
            conv.followup_due_at = now + timedelta(minutes=1)  # they are talking
            return None
        conv.updated_at = now
        if conv.reminder_count:
            conv.followup_due_at = None
            self._escalate(session, conv, "no_reply")
            return None
        if timer:
            ndr = session.get(Ndr, conv.ndr_pk)
            policy = self.brand_policy(session, conv.tenant_id, ndr.brand if ndr else None)
            resume = outside_quiet_hours(now, policy)
            if resume > now:
                conv.followup_due_at = resume
                audit.record(session, self.clock, kind="message.deferred", reason="quiet_hours", **self._ctx(conv))
                return None
            if self.calls.instead_of_reminder(session, conv, policy):
                return None
        if conv.state == "awaiting_confirmation" and conv.proposal_date and conv.proposal_slot:
            text = self._say(session, conv, "reminder_proposal", date=conv.proposal_date, slot=conv.proposal_slot)
        else:
            text = self._say(session, conv, "reminder")
        conv.reminder_count = 1
        conv.followup_due_at = now + timedelta(minutes=self.settings.escalate_after_minutes)
        return text

    def _schedule_followup(self, session: Session, conv: Conversation, ndr: Ndr, now: datetime) -> None:
        """After the bot asks something, arm the silence timer (one reminder, then desk).
        The reminder follows the brand's delay and quiet hours; the hand-off to
        the desk is not a customer message and keeps the platform timer."""
        if conv.state in ACTIVE_STATES and self._can_message(conv):
            if conv.reminder_count:
                conv.followup_due_at = now + timedelta(minutes=self.settings.escalate_after_minutes)
            else:
                conv.followup_due_at = self._reminder_due(self.brand_policy(session, conv.tenant_id, ndr.brand), now)
        else:
            conv.followup_due_at = None

    def _finish_open_writes(self, conversation_id: str) -> list[str]:
        """Serverless hosts have no resident worker: before a new turn, push any
        earlier unconfirmed write of this conversation forward (same key, same
        payload, reconciliation first). Bounded by recovery_deadline_s.

        A write younger than the synchronous deadline, or one under a live
        lease, still belongs to the turn that is running it and is left alone."""
        now = self.clock.now()
        cutoff = now - timedelta(seconds=self.settings.eval_write_deadline_s)
        with self.sf() as session:
            pending = session.scalars(
                select(Action.id)
                .where(
                    Action.conversation_id == conversation_id,
                    Action.status.in_(("pending", "in_flight", "uncertain")),
                    Action.escalated.is_(False),
                    Action.created_at <= cutoff,
                    or_(Action.lease_expires_at.is_(None), Action.lease_expires_at <= now),
                )
                .order_by(Action.created_at)
            ).all()
            if not pending:
                return []
            last_id = session.scalar(
                select(func.max(Message.id)).where(Message.conversation_id == conversation_id)
            ) or 0
        for action_id in pending:
            self.runner.run_until_settled(action_id, self.settings.recovery_deadline_s)
        with self.sf() as session:
            conv = session.get(Conversation, conversation_id)
            if conv is None or not self._can_message(conv):
                return []
            return list(
                session.scalars(
                    select(Message.text)
                    .where(
                        Message.conversation_id == conversation_id,
                        Message.id > last_id,
                        Message.action_id.in_(pending),
                        Message.actor == "bot",
                    )
                    .order_by(Message.id)
                )
            )

    def maintain(self, *, max_actions: int = 20, budget_s: float | None = None) -> dict[str, int]:
        """One maintenance pass: unanswered calls, silence follow-ups (database only), then due
        writes (retries, reconciliation, verification) until `max_actions` or
        the time budget runs out, then due notifications. Safe to run
        concurrently: claims use leases."""
        end = self.clock.now() + timedelta(seconds=budget_s) if budget_s is not None else None
        followups = self.followups()
        self.calls.expire()
        actions = 0
        while actions < max_actions and (end is None or self.clock.now() < end):
            if self.runner.run_once() is None:
                break
            actions += 1
        notices = 0
        while notices < 10 and (end is None or self.clock.now() < end):
            if not self.alerts.deliver(limit=1):
                break
            notices += 1
        return {"actions": actions, "followups": followups, "notices": notices}

    def due_in(self, conversation_id: str) -> float | None:
        """Seconds until this conversation's next notice or unsettled write is due."""
        due = [
            select(func.min(Notice.next_attempt_at)).where(
                Notice.conversation_id == conversation_id, Notice.status == "waiting"
            ),
            select(func.min(Action.next_attempt_at)).where(
                Action.conversation_id == conversation_id, Action.status.in_(("pending", "uncertain"))
            ),
        ]
        with self.sf() as session:
            times = [at for query in due if (at := session.scalar(query))]
        return max(0.0, (min(times) - self.clock.now()).total_seconds()) if times else None

    def set_takeover(self, conversation_id: str, agent: str, active: bool) -> None:
        with self.sf.begin() as session:
            conv = session.get(Conversation, conversation_id, with_for_update=True)
            if conv is None:
                raise ConversationNotFound(conversation_id)
            if active:
                self.calls.stop(session, conv, "takeover")
            conv.human_takeover = active
            conv.followup_due_at = None
            conv.updated_at = self.clock.now()
            if not active and not conv.opted_out:
                self._resume(session, conv)
            audit.record(
                session,
                self.clock,
                kind="conversation.takeover" if active else "conversation.released",
                actor="agent",
                agent=agent,
                **self._ctx(conv),
            )

    def choose_language(self, conversation_id: str, language: str) -> bool:
        """The customer picked a language on the page. Relay says its open question
        once more in it; a person who has the chat only sees the change."""
        with self.sf.begin() as session:
            conv = session.get(Conversation, conversation_id, with_for_update=True)
            if conv is None:
                raise ConversationNotFound(conversation_id)
            if conv.opted_out or conv.language == language:
                return True
            now = self.clock.now()
            lately = select(func.count()).where(
                Event.conversation_id == conv.id, Event.kind == "language.switched", Event.created_at > now - timedelta(minutes=1)
            )
            if session.scalar(lately) >= LANGUAGE_CHANGES_PER_MINUTE:
                return False
            audit.record(
                session, self.clock, kind="language.switched", actor="customer", previous=conv.language, current=language,
                **self._ctx(conv),
            )
            conv.language, conv.updated_at = language, now
            if conv.human_takeover or conv.state not in ("opened", "collecting", "awaiting_confirmation", "resolved"):
                return True
            if conv.state == "resolved":
                key, values = "already_booked", {"date": conv.proposal_date, "slot": conv.proposal_slot}
                if conv.workflow not in (None, "reattempt") or not conv.proposal_date:
                    return True
            else:
                key, values, _ = self._open_question(session, conv)
            self._say(session, conv, key, **values)
            return True

    def _resume(self, session: Session, conv: Conversation) -> None:
        """The desk hands a case back: Relay answers the next message again.
        Nothing is sent now, and an old proposal cannot be confirmed by a later
        "yes". If the customer stays silent the usual timer brings it back."""
        if conv.state == "escalated":
            last = session.scalars(
                select(Action)
                .where(Action.ndr_pk == conv.ndr_pk, Action.kind != "opt_out", Action.status.not_in(("failed", "cancelled")))
                .order_by(Action.created_at.desc())
                .limit(1)
            ).first()
            if last is not None and last.escalated and last.settled_at is None:
                return  # the TMS result is unknown: a person has to settle it first
            conv.escalation_reason = None
            conv.unclear_count = 0
            if last is None:
                self._clear_proposal(session, conv, reason="handed_back")
                conv.draft = {}
                conv.state = "collecting"
            else:
                conv.state = "resolved" if last.status in ("acknowledged", "verified") else "booking"
                if last.kind in ("address", "prepaid"):  # which day it comes may still be open
                    self._clear_proposal(session, conv, reason="handed_back")
                    conv.workflow = last.kind
                    self._beside_a_booking(session, conv)
        ndr = session.get(Ndr, conv.ndr_pk)
        assert ndr is not None
        self._schedule_followup(session, conv, ndr, self.clock.now())

    # ------------------------------------------------------------------
    def _say(
        self,
        session: Session,
        conv: Conversation,
        key: str,
        *,
        action_id: uuid.UUID | None = None,
        text: str | None = None,
        lead: Sequence[tuple[str, dict[str, Any]]] = (),
        then: Sequence[tuple[str, dict[str, Any]]] = (),
        in_call: bool = False,
        **kwargs: Any,
    ) -> str:
        """In the same message, `lead` is said first (an answer, then the open
        question) and `then` last (what was done, then the next question).
        During a call it is also read aloud; `in_call` when that call has just ended."""
        now = self.clock.now()
        aloud = None
        if text is None:
            not_on = (conv.draft or {}).get("not_on", ())
            parts = [(k, {"not_on": not_on, **values}) for k, values in (*lead, (key, kwargs), *then)]
            text = " ".join(templates.render(k, conv.language, ist_now(self.clock), **values) for k, values in parts)
            call = self.calls.open(session, conv.id)
            if in_call or (call and call.status == "live"):
                aloud = spoken.reply(parts, conv.language, ist_now(self.clock))
        message = Message(
            conversation_id=conv.id,
            actor="bot",
            text=text,
            language=conv.language,
            template=key,
            action_id=action_id,
            channel=conv.channel,
            created_at=now,
            spoken=aloud,
        )
        session.add(message)
        self.alerts.message_sent(session, conv, message)
        conv.last_bot_at = now
        audit.record(
            session,
            self.clock,
            kind="message.sent",
            actor="bot",
            template=key,
            language=conv.language,
            **({"answered": [k for k, _ in lead]} if lead else {}),
            **self._ctx(conv),
        )

        return text

    @staticmethod
    def _can_message(conv: Conversation) -> bool:
        return not conv.opted_out and not conv.human_takeover

    @staticmethod
    def _ctx(conv: Conversation) -> dict[str, Any]:
        return {"tenant_id": conv.tenant_id, "ndr_pk": conv.ndr_pk, "conversation_id": conv.id}
