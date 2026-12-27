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
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from relay.conversation import (
    consent,
    intents,
    languages,
    model,
    questions,
    situation,
    spoken,
    templates,
    wishes,
)
from relay.conversation.address import address_fields, kept_fields
from relay.conversation.calls import PERSON, Calls
from relay.conversation.nlu import Parsed, parse
from relay.conversation.opening import checked
from relay.conversation.policy import SLOTS, check_booking, eligible_dates, has_passed, is_over, open_slots
from relay.conversation.scripts import normalise
from relay.core import audit, place
from relay.core.clock import IST, Clock, ist_now
from relay.core.config import Settings
from relay.core.crypto import Vault
from relay.core.privacy import mask_payment_data
from relay.core.tenants import TenantKeyExpired, get_or_create_tenant
from relay.db.models import (
    LAPSED,
    LIVE_ACTION_STATUSES,
    Action,
    BrandSetting,
    Conversation,
    Event,
    Message,
    Ndr,
    Notice,
    Tenant,
    latest_attempt,
)
from relay.ingestion.poller import upsert_ndr
from relay.integrations.tms.client import TmsClient
from relay.integrations.tms.status import is_terminal
from relay.live import presence
from relay.notifications.alerts import Alerts
from relay.writeback.runner import BOOKED_ELSEWHERE, SETTLED, STALE_PREFIX, WITHDRAWN, ActionRunner

log = logging.getLogger("relay.engine")

REATTEMPT_REASONS = {"CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED"}
OPENERS = {"CUSTOMER_NOT_REACHABLE": "opener_not_reachable", "FUTURE_DELIVERY_REQUESTED": "opener_future"}
# reasons that start with something other than a new day and slot
WORKFLOWS = {"ADDRESS_ISSUE": "address", "COD_NOT_READY": "prepaid", "CUSTOMER_REFUSED": "refusal"}
MAX_UNCLEAR = 3
LANGUAGE_CHANGES_PER_MINUTE = 10
MODEL_READS_PER_CHAT = 20  # in 24 hours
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
    "propose", "only_slot", "instead", "reconfirm", "reminder_proposal", "confirm_address", "confirm_prepaid", "confirm_rto", "confirm_rto_booked",
)
# Still owed an answer by a person, whatever Relay settles meanwhile with the customer.
OWED = ("complaint", "requested_agent", "says_arrived", "change_after_booking", BOOKED_ELSEWHERE, "brand_policy")
BECAUSE_BOOKED = ("booked_day_passed", "change_after_booking")  # with the team only because a delivery was booked
# The same question in other words, for when it would repeat Relay's last message exactly.
IN_OTHER_WORDS = {
    "when": "ask_both", "ask_both": "when", "reconfirm": "propose", "propose": "reconfirm",
    "handoff": "with_team_again", "with_team": "with_team_again", "with_team_again": "with_team",
}
# Replies that a kind sentence from the model may stand in front of: the next question, or
# who goes on from here. Never a result ("booked"), a safety notice or the end of a chat.
OPENS = frozenset(
    "when ask_both ask_date ask_slot propose reconfirm only_slot instead slot_passed slot_unavailable sunday too_far address prepaid refusal "
    "confirm_prepaid confirm_rto confirm_rto_booked handoff change_after_booking with_team with_team_again with_team_day already_booked was_booked "
    "anything_else".split()
)
OPENS_ITSELF = ("hello", "about", "welcome", "soon", "courier_known", "got_place", "no_links", "same_address")  # leads that need no other opening
SAID_BETTER = ("unclear", "heard", "sorry", "no_problem")  # leads that the model's sentence replaces
FLOW_INTENT = {"address": "address", "prepaid": "prepaid", "refusal": "rto", "rto": "rto"}  # the request each flow is about
# What the address, payment and refusal flows ask, repeated after an answer to a question.
FLOW_QUESTIONS = {
    "address": ("address", "house", "landmark", "city", "pin", "pin_missing", "pin_wait"),
    "prepaid": ("prepaid",),
    "refusal": ("refusal",),
    "rto": ("refusal",),
}


class _TmsSaysWait(Exception):
    """The PIN code cannot be checked yet. The turn is undone and runs again when it can be."""

    def __init__(self, seconds: float):
        super().__init__(f"wait {seconds:.0f} s")
        self.seconds = seconds


_PATIENCE: ContextVar[float] = ContextVar("patience", default=0.0)  # how long this turn may wait for the TMS
_AWAITED: ContextVar[uuid.UUID | None] = ContextVar("awaited", default=None)  # the change whose outcome this turn tells the customer


class _AskModel(Exception):
    """Ends a turn that has to wait for the language model."""

    def __init__(self, asked: model.Asked):
        super().__init__()  # what it says may not show up in a log
        self.asked = asked


NOTHING_HEARD = model.Reading()


def models_resting(session: Session, now: datetime) -> set[str]:
    """The providers that refused or kept failing within the last minute. One that
    said how long its limit lasts is asked again once that time is over."""
    last = session.execute(
        select(Event.detail, Event.created_at).where(Event.kind == "model.read", Event.created_at > now - timedelta(seconds=model.REST_S))
        .order_by(Event.id.desc()).limit(40)
    )
    tries = []
    for detail, at in last:
        over = {name for name, seconds in detail.get("waits", {}).items() if now - at >= timedelta(seconds=seconds)}
        tries += [(name, problem) for name, problem in reversed(detail.get("tried", [])) if name not in over]
    return model.resting(tries)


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
        self.sandbox_out_until: datetime | None = None  # the demo's own note, see ops/practice.py
        self.model_transport: httpx.BaseTransport | None = None  # tests put a stand-in here
        self.map_transport: httpx.BaseTransport | None = None
        self.speech_transport: httpx.BaseTransport | None = None  # and here
        self.runner = ActionRunner(
            sf,
            clock,
            tms_for_tenant,
            lease_seconds=settings.lease_seconds,
            max_attempts=settings.action_max_attempts,
            worker_id=worker_id,
            on_settled=self.on_action_settled,
            decrypt_payload=lambda sealed: place.as_sent(self.vault.decrypt_json(sealed)),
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
            patience = (self.settings.eval_rate_wait_s, 6) if channel == "eval" else ()
            items = client.find_ndrs_by_awb(awb, *patience)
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
            reason=templates.remark_reason(ndr.reason_code, ndr.courier_remark),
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
        seen: int | None = None,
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
        whose ref is already stored is not processed again. `seen` is the newest
        message on the customer's screen when they wrote."""
        with self.sf() as db:
            row = db.execute(
                select(Conversation.channel, Conversation.language, Conversation.state).where(Conversation.id == conversation_id)
            ).one_or_none()
        if row is None or (row.channel == "demo" and channel is None):
            raise ConversationNotFound(conversation_id)  # practice chats are not open to the evaluator
        incoming = parse(text, ist_now(self.clock), row.language) if text.strip() else None
        if incoming and incoming.stop:
            # STOP first: an older write settled afterwards is recorded, but
            # its confirmation is never sent in reply to a STOP.
            replies = self._customer_turn(conversation_id, text, channel=channel, ref=ref, seen=seen, wait_s=wait_s)
            self._finish_open_writes(conversation_id)
            return replies
        if row.state == "booking" and incoming:
            with self.sf() as db:
                taken_back = self._taken_back(db, conversation_id, incoming) is not None
            if taken_back:  # before the older booking is tried again: they no longer want it
                return self._customer_turn(conversation_id, text, channel=channel, ref=ref, seen=seen, wait_s=wait_s)
        recovered = self._finish_open_writes(conversation_id)
        if not text.strip():
            return recovered + self.silence(conversation_id)
        return recovered + self._customer_turn(conversation_id, text, channel=channel, ref=ref, seen=seen, wait_s=wait_s)

    @staticmethod
    def _taken_back(session: Session, conversation_id: str, p: Parsed, *, lock: bool = False) -> Action | None:
        """The booking without an answer from the TMS yet that this message takes back or moves to another
        time. The same time once more is only a second yes."""
        against = p.no or p.changes or p.date_negated or p.excludes or p.slot_unavailable
        if not (against or p.has_fields or p.other_time or intents.intent(p) == "rto"):
            return None
        unanswered = select(Action).where(
            Action.conversation_id == conversation_id, Action.kind == "reattempt", Action.status.in_(("pending", "in_flight", "uncertain"))
        )
        action = session.scalar(unanswered.with_for_update() if lock else unanswered)
        if action is None or action.escalated:
            return None
        day, slot = action.payload["date"], action.payload["slot"]
        if p.has_fields and not against and p.slot in (None, slot) and (not p.date or p.date.isoformat() == day):
            return None
        return action

    def _take_back_booking(self, session: Session, conv: Conversation, p: Parsed) -> bool:
        """A booking that was never sent is dropped, and the chat goes on with the new wish. True when the
        courier may have it already: then nothing is sent again, and a person looks. The caller holds the lock."""
        action = self._taken_back(session, conv.id, p, lock=True)
        if action is None:
            return False
        now = self.clock.now()
        ctx = dict(action_id=action.id, **self._ctx(conv))
        action.updated_at, action.next_attempt_at = now, None
        if action.status != "pending" and action.first_sent_at is not None:
            action.escalated = action.customer_notified = True
            action.evidence = {**(action.evidence or {}), WITHDRAWN: True}  # "Check the TMS again" only looks
            action.last_error = "the customer took back a booking without an answer"
            audit.record(session, self.clock, kind="action.escalated", reason="consent_changed", **ctx)
            self._escalate(session, conv, "consent_changed")
            return True
        # A worker that is still reading the shipment loses its lease here, before it sends.
        action.status, action.settled_at = "cancelled", now
        action.lease_owner = action.lease_expires_at = None
        audit.record(session, self.clock, kind="action.cancelled", reason="consent_changed", **ctx)
        self._clear_proposal(session, conv, reason="consent_changed")
        waits, day = (conv.draft or {}).get("next"), action.payload["date"]
        conv.state, conv.workflow, conv.draft = "collecting", "reattempt", {"next": waits} if waits else {}
        if p.slot and not p.date and not p.date_negated and not check_booking(date.fromisoformat(day), p.slot, ist_now(self.clock)):
            conv.draft = {**conv.draft, "date": day}
        session.flush()
        return False

    def _customer_turn(
        self, conversation_id: str, text: str, *, channel: str | None, ref: str | None, seen: int | None, wait_s: float | None
    ) -> list[str]:
        """One turn. When only the model can read the message, the turn is undone,
        the model is asked with nothing locked or open, and the turn runs again
        on the chat as it is by then: a STOP or an operator may have come first."""
        heard = None
        patience = _PATIENCE.set(self.settings.eval_rate_wait_s if wait_s is None else 0)
        try:
            for _ in range(2):  # one wait for the TMS, one for the model
                try:
                    return self._run_turn(conversation_id, text, channel=channel, ref=ref, seen=seen, wait_s=wait_s, heard=heard)
                except _TmsSaysWait as wait:
                    _PATIENCE.set(0)
                    self.clock.sleep(wait.seconds)
                except _AskModel as ask:
                    heard = self._ask_model(conversation_id, ask)
            return self._run_turn(conversation_id, text, channel=channel, ref=ref, seen=seen, wait_s=wait_s, heard=heard)
        finally:
            _PATIENCE.reset(patience)

    def _run_turn(
        self, conversation_id: str, text: str, *, channel: str | None, ref: str | None, seen: int | None, wait_s: float | None,
        heard: model.Reading | None = None,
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
            if call and call.status == "ringing" and call.by != PERSON:
                self.calls.stop(session, conv, "wrote")  # they answered in the chat
            # Payment secrets are masked before the text is stored, parsed or
            # shown on the desk; the turn then gets a safety notice only.
            text, payment_data = mask_payment_data(text)
            spot, rest, unread = place.find(text)
            parsed = parse(rest, ist_now(self.clock), conv.language)
            if channel == "voice" and parsed.language and languages.only_drifts(rest, conv.language, parsed.language):
                parsed.language = conv.language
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
                if intents.wants_call(parsed):
                    self.calls.as_asked(session, conv, ndr)  # the operator sees it, and decides
                self.alerts.customer_wrote(session, conv, message)
                return []
            elif conv.state == "booking" and self._take_back_booking(session, conv, parsed):
                return [self._say(session, conv, "handoff")]
            elif payment_data:
                reply = self._say(session, conv, "no_payment_details")
                self._schedule_followup(session, conv, ndr, now)
                return [reply]
            elif parsed.unsupported and conv.state not in ("resolved", "booking"):
                return self._unsupported_language(session, conv, message, parsed.unsupported)
            else:
                if parsed.unsupported:  # after a booking: read like any words Relay does not know
                    audit.record(session, self.clock, kind="language.unsupported", language=parsed.unsupported, **ctx)
                    heard = NOTHING_HEARD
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
                if parsed.speak and parsed.speak != conv.language:
                    audit.record(
                        session, self.clock, kind="language.switched", actor="customer", previous=conv.language, current=parsed.speak, **ctx
                    )
                    conv.language = parsed.speak
                if heard is None and not (spot or unread) and self._tells_more(parsed, self._kind_said(session, conv, parsed)) and conv.state not in ("booking", "closed") and not self._person_spoke_last(session, conv):
                    self._let_model_read(session, conv, ndr, text.strip(), aside=not self._nothing_read(parsed))
                door = parsed.yes and conv.workflow != "address" and questions.own_door(parsed.message)  # "yes, 2nd floor"
                if door or questions.is_note(parsed.message) or (heard and heard.says == model.SAYS["note_for_delivery_person"]):
                    audit.record(session, self.clock, kind="customer.note", message=message.id, **ctx)
                wanted = self._wanted(session, conv, parsed)
                if (conv.draft or {}).get("next"):
                    conv.draft = {**conv.draft, "next": wanted}  # without a day that was just ruled out
                if self._crossed(session, conv, parsed, seen):
                    key, kwargs, action_id = self._open_question(session, conv)
                elif spot or unread:
                    key, kwargs, action_id = self._at_the_place(session, conv, ndr, parsed, rest, spot)
                else:
                    key, kwargs, action_id = self._route(session, conv, ndr, parsed, text.strip(), heard)
                self._keep_wishes(session, conv, ndr, parsed, rest, wanted)
                # Synchronous replies belong only to this turn. Another
                # confirmation may settle before this caller reads its response.
                if key:
                    if heard and heard.opening:
                        kwargs = self._opened(session, conv, key, kwargs, heard.opening)
                    if "opening" not in kwargs:
                        kwargs = self._kindly(session, conv, parsed, key, kwargs)
                    if heard and heard.says and key in OPENS and not kwargs.get("lead") and "opening" not in kwargs and questions.tells(parsed):
                        kwargs = {**kwargs, "lead": [("heard", {})]}  # never the bare question after what they told
                    said = [kwargs.pop("first")] if "first" in kwargs else []
                    replies = [self._say(session, conv, k, **values) for k, values in [*said, (key, kwargs)]]
                    self._schedule_followup(session, conv, ndr, now)
                    return replies

        if action_id is None:
            return []
        awaited = _AWAITED.set(action_id)
        try:
            action = self.runner.run_until_settled(
                action_id,
                self.settings.eval_write_deadline_s if wait_s is None else wait_s,
                self.settings.eval_rate_wait_s if wait_s is None else 0,
            )
        finally:
            _AWAITED.reset(awaited)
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
        """`heard`: what the model made of the message, None when it was not asked."""
        if intents.wants_call(parsed) and not self.calls.open(session, conv.id):
            if self.calls.as_asked(session, conv, ndr):
                return "calling", {}, None
            if conv.state in (*ACTIVE_STATES, "resolved"):
                return self._hand_over(session, conv, parsed)
        if conv.state in ("escalated", "resolved") and self._nothing_read(parsed) and not self._person_spoke_last(session, conv):
            if heard is None:
                self._let_model_read(session, conv, ndr, text)
            elif heard.says:
                parsed, text, heard = parse(heard.says, ist_now(self.clock), "en"), heard.says, NOTHING_HEARD
        if self._may_take_back(session, conv, ndr, parsed):
            self._take_back(session, conv)
        if conv.state == "escalated":
            newest = select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.desc()).limit(1)
            self.alerts.customer_wrote(session, conv, session.scalars(newest).one())
            return self._with_team(session, conv, ndr, parsed)
        if not self._agrees(session, conv, parsed):  # a late yes is told that the day is over
            self._drop_passed(session, conv, declined=parsed.no and not parsed.has_fields)
        booked = self._booking(session, conv)
        if parsed.speak and self._nothing_read(parsed, beside_the_language=True) and conv.state != "closed":
            return self._in_their_language(session, conv, booked)
        done_by_desk = conv.state == "closed" and conv.escalation_reason == CLOSED_BY_DESK
        if questions.came(parsed) and conv.state != "booking" and (conv.state != "closed" or done_by_desk):
            return self._has_it(session, conv, parsed, booked)
        if conv.state == "resolved" and conv.workflow in ("address", "prepaid") and self._goes_on(session, conv, ndr, parsed):
            conv.workflow, conv.state, conv.draft, conv.unclear_count = "reattempt", "collecting", {}, 0
        if done_by_desk or (conv.state == "resolved" and conv.workflow != "reattempt"):
            if not self._new_request(parsed):
                topic = questions.topic(parsed)
                if topic in ("thanks", "goodbye"):
                    if conv.waiting_for_slot:
                        conv.draft = {}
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
                next_day = self._ask_time_next(conv)
                if next_day and conv.channel != "eval" and last_said(session, conv.id) == "done_" + done.kind:
                    return "ask_both", {}, None  # "ok": they have just read that it is done, only the day is open
                # Said again, on the same evidence: an evaluator repeats a turn whose answer got lost.
                return "done_" + done.kind, {"action_id": done.id, "then": next_day}, None
            self._escalate(session, conv, "wrote_again")
            return "handoff", {}, None
        if conv.state == "closed":  # Relay ended the chat after abuse. A calmer message opens it again.
            if intents.intent(parsed) == "close_politely":
                return "close_politely", {}, None
            audit.record(session, self.clock, kind="conversation.taken_back", reason="closed", **self._ctx(conv))
            conv.state, conv.draft, conv.unclear_count = "collecting", {}, 0
            if booked:
                self._beside_a_booking(session, conv)
                conv.state = "resolved"
        if conv.workflow != "reattempt" and conv.state == "booking":
            return "processing", {}, None
        if conv.state == "booking":
            return self._after_booking(session, conv, ndr, parsed)
        if booked and conv.state != "resolved":  # a change was begun beside the booking
            ends = self._ends_change(session, conv, ndr, parsed, text, booked)
            if ends:
                return ends
        elif booked:
            if not self._begins_change(session, conv, ndr, parsed, booked):
                return self._after_booking(session, conv, ndr, parsed)
            conv.state, conv.draft, conv.unclear_count = "collecting", {}, 0
        elif conv.state == "resolved":  # the TMS has a booking that Relay did not make
            return self._after_booking(session, conv, ndr, parsed)
        intent = intents.intent(parsed)
        if intent in (None, "recognised", "address", "rto") and self._takes_place_back(conv, ndr, parsed):
            return self._address_stands(session, conv, ndr, parsed)
        if intent == "handoff" and ndr.courier_enc and intents.wants_courier_number(parsed):
            intent = None  # the name and number are in the chat
        named_time = parsed.has_fields or parsed.slot_any or parsed.day_any or (parsed.other_time and not parsed.past_day)
        kept = self._kept_address(conv, ndr, parsed, text) if intent in (None, "recognised", "address") else None
        if kept:
            intent = "address"
        elif kept is not None and conv.workflow == "address":
            return self._address_stands(session, conv, ndr, parsed)
        elif kept is not None and intent == "address":
            intent = None  # "nothing is wrong with my address"
        agreed = conv.state == "awaiting_confirmation" and self._says_yes(parsed, conv.workflow or "reattempt")
        if agreed and intent == "address" and (conv.workflow or "reattempt") == "reattempt":
            intent = None  # "yes, flat no 14, 2nd floor" says where to ring, and changes nothing
        wanted = intent == "recognised"  # "my order, where is it?" also says that the order is theirs
        topic = None if (intent and not wanted) or named_time or agreed else self._topic(conv, parsed, text)
        # A "no" answers an offer. In a longer message before one, it is part of something else.
        refused = parsed.no and (
            conv.state == "awaiting_confirmation" or (conv.workflow or "reattempt") != "reattempt" or len(parsed.message.words) <= 3
        )
        if not (intent or named_time or parsed.yes or refused) and topic in (None, "other") and conv.workflow != "address":
            if heard is None:
                self._let_model_read(session, conv, ndr, text)
            elif heard.says:
                return self._route(session, conv, ndr, parse(heard.says, ist_now(self.clock), "en"), heard.says, NOTHING_HEARD)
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
                    return self._open_question(session, conv)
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
        if parsed.soon and not (intent or parsed.yes or parsed.no) and (conv.state == "awaiting_confirmation" or flow == "address"):
            key, values, _ = self._open_question(session, conv)
            return key, {**values, "lead": [("soon", {})]}, None
        if (
            flow == "address"
            and (not parsed.yes or conv.state != "awaiting_confirmation")  # "tomorrow evening is ok" to "What landmark is nearby?"
            and not intent
            and ((parsed.has_fields and not any(x.isdigit() for x in text)) or questions.only_a_time(parsed))
        ):
            if WORKFLOWS.get(ndr.reason_code) == "address" or self._address_begun(conv):
                return self._address_first(session, conv)
            flow = "reattempt"  # "to my office", then "tomorrow afternoon at home then"
            conv.workflow, conv.state, conv.draft = flow, "collecting", {}
        if flow == "address" and intent != "rto":
            return self._address(session, conv, ndr, parsed, text, kept)
        if intent == "address" and flow != "address":
            if "address" in self._live_kinds(session, conv):  # corrected once already
                self._escalate(session, conv, "wrote_again")
                return "handoff", {}, None
            conv.workflow, conv.state, conv.draft = "address", "collecting", {}
            self._clear_proposal(session, conv, reason="address_change")
            return self._address(session, conv, ndr, parsed, text, kept)
        if (parsed.has_fields or parsed.soon) and intent != "rto" and not self._pays_first(session, conv, ndr, parsed, intent):
            if flow != "reattempt":
                conv.workflow, conv.state, conv.draft = "reattempt", "collecting", {}
            return self._answer_too(session, conv, ndr, questions.topic(parsed), self._decide(session, conv, ndr, parsed))
        if intent == "prepaid" and flow != "prepaid":
            if "prepaid" in self._live_kinds(session, conv) or self._is_paid(ndr):  # say so, once
                return self._answer(session, conv, ndr, "amount")
            # A new payment request always needs its own explicit confirmation.
            flow, conv.state = "prepaid", "collecting"
        if intent == "rto" or flow in ("prepaid", "refusal", "rto"):
            kind = "rto" if intent == "rto" or flow in ("refusal", "rto") else "prepaid"
            if conv.state == "awaiting_confirmation" and conv.workflow == kind:
                if self._says_yes(parsed, kind) and last_said(session, conv.id) in YES_OR_NO:
                    payload = (
                        {"mode": "prepaid"} if kind == "prepaid" else {"reason": "Customer confirmed refusal"}
                    )
                    return self._enqueue(session, conv, ndr, kind, payload)
                other_day = kind == "prepaid" and (parsed.date_negated or parsed.excludes) and not parsed.refuses  # "not tomorrow"
                if (parsed.no or (kind == "prepaid" and self._pays_cash(parsed))) and not intent and not other_day:
                    conv.state, conv.workflow = "collecting", "reattempt"
                    also = self._next_wish(session, conv)
                    if not also and not parsed.no and self._can_book(session, conv, ndr):
                        also = "when", {}, None  # they pay in cash: which day?
                    return (also[0], {"lead": [("no_problem", {})], **also[1]}, None) if also else ("unsent", {}, None)
                key, values, _ = self._question(session, conv, kind)
                return key, {**values, "lead": [("heard", {})]} if parsed.has_fields or other_day else values, None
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

    def _live_kinds(self, session: Session, conv: Conversation) -> set[str]:
        """The changes that are made, or still on their way to the TMS."""
        return {kind for kind, _ in self._live(session, conv)}

    @staticmethod
    def _live(session: Session, conv: Conversation) -> list[tuple[str, dict[str, Any]]]:
        rows = select(Action.kind, Action.payload).where(Action.ndr_pk == conv.ndr_pk, Action.status.in_(LIVE_ACTION_STATUSES))
        return [(kind, payload) for kind, payload in session.execute(rows)]

    def _goes_on(self, session: Session, conv: Conversation, ndr: Ndr, parsed: Parsed) -> bool:
        """The address or the payment is settled, but the parcel has no delivery
        date. The customer can still choose one, or make the other change. A
        second correction, a complaint or a finished parcel is for a person."""
        made = self._live_kinds(session, conv)
        if made & {"reattempt", "rto"}:
            return False
        intent = intents.intent(parsed)
        if intent in ("address", "prepaid", "rto"):
            return self._relay_can_change(session, conv, ndr, parsed, None)
        waits = questions.topic(parsed) in (("time", "where") if conv.workflow == "address" else ("time",))
        waits = waits or intent == "recognised"  # "I want my delivery"
        now = any(mention.label == "now" for mention in parsed.message.mentions)
        names_time = parsed.has_fields or parsed.slot_any or parsed.day_any or parsed.other_time or now
        return intent in (None, "recognised") and (names_time or waits) and self._brand_allows(session, conv, ndr, "reattempt")

    def _wanted(self, session: Session, conv: Conversation, p: Parsed) -> dict[str, Any]:
        """What the customer has asked for so far and does not have yet: what waits for
        its turn, and the time or the payment that is being talked about (wishes.py)."""
        draft, flow = conv.draft or {}, conv.workflow or "reattempt"
        wish = {name: value for name, value in (draft.get("next") or {}).items() if name != "made"}  # `made` only until they answer
        if p.date_negated or p.excludes:
            wish = {name: value for name, value in wish.items() if name not in wishes.TIME}
        if conv.state not in ACTIVE_STATES or p.no or p.changes or p.date_negated or p.excludes:
            return wish
        if flow == "prepaid" and conv.state == "awaiting_confirmation" and not self._pays_cash(p):
            wish["prepaid"] = True
        elif flow == "reattempt" and conv.state == "awaiting_confirmation" and conv.proposal_date and not self._booking(session, conv):
            wish |= {"date": conv.proposal_date.isoformat(), "slot": conv.proposal_slot}
        elif flow == "reattempt":
            wish |= {name: draft[name] for name in ("date", "slot") if name in draft}
        return wish

    def _keep_wishes(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed, text: str, wish: dict[str, Any]) -> None:
        """What was asked for beside the matter that is open now waits until that one is settled."""
        if conv.state not in (*ACTIVE_STATES, "booking"):
            return
        flow = conv.workflow or "reattempt"
        if flow == "address":
            sealed = (conv.draft or {}).get("sealed")
            wish = {**wish, **wishes.beside_address(text, self.vault.decrypt_json(sealed) if sealed else {}, ist_now(self.clock), conv.language)}
        else:
            wish = {**wish, **(wishes.time_of(p, ist_now(self.clock)) if flow == "prepaid" else {}), **({"prepaid": True} if intents.pays_online(p) else {})}
        if "prepaid" in wish and (flow == "prepaid" or not self._can_prepay(session, conv, ndr)):
            del wish["prepaid"]
        if flow not in ("address", "prepaid") or self._booking(session, conv):
            wish = {name: value for name, value in wish.items() if name not in wishes.TIME}
        draft = {name: value for name, value in (conv.draft or {}).items() if name != "next"}
        conv.draft = {**draft, "next": wish} if wish and flow in ("address", "prepaid", "reattempt") else draft

    def _next_wish(self, session: Session, conv: Conversation, made: str | None = None) -> tuple[str, dict[str, Any], None] | None:
        """The other thing the customer asked for, offered for a yes of its own. None when nothing
        waits. `made` is the change that has just been made: if they never answer, that one stands."""
        ndr = session.get(Ndr, conv.ndr_pk)
        assert ndr is not None
        wish = dict((conv.draft or {}).get("next") or {})
        if made:
            wish["made"] = made
        if wish.pop("prepaid", None) and self._can_prepay(session, conv, ndr):
            conv.workflow, conv.draft, conv.unclear_count = "prepaid", {"next": wish}, 0
            return self._offer(session, conv, "prepaid")
        if not wishes.names_time(wish) or not self._can_book(session, conv, ndr):
            return None
        time = wishes.as_said(wish, ist_now(self.clock), conv.language)
        conv.workflow, conv.state, conv.unclear_count = "reattempt", "collecting", 0
        conv.draft = {"next": {"made": wish["made"]}} if "made" in wish else {}
        return self._decide(session, conv, ndr, time)

    @staticmethod
    def _says_yes(p: Parsed, kind: str) -> bool:
        """A yes to this change. Beside it the customer may already say when the parcel should
        come: "yes, and send it tomorrow evening" agrees to the address or the payment only."""
        if kind == "reattempt":
            return consent.agrees(p, kind)
        alone = consent.agrees(p, kind) and not p.has_fields and not p.other_time
        return alone or (kind in ("address", "prepaid") and consent.agrees_and_names_a_time(p))

    def _can_prepay(self, session: Session, conv: Conversation, ndr: Ndr) -> bool:
        paid = self._is_paid(ndr) or self._live_kinds(session, conv) & {"prepaid", "rto"}
        return not paid and self._brand_allows(session, conv, ndr, "prepaid")

    @staticmethod
    def _pays_cash(p: Parsed) -> bool:
        """"I'll give cash", and no question about it: a no to "Switch to prepaid?"."""
        m = p.message
        gives, online = m.at("pays_cash") - m.at("no_cash"), m.at("prepaid") - m.at("no_cash")  # "no cash now, I'll pay cash then"
        return bool(gives) and not online and not questions.asks(m)

    def _pays_first(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed, intent: str | None) -> bool:
        """"I'll pay online, bring it tomorrow evening": in a case about the cash the payment is settled
        first, and so it is while "Switch to prepaid?" is open. The time waits (wishes.py). A customer
        who answers that question twice with a time wants the time, and so does one who only says
        that the cash was missing."""
        if intent == "prepaid" and WORKFLOWS.get(ndr.reason_code) == "prepaid":
            return intents.pays_online(p) and self._can_prepay(session, conv, ndr)
        if conv.workflow != "prepaid" or conv.state != "awaiting_confirmation" or p.no or self._pays_cash(p):
            return False
        return consent.agrees_and_names_a_time(p) or not wishes.names_time((conv.draft or {}).get("next") or {})

    def _crossed(self, session: Session, conv: Conversation, p: Parsed, seen: int | None) -> bool:
        """The yes was on its way when Relay asked something new, so it is no answer to that."""
        if seen is None or not p.yes or conv.state != "awaiting_confirmation":
            return False
        asked = (Message.actor == "bot", Message.template.in_(YES_OR_NO), Message.template != "reminder_proposal")
        return bool(session.scalar(select(Message.id).where(Message.conversation_id == conv.id, Message.id > seen, *asked).limit(1)))

    @staticmethod
    def _ask_time_next(conv: Conversation) -> tuple[tuple[str, dict[str, Any]], ...]:
        """What follows "your address has been updated": nothing, or which day suits them."""
        return (("ask_both", {}),) if (conv.draft or {}).get("time_next") else ()

    def _may_take_back(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed) -> bool:
        """Whether Relay goes on with a case that waits for the team. It does when
        someone who had not replied writes again, and when the customer asks for
        something Relay can do now. Once a person has the chat, Relay stays out."""
        if conv.state != "escalated" or conv.human_takeover:
            return False
        ours = conv.escalation_reason in BECAUSE_BOOKED and self.can_go_on(session, conv) and self._can_book(session, conv, ndr)
        if not (ours or self._went_quiet(conv) or self._relay_can(session, conv, ndr, p)):
            return False
        return not self._person_spoke_last(session, conv) and not presence.view(session, self.clock, conv.id, "desk")["typing"]

    @staticmethod
    def _went_quiet(conv: Conversation) -> bool:
        """With the team only because no reply came: Relay's question is still open."""
        return conv.escalation_reason == "no_reply" or "was" in (conv.draft or {})

    def _relay_can(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed) -> bool:
        """The message asks for a change that Relay may make with this customer now."""
        if conv.escalation_reason in (*WRITE_REASONS, "duplicate_write_blocked", "reason_not_automated_yet") or self._unsettled(session, conv):
            return False
        if questions.came(p):
            return False
        intent = intents.intent(p)
        if intent in ("address", "prepaid", "rto"):
            return self._relay_can_change(session, conv, ndr, p, self._booking(session, conv))
        wants = p.date or p.slot or p.day_any or p.slot_any or questions.topic(p) == "days" or intent == "recognised"
        return bool(wants) and intent in (None, "recognised") and self._can_book(session, conv, ndr)

    def _can_book(self, session: Session, conv: Conversation, ndr: Ndr) -> bool:
        """No delivery is still to come, and the parcel can still be brought."""
        now = ist_now(self.clock)
        stands = any(kind == "rto" or (kind == "reattempt" and not is_over(payload, now)) for kind, payload in self._live(session, conv))
        return not stands and not is_terminal(ndr.tms_status) and self._brand_allows(session, conv, ndr, "reattempt")

    def lapse(self, session: Session, conv: Conversation) -> dict[str, Any] | None:
        """Give up a booking whose time is over, so that a new one can be made. It stays in
        the record, and there is still never more than one that stands. One that the TMS did not
        confirm stays until a person has checked it. A check that runs now is dropped with its lease."""
        old = session.scalars(
            select(Action)
            .where(
                Action.ndr_pk == conv.ndr_pk, Action.kind == "reattempt", Action.status.in_(LIVE_ACTION_STATUSES),
                or_(Action.settled_at.is_not(None), and_(Action.status == "acknowledged", Action.escalated.is_(False))),
            )
            .with_for_update(skip_locked=True)
        ).first()
        if old is None or not is_over(old.payload, ist_now(self.clock)):
            return None
        old.status, old.updated_at = LAPSED, self.clock.now()
        old.next_attempt_at = old.lease_owner = old.lease_expires_at = None
        session.flush()
        audit.record(session, self.clock, kind="booking.lapsed", action_id=old.id, **self._ctx(conv))
        return {"date": date.fromisoformat(old.payload["date"]), "slot": old.payload["slot"]}

    def ask_new_day(self, session: Session, conv: Conversation, ndr: Ndr) -> dict[str, Any] | None:
        """The booked time passed without a delivery: the customer chooses again. Returns what
        was booked, or None when a person has to look at it."""
        old = self.lapse(session, conv) if self._can_book(session, conv, ndr) else None
        if old:
            conv.workflow, conv.state, conv.draft, conv.unclear_count = "reattempt", "collecting", {}, 0
            conv.proposal_date = conv.proposal_slot = None
        return old

    def _relay_can_change(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed, booked: dict[str, Any] | None) -> bool:
        """A return, a new address or prepaid, each once. With a delivery booked, it
        must leave the day alone: the TMS would book a second attempt."""
        kind, made = intents.intent(p), self._live_kinds(session, conv)
        if kind not in ("address", "prepaid", "rto") or made & {kind, "rto"} or (kind == "prepaid" and self._is_paid(ndr)):
            return False
        if booked and (self._names_other_time(p, booked) or p.date_negated):
            return False
        return self._brand_allows(session, conv, ndr, kind)

    @staticmethod
    def _is_paid(ndr: Ndr) -> bool:
        return (ndr.payment_mode or "").upper() == "PREPAID"

    @staticmethod
    def _names_a_time(p: Parsed) -> bool:
        return bool(p.has_fields or p.slot_any or p.day_any or p.excludes or p.slot_unavailable)

    @staticmethod
    def _names_other_time(p: Parsed, booked: dict[str, Any]) -> bool:
        return p.date not in (None, booked["date"]) or p.slot not in (None, booked["slot"])

    @staticmethod
    def _unsettled(session: Session, conv: Conversation) -> bool:
        """A change was sent and nobody knows yet whether the TMS made it."""
        waits = or_(Action.status.in_(("pending", "in_flight", "uncertain")), and_(Action.status == "acknowledged", Action.escalated))
        return bool(session.scalar(select(Action.id).where(Action.ndr_pk == conv.ndr_pk, Action.kind != "opt_out", waits).limit(1)))

    def _booking(self, session: Session, conv: Conversation) -> dict[str, Any] | None:
        """The day and slot of the delivery that the TMS has booked, if there is one."""
        kinds = dict(
            session.execute(
                select(Action.kind, Action.payload).where(
                    Action.ndr_pk == conv.ndr_pk, Action.kind.in_(("reattempt", "rto")), Action.status.in_(("acknowledged", "verified"))
                )
            ).all()
        )
        if "reattempt" not in kinds or "rto" in kinds:
            return None
        return {"date": date.fromisoformat(kinds["reattempt"]["date"]), "slot": kinds["reattempt"]["slot"]}

    def _booking_line(self, booked: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """The booked time, as still to come or as past."""
        return ("was_booked" if self._is_over(booked) else "already_booked"), booked

    def _is_over(self, booked: dict[str, Any]) -> bool:
        return has_passed(booked["date"], booked["slot"], ist_now(self.clock))

    def _owed(self, session: Session, conv: Conversation) -> str | None:
        """Why a person still has to answer, when Relay took the case back from the
        team: until the change is settled, or an operator has acted."""
        last = session.execute(
            select(Event.kind, Event.detail)
            .where(
                Event.conversation_id == conv.id,
                or_(Event.kind.in_(("conversation.taken_back", "conversation.resolved")), Event.actor == "agent"),
            )
            .order_by(Event.id.desc())
            .limit(1)
        ).one_or_none()
        reason = last.detail.get("reason") if last and last.kind == "conversation.taken_back" else None
        return reason if reason in OWED else None

    def _has_it(self, session: Session, conv: Conversation, p: Parsed, booked: dict[str, Any] | None):
        """They have the parcel. On the booked day, or once the desk has finished the case, that
        is the end of it. Otherwise the TMS does not know, and a person checks: no new delivery."""
        as_planned = conv.state == "resolved" and booked and booked["date"] <= ist_now(self.clock).date()
        if as_planned or conv.state == "closed":
            return "anything_else", {"lead": [("welcome" if p.message.has("thanks") else "heard", {})]}, None
        self._clear_proposal(session, conv, reason="says_arrived")
        self._escalate(session, conv, "says_arrived")
        return "handoff", {"lead": [("heard", {})]}, None

    def can_go_on(self, session: Session, conv: Conversation) -> bool:
        """Whether Relay may talk with a customer whose case is with the team, when they or an
        operator want that. Not while a change is in doubt, and not where Relay cannot help."""
        reason = conv.escalation_reason or ""
        needs_person = reason in (*WRITE_REASONS, "duplicate_write_blocked", "reason_not_automated_yet") or reason.startswith("unsupported_language")
        return not needs_person and not self._unsettled(session, conv)

    def back_to_team(self, session: Session, conv: Conversation) -> None:
        """A call ended and settled nothing: whoever waited for a person still does."""
        owed = self._owed(session, conv)
        if owed:
            self._escalate(session, conv, owed, quiet=conv.state in ACTIVE_STATES)

    def call_not_made(self, session: Session, conv: Conversation) -> None:
        """The call they asked for rang nowhere, because the app was closed: a person gets back to them."""
        if self._can_message(conv) and conv.state in (*ACTIVE_STATES, "resolved"):
            self._escalate(session, conv, "requested_agent")
            self._say(session, conv, "handoff")

    def _back_to_booking(self, session: Session, conv: Conversation) -> None:
        """A change beside the booking was dropped. Whoever waits for a person still does."""
        self._beside_a_booking(session, conv)
        conv.state, conv.unclear_count = "resolved", 0
        owed = self._owed(session, conv)
        if owed:
            self._escalate(session, conv, owed)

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
        conv.draft = draft
        if was not in ACTIVE_STATES:
            self._resume(session, conv)
            return
        conv.state, conv.escalation_reason, conv.unclear_count = was, None, 0

    def _with_team(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed):
        """The team has the case. The customer hears what Relay can tell from the
        shipment itself and what they can do now, never the same sentence twice in
        a row. Once a person has answered, that person goes on."""
        if self._person_spoke_last(session, conv):
            return None, {}, None
        topic, booked, last = questions.topic(p), self._booking(session, conv), last_said(session, conv.id)
        if questions.came(p):
            return "with_team" if last not in ("with_team", "handoff") else "with_team_again", {"lead": [("heard", {})]}, None
        first, lead = {}, []
        if booked and (topic in ("time", "where") or p.soon):
            lead = [*([("soon", {})] if p.soon else []), self._booking_line(booked)]
        elif topic in questions.KNOWN and not (topic == "greeting" and self._just_greeted(session, conv)):
            answer = self._reply_to(session, conv, ndr, topic)
            first, lead = ({"first": answer}, []) if answer[0] == "courier_known" else ({}, [answer])
        plain = p.no or topic in (*questions.SMALL_TALK, "again")  # nothing is asked: only who answers next
        settled = conv.escalation_reason not in (*WRITE_REASONS, "duplicate_write_blocked", "reason_not_automated_yet", "says_arrived")
        if settled and not plain and not self._unsettled(session, conv) and self._can_book(session, conv, ndr):
            if last != "with_team_day":
                return "with_team_day", {**first, "lead": lead}, None
            return "when", {**first, "lead": [*lead, ("with_team_again", {})]}, None
        return "with_team" if last not in ("with_team", "handoff") else "with_team_again", {**first, "lead": lead}, None

    def _in_their_language(self, session: Session, conv: Conversation, booked: dict[str, Any] | None):
        """"Telugu lo cheppandi": Relay's open question once more, in Telugu."""
        if conv.state in ACTIVE_STATES:
            return self._open_question(session, conv)
        return (*self._booking_line(booked), None) if booked else ("anything_else", {}, None)

    def private_values(self, ndr: Ndr) -> tuple[str, ...]:
        """The name, phone and address on record, to be kept from any model."""
        return tuple(_values(self.vault.decrypt_json(ndr.pii_enc))) if ndr.pii_enc else ()

    def _let_model_read(self, session: Session, conv: Conversation, ndr: Ndr, text: str, *, aside: bool = False) -> None:
        """Stops this turn to ask the model, when it may see the message. `aside`: the
        rules have read it, and the model may only add a kind sentence."""
        if not self.settings.language_models:
            return
        private = self.private_values(ndr)
        if model.shareable(text, private) is None:
            return
        earlier = session.scalars(
            select(Message.text).where(Message.conversation_id == conv.id, Message.actor == "customer").order_by(Message.id.desc()).offset(1).limit(3)
        ).all()
        chat = situation.describe(conv, ndr, self._booking(session, conv), ist_now(self.clock))
        name = languages.supported()[conv.language].name if conv.language in languages.supported() else "English"
        raise _AskModel(model.Asked(text, name, chat, tuple(reversed(earlier)), private, aside))

    @staticmethod
    def _tells_more(p: Parsed, said: bool = False) -> bool:
        """The rules read it, and the customer also complains or tells a long story. What
        Relay answers kindly by itself (questions.feeling) needs no model and no waiting,
        unless it was `said` a moment ago."""
        m = p.message
        told = said or any(m.has(name) for name in ("complaint", "unhappy", "frustration"))
        if (questions.feeling(m) and not said) or p.yes or (questions.asks(m) and not told) or intents.intent(p) in ("close_politely", "no_promise", "redirect"):
            return False
        return len([word for word in m.words if word != ","]) >= (4 if told else 10)

    def _opened(self, session: Session, conv: Conversation, key: str, values: dict[str, Any], opening: str) -> dict[str, Any]:
        """The values for `_say`, with the model's sentence in front when it is fit to be shown."""
        lead = list(values.get("lead", ()))
        if key not in OPENS or any(name in OPENS_ITSELF for name, _ in lead) or "first" in values:
            return values
        last = select(Message.text).where(Message.conversation_id == conv.id, Message.actor == "bot").order_by(Message.id.desc()).limit(1)
        said = checked(opening, conv.language or "en", ist_now(self.clock), session.scalar(last) or "")
        if said is None:
            return values
        return {**values, "lead": [(name, given) for name, given in lead if name not in SAID_BETTER], "opening": said}

    def _kind_said(self, session: Session, conv: Conversation, p: Parsed) -> bool:
        """Relay's last message already had the kind sentence for what they tell now."""
        felt = questions.feeling(p.message)
        if felt is None:
            return False
        last = select(Message.text).where(Message.conversation_id == conv.id, Message.actor == "bot").order_by(Message.id.desc()).limit(1)
        return templates.render(questions.FEELINGS[felt], conv.language, ist_now(self.clock)) in (session.scalar(last) or "")

    def _kindly(self, session: Session, conv: Conversation, p: Parsed, key: str, values: dict[str, Any]) -> dict[str, Any]:
        """"My mother is in hospital, come on Saturday": a kind word first, then the question.
        Said once, not again to the next message about the same."""
        felt, lead = questions.feeling(p.message), list(values.get("lead", ()))
        returning = conv.workflow in ("refusal", "rto") or key == "confirm_rto_booked"
        if felt is None or key not in OPENS or "first" in values or (felt == "special" and returning):
            return values
        kind = questions.FEELINGS[felt]
        lead = [(name, given) for name, given in lead if name not in (*SAID_BETTER, kind)]
        return {**values, "lead": lead if self._kind_said(session, conv, p) else [(kind, {}), *lead]}

    @staticmethod
    def _nothing_read(p: Parsed, beside_the_language: bool = False) -> bool:
        """The rules found nothing in the message, or nothing but the language they ask for."""
        said = (
            p.yes, p.no, p.has_fields, p.date_negated, p.slot_unavailable, p.past_day, p.changes, p.day_any, p.slot_any, p.other_time,
            p.message.has("sooner_later"),
        )
        if any(said) or intents.intent(p) is not None or (p.speak and not beside_the_language):
            return False
        return beside_the_language or (questions.topic(p) in (None, "other") and not questions.came(p))

    def _ask_model(self, conversation_id: str, ask: _AskModel) -> model.Reading:
        """What the model makes of the message, with no transaction open while it thinks."""
        with self.sf.begin() as session:
            session.execute(select(func.pg_advisory_xact_lock(MODEL_LOCK)))
            conv = session.get(Conversation, conversation_id)
            now = self.clock.now()
            resting = models_resting(session, now)
            if conv is None or resting >= set(self.settings.language_models) or not self._within_limits(session, conv, now):
                return NOTHING_HEARD
            ctx = self._ctx(conv)
            audit.record(session, self.clock, kind="model.asked", **ctx)
        reading = model.read(self.settings, ask.asked, resting, transport=self.model_transport)
        with self.sf.begin() as session:
            audit.record(
                session, self.clock, kind="model.read", understood=reading.says, tokens=reading.tokens, ms=reading.ms,
                problem=reading.problem, tried=[list(one) for one in reading.tried], waits=reading.waits, offered=bool(reading.opening), **ctx,
            )
        return reading

    def _within_limits(self, session: Session, conv: Conversation, now: datetime) -> bool:
        """Reads are counted, for one chat and for all of them, over 24 hours."""
        today = select(func.count()).select_from(Event).where(Event.kind == "model.asked", Event.created_at > now - timedelta(hours=24))
        limit = self.settings.model_daily_limit
        if session.scalar(today.where(Event.conversation_id == conv.id)) >= MODEL_READS_PER_CHAT:
            return False
        if conv.channel == "demo":  # open to anyone, so it gets half
            limit //= 2
            today = today.join(Conversation, Event.conversation_id == Conversation.id).where(Conversation.channel == "demo")
        return session.scalar(today) < limit

    @staticmethod
    def _topic(conv: Conversation, parsed: Parsed, text: str) -> str | None:
        """What an ordinary question or greeting is about, unless the message
        answers Relay: "yes, thanks" confirms, "behind temple where bus stops"
        is part of an address."""
        topic = questions.topic(parsed)
        told = topic in (*questions.REMARKS, "note") and conv.workflow != "address"
        if topic is None or (any(c.isdigit() for c in text) and not told):  # "I leave for work at 9" is told, not asked
            return None
        if topic == "again":  # "yes, tell me" agrees to nothing
            return topic
        asked = questions.asks(parsed.message)
        if topic in questions.SMALL_TALK:
            answers = parsed.no or (parsed.yes and conv.state == "awaiting_confirmation")
            return None if answers else topic  # "ok thanks" with nothing to agree to is thanks
        if topic in questions.REMARKS:
            return None if conv.state == "awaiting_confirmation" and (parsed.yes or parsed.no) else topic
        if topic == "note":  # "yes, and leave it with security" is a yes
            agreed = parsed.yes and conv.state == "awaiting_confirmation" and questions.agrees_first(parsed.message)
            return None if agreed else topic
        if conv.workflow == "address" and not asked and (topic == "other" or len(text.split()) > 4) and not questions.says_nobody_came(parsed.message):
            return None
        if topic == "other":  # nothing Relay can answer; a yes or no in it still counts
            return topic if asked and not (parsed.yes or parsed.no) else None
        return topic

    def _answer(self, session: Session, conv: Conversation, ndr: Ndr, topic: str, disputed: bool = False):
        """Answer from the shipment's own facts, then repeat the open question,
        so that a yes or a day still fits. Asked twice, a person answers."""
        draft = dict(conv.draft or {})
        told = list(draft.get("told", ()))
        if disputed:
            self._record_dispute(session, conv)
        if disputed and topic in told and "disputed" not in told:
            # "nobody called me", then "I was home all day": the reason was given, nothing was asked
            conv.draft = {**draft, "told": [*told, "disputed"]}
            key, values, _ = self._open_question(session, conv)
            return key, {**values, "lead": [("sorry", {})]}, None
        unclear, patience = topic in ("other", "confused", "unhappy"), MAX_UNCLEAR
        if topic == "again" or (topic == "wait" and conv.workflow == "address"):
            call = self.calls.open(session, conv.id)
            unclear = call is None or call.status != "live"  # a chat can be read again, and a bad line is nobody's fault
            patience += conv.workflow == "address"  # which takes longer to write
        if topic in told or (unclear and conv.unclear_count + 1 >= patience):
            self._escalate(session, conv, "asked_again" if topic in told else "not_understood")
            return "handoff", {}, None
        if topic == "days" and (conv.workflow or "reattempt") == "reattempt":
            return "ask_both", {}, None
        if unclear:
            conv.unclear_count += 1
        elif topic not in (*questions.SMALL_TALK, *questions.REMARKS, "note", "again"):
            conv.draft = {**draft, "told": [*told, topic]}
        if topic in ("confused", "again"):  # said once more, in full
            waiting = conv.state == "awaiting_confirmation" or (conv.workflow or "reattempt") != "reattempt"
            return self._open_question(session, conv) if waiting else ("ask_both", {}, None)
        key, values, _ = self._open_question(session, conv)
        if topic == "greeting" and self._just_greeted(session, conv):
            return key, values, None
        lead = self._reply_to(session, conv, ndr, topic)
        if lead[0] == "courier_known":  # names a person: a message of its own
            return key, {**values, "first": lead}, None
        if (lead[0], key) == ("already_booked", "confirm_rto_booked"):  # the question says it
            return key, values, None
        return key, {**values, "lead": [("noted", {}), lead] if self._claims_paid(topic, lead) else [lead]}, None

    @staticmethod
    def _claims_paid(topic: str, answer: tuple[str, dict[str, Any]]) -> bool:
        """"I already paid", while the TMS still has cash to collect: Relay says
        that the team sees the message and what the order shows, and decides nothing."""
        return topic == "paid" and answer[0] == "pay_cod"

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
        leads = [("noted", {}), lead] if self._claims_paid(topic, lead) else [lead]
        extra = {"first": lead} if lead[0] == "courier_known" else {"lead": leads}
        return key, {**values, **extra}, None

    def _reply_to(self, session: Session, conv: Conversation, ndr: Ndr, topic: str) -> tuple[str, dict[str, Any]]:
        if topic in ("amount", "paid") and session.scalar(
            select(Action.id).where(
                Action.ndr_pk == ndr.id, Action.kind == "prepaid", Action.status.in_(("acknowledged", "verified"))
            )
        ):
            return "done_prepaid", {}
        booked = self._booking(session, conv) if topic in ("time", "where") else None
        if booked:
            return self._booking_line(booked)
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
        self._drop_passed(session, conv)  # also for "he did not call me": that "no" is none to the offer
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
            return self._question(session, conv, "prepaid" if flow == "prepaid" else "rto")
        asked = last_said(session, conv.id)
        if asked in FLOW_QUESTIONS[flow]:
            return asked, {}, None
        sealed = (conv.draft or {}).get("sealed") if flow == "address" else None
        missing = address_fields("", self.vault.decrypt_json(sealed), None)[1] if sealed else None
        return missing or FLOW_QUESTIONS[flow][0], {}, None

    def _address_first(self, session: Session, conv: Conversation) -> tuple[str, dict[str, Any], None]:
        """A day or a time while the address is still open: heard, and the address is asked
        for again. Never twice in the same words, and not without end."""
        conv.unclear_count += 1
        if conv.unclear_count > MAX_UNCLEAR:
            self._escalate(session, conv, "not_understood")
            return "handoff", {}, None
        key, values, _ = self._open_question(session, conv)
        return key, {**values, "lead": [("heard", {})]} if conv.unclear_count % 2 else values, None

    def _question(self, session: Session, conv: Conversation, kind: str) -> tuple[str, dict[str, Any], None]:
        """The yes-or-no question for a return or for prepaid. A return names the booking it ends."""
        booked = self._booking(session, conv) if kind == "rto" else None
        return ("confirm_rto_booked", booked, None) if booked and not self._is_over(booked) else ("confirm_" + kind, {}, None)

    @staticmethod
    def _summary(fields: dict[str, Any]) -> str:
        return ", ".join(place.as_sent(fields).values())

    @staticmethod
    def _new_request(parsed: Parsed) -> bool:
        """After a case is finished: "thanks" needs nobody, a request or a question does."""
        asks = intents.intent(parsed) in ("handoff", "address", "prepaid", "rto") or questions.asks(parsed.message)
        topic = questions.topic(parsed)
        told = topic is None and not parsed.yes and len(parsed.message.words) >= 3  # "link nahi aaya"
        return asks or told or parsed.has_fields or topic not in (None, "note", "again", *questions.SMALL_TALK)

    @staticmethod
    def _corrects_address(conv: Conversation, parsed: Parsed) -> bool:
        """"yes, near the temple": part of an address, not doubt about it."""
        return conv.workflow == "address" and any(
            parsed.message.has(name) for name in ("place_near", "place_by", "place_beside", "place_side", "place_words", "place_house")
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
        return ("confirm_address", kwargs, None) if kind == "address" else self._question(session, conv, kind)

    def _kept_address(self, conv: Conversation, ndr: Ndr, p: Parsed, text: str) -> dict[str, Any] | None:
        """The address on the order with the parts that this message corrects, {} when all
        of it stands, and None when the message says nothing about it (kept_fields in address.py)."""
        order = (self.vault.decrypt_json(ndr.pii_enc) if ndr.pii_enc else {}).get("address") or {}
        # A corrected address that is up for a yes is no longer the one on the order.
        reads = conv.state in ("opened", "collecting") or (conv.state == "awaiting_confirmation" and conv.workflow != "address")
        if not reads or not all(order.get(part) for part in ("line1", "city", "pincode")):
            return None
        sealed = (conv.draft or {}).get("sealed") if conv.workflow == "address" else None
        known = self.vault.decrypt_json(sealed) if sealed else {}
        m = p.message
        return kept_fields(text, known, order, intents.keeps_address(m), begun=conv.workflow == "address", moved=m.has("place_new"))

    def _takes_place_back(self, conv: Conversation, ndr: Ndr, p: Parsed) -> bool:
        """They named another place, and now the one on the order is right after all."""
        if conv.workflow != "address" or ndr.reason_code == "ADDRESS_ISSUE" or conv.state not in ("collecting", "awaiting_confirmation"):
            return False
        sealed = (conv.draft or {}).get("sealed")
        given = {"line1", "landmark", "pincode"} & {*(self.vault.decrypt_json(sealed) if sealed else ())}
        offered = conv.state == "awaiting_confirmation"
        return (offered or not given) and intents.takes_place_back(p, offered=offered)

    def _address_stands(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed):
        """"The address is right, nobody came": there is nothing to correct, so the way
        on is a new delivery to the same address. The desk sees what the customer says."""
        audit.record(session, self.clock, kind="address.stands", **self._ctx(conv))
        missed = p.message.has("nobody_came") or questions.says_nobody_came(p.message)
        if missed:
            self._record_dispute(session, conv)
        timed = p.has_fields or p.other_time or p.slot_any or p.day_any or p.soon
        also = None if timed else self._next_wish(session, conv)
        if not also:
            conv.workflow, conv.state, conv.draft, conv.unclear_count = "reattempt", "collecting", {}, 0
        key, values, action_id = also or (self._decide(session, conv, ndr, p) if timed else ("ask_both", {}, None))
        return key, {**values, "lead": [*([("sorry", {})] if missed else []), ("same_address", {})]}, action_id

    def _record_dispute(self, session: Session, conv: Conversation) -> None:
        """The courier noted an attempt, the customer says nobody came. The desk sees it, once."""
        if not session.scalar(select(Event.id).where(Event.conversation_id == conv.id, Event.kind == "attempt.disputed").limit(1)):
            audit.record(session, self.clock, kind="attempt.disputed", **self._ctx(conv))

    def _address(self, session, conv, ndr, parsed, text, kept=None):
        """`kept`: the address read from "the rest is right, only the PIN code is ..."."""
        from relay.integrations.tms.client import TmsError, TmsNotSent, TmsRateLimited, TmsUnavailable

        if not self._permitted(session, conv, ndr, "address"):
            return "handoff", {}, None
        fields = self.vault.decrypt_json(conv.draft["sealed"]) if "sealed" in conv.draft else {}
        confirming = conv.state == "awaiting_confirmation"
        if confirming and self._says_yes(parsed, "address") and (parsed.has_fields or not any(c.isdigit() for c in text)):
            if last_said(session, conv.id) in YES_OR_NO:
                return self._enqueue(session, conv, ndr, "address", {"sealed": conv.draft["sealed"]})
            return self._offer_address(session, conv, fields)
        conv.state = "collecting"
        if confirming and parsed.no and len(text.split()) == 1:
            conv.draft = {}
            return "address", {}, None
        original = self.vault.decrypt_json(ndr.pii_enc) if ndr.pii_enc else {}
        city = (original.get("address") or {}).get("city")
        known, (fields, missing) = fields, address_fields("", kept, None) if kept else address_fields(text, fields, city)
        conv.draft = {"sealed": self.vault.encrypt_json(fields)}
        if missing:
            nothing_new = fields == (known or {"city": city})
            conv.unclear_count = conv.unclear_count + 1 if nothing_new else 0
            if conv.unclear_count > MAX_UNCLEAR:  # asked often enough
                self._escalate(session, conv, "not_understood")
                return "handoff", {}, None
            aside = nothing_new and conv.unclear_count == 1 and (parsed.has_fields or intents.pays_online(parsed))
            return missing, {"lead": [("heard", {})]} if aside else {}, None  # "I'll pay online": that waits
        try:
            with self.tms_for_tenant(session.get(Tenant, conv.tenant_id)) as client:
                result = client.check_pincode(fields["pincode"])
            if not isinstance(result, dict) or "serviceable" not in result:
                return "pin_wait", {}, None
            if result.get("valid", True) is not True or result["serviceable"] is not True:
                fields.pop("pincode")
                conv.draft = {"sealed": self.vault.encrypt_json(fields)}
                return "pin", {}, None
        except TmsRateLimited as limit:
            if limit.retry_after <= _PATIENCE.get():
                raise _TmsSaysWait(limit.retry_after) from None
            return "pin_wait", {}, None
        except (TmsUnavailable, TmsNotSent):
            if _PATIENCE.get():
                raise _TmsSaysWait(3) from None
            return "pin_wait", {}, None
        except (TmsError, TenantKeyExpired, ValueError):
            return "pin_wait", {}, None
        return self._offer_address(session, conv, fields)

    def _at_the_place(self, session, conv, ndr, parsed, text, spot):
        """A shared position, a DIGIPIN or a map link is part of an address, whatever
        Relay asked. The address the order has is kept, unless it was the problem."""
        known = {}
        if conv.workflow != "address" or conv.state not in ACTIVE_STATES:
            wish = "change my address"
            answer = self._route(session, conv, ndr, parse(wish, ist_now(self.clock), "en"), wish, NOTHING_HEARD)
            if conv.workflow != "address" or conv.state != "collecting":
                return answer  # a person has the case, or the parcel is on its way back
            if ndr.reason_code != "ADDRESS_ISSUE" and ndr.pii_enc:
                kept = self.vault.decrypt_json(ndr.pii_enc).get("address") or {}
                known = {name: kept[name] for name in ("line1", "landmark", "city", "pincode") if kept.get(name)}
        if spot:
            fields = known or (self.vault.decrypt_json(conv.draft["sealed"]) if "sealed" in (conv.draft or {}) else {})
            conv.draft = {"sealed": self.vault.encrypt_json({**fields, "digipin": spot})}
            audit.record(session, self.clock, kind="address.place_shared", **self._ctx(conv))
        key, values, action_id = self._address(session, conv, ndr, parsed, text)
        if key in FLOW_QUESTIONS["address"]:
            values = {**values, "lead": [("got_place" if spot else "no_links", {})]}
        return key, values, action_id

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
            # "Not today, tomorrow" leaves one of them.
            named = (today + timedelta(days=1),) if today.isoformat() in not_on else (today, today + timedelta(days=1))
            readings = [d for d in named if check_booking(d, None, now) is None]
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
        turned_down = draft.pop("turned_down", None)
        if turned_down and p.slot and p.date is None and not p.past_day and p.slot != turned_down[1]:
            # "Saturday morning?" - "no" - "evening": the same day, asked for again
            day = date.fromisoformat(turned_down[0])
            if turned_down[0] not in not_on and check_booking(day, p.slot, now) is None:
                p.date = day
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
            if p.soon and not (p.yes or p.no or p.changes):  # "fast": the offer stands
                return "reconfirm", {"date": conv.proposal_date, "slot": conv.proposal_slot, "lead": [("soon", {})]}, None
            if p.no or p.changes or {conv.proposal_date, conv.proposal_slot} & set(p.excludes):
                day, slot = conv.proposal_date, conv.proposal_slot
                self._clear_proposal(session, conv, reason="customer_declined")
                conv.state = "collecting"
                conv.draft = {"not_on": not_on} if not_on else {}
                # "Not in the morning" rejects just the slot. Ask about the
                # remaining times on that day and require a fresh confirmation.
                if (
                    day and slot in p.excludes and all(v in SLOTS for v in p.excludes)
                    and day.isoformat() not in not_on and check_booking(day, None, now) is None
                    and any(s not in without for s in open_slots(day, now))
                ):
                    conv.draft = {**conv.draft, "date": day.isoformat(), "without": without}
                    return self._ask(session, conv)
                if day and not p.excludes:
                    conv.draft = {**conv.draft, "turned_down": [day.isoformat(), slot]}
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
            told = {"lead": [("heard", {})]} if not p.date_negated and questions.tells(p) and not questions.only_refuses(p) else {}
            left = {d.isoformat() for d in eligible_dates(today, now)} - set(not_on)
            return "ask_both" if left else "too_far", told, None
        if p.yes:  # "yes" with nothing proposed yet: ask for what is missing
            return self._unclear(session, conv, None)
        return self._unclear(session, conv, "heard" if questions.tells(p) else "unclear")

    def _hand_over(self, session: Session, conv: Conversation, p: Parsed):
        """To a person, because the customer asked for one or has a complaint."""
        complaint = p.message.has("complaint")
        self._escalate(session, conv, "complaint" if complaint else "requested_agent")
        return "handoff", {"lead": [("sorry", {})]} if complaint else {}, None

    def _begins_change(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed, booked: dict[str, Any]) -> bool:
        """Cancel, a new address or prepaid beside a booked delivery. The TMS keeps
        one booking through each of them, so Relay may offer it for a yes."""
        aside = p.slot_unavailable or p.past_day or p.message.has("sooner_later") or self._leaves_it(p)
        return not aside and self._relay_can_change(session, conv, ndr, p, booked)

    @staticmethod
    def _leaves_it(p: Parsed) -> bool:
        """"leave it", "nahi rehne do": beside a booking this means that nothing should change."""
        m = p.message
        return m.only("leave_it_alone") or (m.has("leave_it") and not m.at("rto") - m.at("leave_it"))

    def _ends_change(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed, text: str, booked: dict[str, Any]):
        """A change was begun beside a booked delivery. The reply when this message
        drops it, or None when the message goes on with it."""
        flow, intent = conv.workflow, intents.intent(p)
        if flow != "address" or not any(c.isdigit() for c in text):  # digits are part of the address
            asked = conv.state == "awaiting_confirmation" if flow != "address" else last_said(session, conv.id) == "address"
            keeps = self._leaves_it(p) or (flow != "address" and intent == "recognised") or (p.no and asked and intent is None)
            other_time = self._names_other_time(p, booked) or p.date_negated or p.message.has("sooner_later")
            if keeps and not other_time and not self._is_over(booked):
                self._back_to_booking(session, conv)
                return "already_booked", {**booked, "lead": [("kept", {})]}, None
            if other_time or keeps or intent in ("handoff", "no_promise", "redirect", "close_politely"):
                self._back_to_booking(session, conv)
                if conv.state == "escalated" and intent != "handoff":
                    return self._with_team(session, conv, ndr, p)
                return self._after_booking(session, conv, ndr, p)
        p.date = p.slot = None  # the booked time said again, or a number in the address
        return None

    def _after_booking(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed):
        """The delivery is booked, or being booked. "Thanks" and "when will it
        come?" get the booking. Another day is for a person, because the TMS
        books a second attempt when one is sent."""
        booked = self._booking(session, conv) or {"date": conv.proposal_date, "slot": conv.proposal_slot}
        intent, last = intents.intent(p), last_said(session, conv.id)
        if intent == "handoff":
            return self._hand_over(session, conv, p)
        if intent == "no_promise":
            return "no_promise", {}, None
        if conv.state == "booking":
            return "still_confirming", booked, None
        if booked["date"] is None:
            return "anything_else", {}, None
        other_time = self._names_other_time(p, booked)
        topic = questions.topic(p)
        if topic == "note" and not (other_time or p.date_negated or p.changes or intent):
            return "noted", {}, None
        over = self._is_over(booked)
        if topic == "again":
            return (*self._booking_line(booked), None)
        if topic in ("thanks", "goodbye") and not (other_time or p.no or p.changes):
            said = over or last in ("booked", "already_booked")
            return ("welcome", {}, None) if said else ("already_booked", {**booked, "lead": [("welcome", {})]}, None)
        came = p.message.has("got_it") and not (p.no or p.message.has("not_before") or p.message.has("not_past") or questions.asks(p.message))
        if came and booked["date"] <= ist_now(self.clock).date():
            return "anything_else", {"lead": [("heard", {})]}, None
        knows = p.yes and last in ("booked", "already_booked")  # "ok", to the booking itself
        knows = knows and not (over and (intent or p.message.has("booking")))  # but not "book it again"
        if over and (other_time or p.has_fields or not (knows or topic in (*questions.SMALL_TALK, "about", "amount", "paid", "what", "courier"))):
            line = self._booking_line(booked)
            if self.ask_new_day(session, conv, ndr) is None:
                self._escalate(session, conv, "booked_day_passed")  # delivered, says the TMS, or this brand books no new attempts
                return "with_team", {"lead": [line]}, None
            key, values, action = self._decide(session, conv, ndr, p) if self._names_a_time(p) else ("ask_both", {}, None)
            if conv.state == "collecting":
                values = {**values, "lead": [line, ("sorry", {}), *values.get("lead", ())]}
            return key, values, action
        if self._leaves_it(p) and not other_time:
            return "already_booked", {**booked, "lead": [("kept", {})]}, None
        if intent == "prepaid" and not other_time and (self._is_paid(ndr) or "prepaid" in self._live_kinds(session, conv)):
            return (*self._reply_to(session, conv, ndr, "amount"), None)
        ruled_out = p.no or p.date_negated or p.slot_unavailable or p.past_day or p.message.has("sooner_later")
        if other_time or ruled_out or p.changes or intent in ("rto", "address", "prepaid"):
            self._escalate(session, conv, "change_after_booking")
            return "change_after_booking", booked, None
        told = list((conv.draft or {}).get("told", ()))
        if p.soon and not p.yes:
            if "soon" in told:  # it matters to them: a person looks
                self._escalate(session, conv, "change_after_booking")
                return "change_after_booking", booked, None
            conv.draft = {**(conv.draft or {}), "told": [*told, "soon"]}
            return "already_booked", {**booked, "lead": [("soon", {})]}, None
        if topic in ("about", "amount", "paid", "what", "courier", "why"):
            if topic in told:
                self._escalate(session, conv, "asked_again")
                return "handoff", {}, None
            conv.draft = {**(conv.draft or {}), "told": [*told, topic]}
            said, facts = self._reply_to(session, conv, ndr, topic)
            return said, {**facts, "lead": [("noted", {})]} if self._claims_paid(topic, (said, facts)) else facts, None
        if not (p.yes or p.has_fields or topic in questions.SMALL_TALK):
            conv.unclear_count = (conv.unclear_count or 0) + 1
            if conv.unclear_count > 1:  # the booking did not answer them
                self._escalate(session, conv, "wrote_again")
                return "handoff", {}, None
            if topic == "other" and questions.asks(p.message):
                return "already_booked", {**booked, "lead": [("cant_answer", {})]}, None
        elif last in ("booked", "already_booked") and not p.has_fields:  # "ok": they know the day
            greets = topic == "greeting" and not self._just_greeted(session, conv)
            return "anything_else", {"lead": [("hello", {})] if greets else []}, None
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
        if self._booking(session, conv):
            return  # the day and the slot are those of the booking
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

    def _drop_passed(self, session: Session, conv: Conversation, *, declined: bool = False) -> None:
        """A day or slot that can no longer be booked is not offered again when the
        customer comes back later. What still holds of their choice is kept. With
        `declined`, the offer stays for their "no" to answer."""
        if (conv.workflow or "reattempt") != "reattempt" or self._booking(session, conv):
            return
        now = ist_now(self.clock)
        draft = dict(conv.draft or {})
        if "date" in draft:
            issue = check_booking(date.fromisoformat(draft["date"]), draft.get("slot"), now)
            if issue and issue != "slot_passed":
                del draft["date"]
            if issue == "slot_passed" or (issue and "any" in draft):
                draft.pop("slot", None)
            conv.draft = draft
        day, slot = conv.proposal_date, conv.proposal_slot
        if conv.state == "awaiting_confirmation" and day and check_booking(day, slot, now) and not declined:
            self._clear_proposal(session, conv, reason="offer_passed")
            conv.state = "collecting"

    def _unclear(self, session: Session, conv: Conversation, lead: str | None):
        """Ask the open question again, with `lead` in front of it."""
        conv.unclear_count += 1
        if conv.unclear_count >= MAX_UNCLEAR:
            self._escalate(session, conv, "not_understood")
            return "handoff", {}, None
        self._drop_passed(session, conv)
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

    def _escalate(self, session: Session, conv: Conversation, reason: str, *, quiet: bool = False) -> None:
        if quiet:  # no reply came: they may still answer the open question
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
        if action.status == "cancelled" and action.last_error == "slot_expired":
            if conv.state == "booking" and self._can_message(conv):
                self._clear_proposal(session, conv, reason="slot_expired")
                conv.state, conv.workflow, conv.draft = "collecting", "reattempt", {}
                self._say(session, conv, "ask_both", action_id=action.id)
                self._schedule_followup(session, conv, session.get(Ndr, conv.ndr_pk), self.clock.now())
            return
        if action.status in ("acknowledged", "verified"):
            if action.status == "acknowledged" and action.escalated:
                # The TMS returned 2xx but the write never appeared in the
                # timeline: an operator must check it, so the case goes to the desk.
                if not conv.opted_out and conv.state != "escalated":
                    self._escalate(session, conv, "write_not_in_timeline")
            elif not conv.opted_out and (conv.state == "booking" or self._waits_for_write(conv)):
                owed, waits = self._owed(session, conv), (conv.draft or {}).get("next")
                conv.state, conv.unclear_count = "resolved", 0
                if action.kind in ("address", "prepaid"):
                    self._beside_a_booking(session, conv)
                if waits:
                    conv.draft = {**(conv.draft or {}), "next": waits}
                if owed == "complaint" or (owed in ("change_after_booking", BOOKED_ELSEWHERE) and action.kind not in ("rto", "reattempt")):
                    self._escalate(session, conv, owed)  # the change does not answer it
                else:
                    audit.record(session, self.clock, kind="conversation.resolved", action_id=action.id, **ctx)
            if (action.evidence or {}).get("rival") and not conv.opted_out and conv.state != "escalated":
                self._escalate(session, conv, BOOKED_ELSEWHERE)  # the TMS now has two: a person removes one
            if not action.customer_notified:
                action.customer_notified = True
                if self._can_message(conv):
                    self._tell_outcome(session, conv, action)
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
            standing = (action.evidence or {}).get("standing") if action.status == "failed" else None
            if standing:
                reason = BOOKED_ELSEWHERE
            elif action.status == "failed" and (action.last_error or "").startswith(STALE_PREFIX):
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
                if standing and self._can_message(conv) and not by_desk:
                    day = date.fromisoformat(standing["date"])
                    self._say(session, conv, "change_after_booking", action_id=action.id, date=day, slot=standing["slot"])
                elif self._can_message(conv) and not by_desk:
                    self._say(
                        session,
                        conv,
                        "failed" if action.status == "failed" else "handoff",
                        action_id=action.id,
                    )

    def _tell_outcome(self, session: Session, conv: Conversation, action: Action) -> None:
        """What was changed or booked, and then the customer's other wish. That one is offered only
        while the customer's own turn waits for this outcome: a later yes may be older than the offer."""
        said, about = conv.state, {"action_id": action.id}
        if action.kind == "reattempt":
            self._say(session, conv, "booked", **about, date=date.fromisoformat(action.payload["date"]), slot=action.payload["slot"])
        next_day = self._ask_time_next(conv)
        also = self._next_wish(session, conv, action.kind) if said == "resolved" and _AWAITED.get() == action.id else None
        if action.kind != "reattempt":
            self._say(session, conv, "done_" + action.kind, **about, then=() if also else next_day)
        if also:
            key, values, _ = also
            self._say(session, conv, key, **about, **values)
        if also or conv.waiting_for_slot:
            ndr = session.get(Ndr, conv.ndr_pk)
            assert ndr is not None
            self._schedule_followup(session, conv, ndr, self.clock.now())

    def _beside_a_booking(self, session: Session, conv: Conversation) -> None:
        """After an address or payment change, made or dropped: go back to the
        delivery that is booked, or ask which day suits the customer when none is."""
        ndr = session.get(Ndr, conv.ndr_pk)
        assert ndr is not None
        booked = session.scalars(
            select(Action).where(Action.ndr_pk == ndr.id, Action.kind == "reattempt", Action.status.in_(LIVE_ACTION_STATUSES))
        ).first()
        if booked:
            conv.workflow, conv.draft = "reattempt", {k: v for k, v in (conv.draft or {}).items() if k == "told"}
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
        if not self._can_message(conv) or (conv.state not in ACTIVE_STATES and not conv.waiting_for_slot):
            conv.followup_due_at = None
            return None
        if not session.scalar(select(Ndr.id).where(Ndr.id == conv.ndr_pk, Ndr.id == latest_attempt())):
            conv.followup_due_at = None
            audit.record(session, self.clock, kind="message.suppressed", reason="newer_attempt", **self._ctx(conv))
            return None
        if timer and self.calls.open(session, conv.id):
            conv.followup_due_at = now + timedelta(minutes=1)  # they are talking
            return None
        conv.updated_at = now
        if self._booking(session, conv):  # a change was begun and left: the booking stands
            conv.followup_due_at = None
            self._back_to_booking(session, conv)
            return None
        if conv.reminder_count:
            conv.followup_due_at = None
            owed, made = self._owed(session, conv), ((conv.draft or {}).get("next") or {}).get("made")
            if made and not owed:  # the address or the payment is changed, only the other wish stayed open
                self._clear_proposal(session, conv, reason="no_reply")
                conv.workflow, conv.state, conv.draft = made, "resolved", {}
                return None
            self._escalate(session, conv, owed or "no_reply", quiet=True)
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
        self._drop_passed(session, conv)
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
        if (conv.state in ACTIVE_STATES or conv.waiting_for_slot) and self._can_message(conv):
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

        A write younger than 20 seconds, or one under a live lease, still
        belongs to the turn that is running it and is left alone."""
        now = self.clock.now()
        cutoff = now - timedelta(seconds=min(20, self.settings.eval_write_deadline_s))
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
        the time budget runs out, then answers by email and due notifications.
        Safe to run concurrently: claims use leases."""
        end = self.clock.now() + timedelta(seconds=budget_s) if budget_s is not None else None
        followups = self.followups()
        self.calls.expire()
        actions = 0
        while actions < max_actions and (end is None or self.clock.now() < end):
            if self.runner.run_once() is None:
                break
            actions += 1
        answers = self.alerts.read_answers(self._by_mail) if end is None or self.clock.now() < end else 0
        notices = 0
        while notices < 10 and (end is None or self.clock.now() < end):
            if not self.alerts.deliver(limit=1):
                break
            notices += 1
        return {"actions": actions, "followups": followups, "answers": answers, "notices": notices}

    def _by_mail(self, conversation_id: str, text: str, ref: str, seen: int | None = None) -> None:
        """An answer from the customer's mailbox: the same turn as in the chat."""
        with self.sf() as session:
            known = select(Message.id).where(Message.conversation_id == conversation_id, Message.client_ref == ref)
            if session.scalar(known) is not None:
                return  # read before, by this process or another
        self.handle_customer_message(conversation_id, text, channel="email", ref=ref, seen=seen)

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
                return self.take_over(session, conv, agent)
            call = self.calls.open(session, conv.id)
            if call and call.by == PERSON:
                self.calls.stop(session, conv, "handed_back")
            conv.human_takeover = False
            conv.followup_due_at = None
            conv.updated_at = self.clock.now()
            if not conv.opted_out:
                self._resume(session, conv)
            audit.record(session, self.clock, kind="conversation.released", actor="agent", agent=agent, **self._ctx(conv))

    def take_over(self, session: Session, conv: Conversation, agent: str) -> None:
        """Use the caller's locked conversation so the first reply and takeover commit together."""
        self.calls.stop(session, conv, "takeover")
        self._give_to(session, conv, agent)

    def _give_to(self, session: Session, conv: Conversation, agent: str) -> None:
        """The operator has the chat, and Relay is silent."""
        conv.human_takeover = True
        conv.followup_due_at = None
        conv.updated_at = self.clock.now()
        audit.record(session, self.clock, kind="conversation.takeover", actor="agent", agent=agent, **self._ctx(conv))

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
                if conv.workflow not in (None, "reattempt") or not conv.proposal_date:
                    return True
                key, values = self._booking_line({"date": conv.proposal_date, "slot": conv.proposal_slot})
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
                .where(Action.ndr_pk == conv.ndr_pk, Action.kind != "opt_out", Action.status.not_in(("failed", "cancelled", LAPSED)))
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
                if last.kind != "rto":
                    self._beside_a_booking(session, conv)
        ndr = session.get(Ndr, conv.ndr_pk)
        assert ndr is not None
        self._schedule_followup(session, conv, ndr, self.clock.now())

    # ------------------------------------------------------------------
    @staticmethod
    def _opened_last(session: Session, conv: Conversation) -> bool:
        """Whether Relay's last message began with a sentence of the model's."""
        sent = select(Event.detail).where(Event.conversation_id == conv.id, Event.kind == "message.sent")
        return bool((session.scalar(sent.order_by(Event.id.desc()).limit(1)) or {}).get("opened"))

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
        opening: str | None = None,
        in_call: bool = False,
        **kwargs: Any,
    ) -> str:
        """In the same message, `lead` is said first (an answer, then the open
        question) and `then` last (what was done, then the next question). The
        model's `opening` comes before all of it.
        During a call it is also read aloud; `in_call` when that call has just ended."""
        now = self.clock.now()
        aloud = english = None
        if text is None:
            not_on = (conv.draft or {}).get("not_on", ())

            def render(said: list[tuple[str, dict[str, Any]]], language: str | None) -> str:
                return " ".join(templates.render(k, language, ist_now(self.clock), **values) for k, values in said)

            def worded(name: str) -> tuple[list[tuple[str, dict[str, Any]]], str]:
                said = [(k, {"not_on": not_on, **values}) for k, values in (*lead, (name, kwargs), *then)]
                return said, render(said, conv.language)

            parts, text = worded(key)
            last = select(Message.text).where(Message.conversation_id == conv.id, Message.actor == "bot")
            before = session.scalar(last.order_by(Message.id.desc()).limit(1)) or ""
            if key in IN_OTHER_WORDS and (before == text or (before.endswith(text) and self._opened_last(session, conv))):
                key = IN_OTHER_WORDS[key]
                parts, text = worded(key)
            text = f"{opening} {text}" if opening else text
            if conv.language not in languages.READ_AS_IS:  # for the desk
                english = ("… " if opening else "") + render(parts, "en")
            call = self.calls.open(session, conv.id)
            if in_call or (call and call.status == "live"):
                aloud = spoken.reply(parts, conv.language, ist_now(self.clock), opening)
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
            english=english,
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
            **({"opened": True} if opening else {}),
            **self._ctx(conv),
        )

        return text

    @staticmethod
    def _can_message(conv: Conversation) -> bool:
        return not conv.opted_out and not conv.human_takeover

    @staticmethod
    def _ctx(conv: Conversation) -> dict[str, Any]:
        return {"tenant_id": conv.tenant_id, "ndr_pk": conv.ndr_pk, "conversation_id": conv.id}
