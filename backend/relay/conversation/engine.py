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
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from relay.conversation import templates
from relay.conversation.nlu import Parsed, parse
from relay.conversation.policy import check_booking, open_slots
from relay.core import audit
from relay.core.clock import Clock, ist_now
from relay.core.config import Settings
from relay.core.crypto import Vault
from relay.core.tenants import get_or_create_tenant
from relay.db.models import Action, Conversation, Message, Ndr, Tenant
from relay.ingestion.poller import upsert_ndr
from relay.integrations.tms.client import TmsClient
from relay.writeback.runner import SETTLED, ActionRunner

log = logging.getLogger("relay.engine")

REATTEMPT_REASONS = {"CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED"}
OPENERS = {"CUSTOMER_NOT_REACHABLE": "opener_not_reachable", "FUTURE_DELIVERY_REQUESTED": "opener_future"}
MAX_UNCLEAR = 3


class ConversationNotFound(Exception):
    pass


class NoOpenNdr(Exception):
    pass


def opening_language(preferred: str | None) -> str:
    # 'hi' customers open in Roman Hinglish (most northern customers reply in it);
    # the engine switches to Devanagari as soon as the customer writes in it.
    return {"hi": "hinglish", "ta": "ta", "en": "en"}.get(preferred or "", "en")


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
        self.runner = ActionRunner(
            sf,
            clock,
            tms_for_tenant,
            lease_seconds=settings.lease_seconds,
            max_attempts=settings.action_max_attempts,
            worker_id=worker_id,
            on_settled=self.on_action_settled,
        )

    # ------------------------------------------------------------------
    # conversation start
    # ------------------------------------------------------------------
    def start_conversation(self, tms_api_key: str, awb: str, *, channel: str = "eval") -> tuple[str, list[str]]:
        """Open (or return) the conversation for the current open NDR of `awb`.
        `channel` (eval | chat | voice) is recorded; behaviour is identical."""
        with self.sf.begin() as session:
            tenant = get_or_create_tenant(session, self.vault, self.clock, tms_api_key, self.settings.tenant_key_ttl_hours)
            session.expunge(tenant)
        with self.tms_for_tenant(tenant) as client:
            items = client.find_ndrs_by_awb(awb)
        candidates = [i for i in items if str(i.get("awb")) == awb and (i.get("status") in (None, "open"))]
        if not candidates:
            raise NoOpenNdr(awb)
        item = max(candidates, key=lambda i: (i.get("attempt_no") or 0, str(i.get("attempted_at") or "")))

        with self.sf.begin() as session:
            ndr, _ = upsert_ndr(session, self.vault, self.clock, tenant.id, item, source="lookup")
            conv_id = self._create_conversation(session, ndr, channel=channel)
            # A duplicate start may arrive after a STOP or a desk takeover.
            conv = session.get(Conversation, conv_id, with_for_update=True)
            assert conv is not None
            if not self._can_message(conv):
                return conv_id, []
            first = session.scalars(
                select(Message).where(Message.conversation_id == conv_id, Message.actor == "bot").order_by(Message.id)
            ).first()
            return conv_id, [first.text] if first else []

    def _create_conversation(self, session: Session, ndr: Ndr, *, channel: str = "chat") -> str:
        now = self.clock.now()
        language = opening_language(ndr.preferred_language)
        automated = ndr.reason_code in REATTEMPT_REASONS
        conv_id = "cnv_" + secrets.token_urlsafe(18)
        inserted = session.execute(
            insert(Conversation)
            .values(
                id=conv_id,
                tenant_id=ndr.tenant_id,
                ndr_pk=ndr.id,
                state="opened" if automated else "escalated",
                language=language,
                draft={},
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
        audit.record(session, self.clock, tenant_id=ndr.tenant_id, ndr_pk=ndr.id, conversation_id=conv_id,
                     kind="conversation.started", language=language, reason_code=ndr.reason_code)
        key = OPENERS.get(ndr.reason_code, "opener_other")
        self._say(session, conv, key, brand=ndr.brand or "Dellivery", tail=ndr.awb[-4:])
        if not automated:
            audit.record(session, self.clock, tenant_id=ndr.tenant_id, ndr_pk=ndr.id, conversation_id=conv_id,
                         kind="conversation.escalated", reason="reason_not_automated_yet")
        return conv_id

    # ------------------------------------------------------------------
    # customer messages
    # ------------------------------------------------------------------
    def handle_customer_message(self, conversation_id: str, text: str, *, channel: str | None = None) -> list[str]:
        """Process one customer turn from any channel; returns the bot replies.
        `channel` labels the stored message (defaults to the conversation's)."""
        action_id: uuid.UUID | None = None
        with self.sf.begin() as session:
            conv = session.get(Conversation, conversation_id, with_for_update=True)
            if conv is None:
                raise ConversationNotFound(conversation_id)
            ndr = session.get(Ndr, conv.ndr_pk)
            assert ndr is not None
            now = self.clock.now()
            parsed = parse(text, ist_now(self.clock))
            message = Message(conversation_id=conv.id, actor="customer", text=text,
                              language=parsed.language, channel=channel or conv.channel, created_at=now)
            session.add(message)
            session.flush()
            conv.last_customer_at = now
            conv.updated_at = now
            ctx = self._ctx(conv)
            audit.record(session, self.clock, kind="message.received", actor="customer", chars=len(text),
                         language=parsed.language, **ctx)

            if conv.opted_out:
                audit.record(session, self.clock, kind="message.suppressed", reason="opted_out", **ctx)
                return []
            if parsed.stop:
                action_id = self._opt_out(session, conv, ndr)
            elif conv.human_takeover:
                audit.record(session, self.clock, kind="message.suppressed", reason="human_takeover", **ctx)
                return []
            else:
                if parsed.language and parsed.language != conv.language:
                    audit.record(session, self.clock, kind="language.switched", previous=conv.language,
                                 current=parsed.language, **ctx)
                    conv.language = parsed.language
                key, kwargs, action_id = self._decide(session, conv, ndr, parsed)
                # Synchronous replies belong only to this turn. Another
                # confirmation may settle before this caller reads its response.
                if key:
                    return [self._say(session, conv, key, **kwargs)]

        if action_id is None:
            return []
        action = self.runner.run_until_settled(action_id, self.settings.eval_write_deadline_s)
        if action.kind == "reattempt" and action.status not in SETTLED and not action.escalated:
            self._pending_notice(conversation_id, action_id)

        with self.sf() as session:
            conv = session.get(Conversation, conversation_id)
            if conv is None or not self._can_message(conv):
                return []
            rows = session.scalars(
                select(Message.text).where(
                    Message.conversation_id == conversation_id,
                    Message.action_id == action_id,
                    Message.actor == "bot",
                ).order_by(Message.id)
            ).all()
            return list(rows)

    def _decide(self, session: Session, conv: Conversation, ndr: Ndr, p: Parsed) -> tuple[str | None, dict[str, Any], uuid.UUID | None]:
        now = ist_now(self.clock)
        today = now.date()
        state = conv.state
        if state == "resolved":
            booked = {"date": conv.proposal_date, "slot": conv.proposal_slot}
            if p.has_fields:
                self._escalate(session, conv, "change_after_booking")
                return "change_after_booking", booked, None
            return "already_booked", booked, None
        if state == "booking":
            return "still_confirming", {"date": conv.proposal_date, "slot": conv.proposal_slot}, None
        if state not in ("opened", "collecting", "awaiting_confirmation"):
            return None, {}, None

        draft = dict(conv.draft or {})
        if p.date_ambiguous:
            # "kal" just after midnight: the coming day or the day after?
            readings = [d for d in (today, today + timedelta(days=1)) if check_booking(d, None, now) is None]
            if p.slot:
                draft["slot"] = p.slot
            conv.draft = draft
            if len(readings) == 2:
                return "clarify_kal", {"today": readings[0], "tomorrow": readings[1]}, None
            if len(readings) == 1:
                # Only one reading is bookable (the other is a Sunday). Treat it as the
                # date; the proposal shows the absolute date and still needs a "yes".
                p.date, p.date_kind = readings[0], "relative"
            else:
                return "sunday", {}, None

        issue = None
        if p.date is not None:
            issue = check_booking(p.date, None, now)
            if issue:
                draft.pop("date", None)
            else:
                draft["date"] = p.date.isoformat()
        if p.slot:
            draft["slot"] = p.slot
        changed = (p.date is not None and issue is None) or p.slot is not None
        conv.draft = draft

        if issue:
            if state == "awaiting_confirmation":
                self._clear_proposal(session, conv, reason=f"customer_requested_{issue}")
            conv.state = "collecting"
            return issue, {}, None

        if state == "awaiting_confirmation" and not changed:
            if p.yes:
                return self._confirm(session, conv, ndr, now)
            if p.no:
                self._clear_proposal(session, conv, reason="customer_declined")
                conv.draft = {}
                conv.state = "collecting"
                return "declined", {}, None
            if p.slot_unavailable:
                return "slot_unavailable", {}, None
            return self._unclear(session, conv, "reconfirm", {"date": conv.proposal_date, "slot": conv.proposal_slot})

        if changed:
            if "date" in draft and "slot" in draft:
                day = date.fromisoformat(draft["date"])
                if check_booking(day, draft["slot"], now) == "slot_passed":
                    # e.g. "aaj subah" at 11:00: keep the day, ask for a slot still open
                    passed = draft.pop("slot")
                    conv.draft = draft
                    if state == "awaiting_confirmation":
                        self._clear_proposal(session, conv, reason="customer_requested_slot_passed")
                    conv.state = "collecting"
                    return "slot_passed", {"slot": passed, "slots": list(open_slots(day, now))}, None
                return self._propose(session, conv, day, draft["slot"])
            conv.state = "collecting"
            if "date" in draft:
                if p.slot_unavailable:
                    return "slot_unavailable", {}, None
                return "ask_slot", {"date": date.fromisoformat(draft["date"])}, None
            return "ask_date", {"slot": draft["slot"]}, None

        if p.slot_unavailable or p.hour_ambiguous:
            if "date" in draft:
                return ("slot_unavailable" if p.slot_unavailable else "ask_slot"), (
                    {} if p.slot_unavailable else {"date": date.fromisoformat(draft["date"])}), None
            return "slot_unavailable", {}, None
        if p.date_negated or p.no:
            conv.state = "collecting"
            return "ask_both", {}, None
        return self._unclear(session, conv, "fallback", {})

    def _propose(self, session: Session, conv: Conversation, day: date, slot: str):
        conv.proposal_version += 1
        conv.proposal_date = day
        conv.proposal_slot = slot
        conv.state = "awaiting_confirmation"
        conv.unclear_count = 0
        audit.record(session, self.clock, kind="proposal.created", version=conv.proposal_version,
                     date=day.isoformat(), slot=slot, **self._ctx(conv))
        return "propose", {"date": day, "slot": slot}, None

    def _confirm(self, session: Session, conv: Conversation, ndr: Ndr, now: datetime):
        ctx = self._ctx(conv)
        day, slot = conv.proposal_date, conv.proposal_slot
        assert day is not None and slot is not None
        issue = check_booking(day, slot, now)
        if issue:
            # e.g. confirmed after IST midnight, or after today's slot started:
            # the proposal is no longer allowed and is never sent
            audit.record(session, self.clock, kind="proposal.invalidated", version=conv.proposal_version,
                         reason=issue, **ctx)
            self._clear_proposal(session, conv, reason=f"revalidation_{issue}")
            conv.state = "collecting"
            if issue == "slot_passed":
                conv.draft = {"date": day.isoformat()}
                return issue, {"slot": slot, "slots": list(open_slots(day, now))}, None
            conv.draft = {"slot": slot}
            return issue, {}, None

        now = self.clock.now()
        action_id = uuid.uuid4()
        # The TMS echoes the note into the shipment timeline; the reference lets
        # reconciliation recognise this exact write after a lost response.
        reference = f"RL-{action_id.hex[:12]}"
        payload = {"date": day.isoformat(), "slot": slot,
                   "note": f"Customer confirmed by chat. Ref {reference}"}
        action = Action(
            id=action_id, tenant_id=conv.tenant_id, conversation_id=conv.id, ndr_pk=ndr.id, awb=ndr.awb, kind="reattempt",
            proposal_version=conv.proposal_version, idempotency_key=uuid.uuid4(), payload=payload,
            status="pending", attempt_count=0, next_attempt_at=now, created_at=now, updated_at=now,
        )
        try:
            with session.begin_nested():
                session.add(action)
                session.flush()
        except IntegrityError:
            # A live write already exists for this NDR: never create a second one.
            audit.record(session, self.clock, kind="action.duplicate_blocked", version=conv.proposal_version, **ctx)
            self._escalate(session, conv, "duplicate_write_blocked")
            return "handoff", {}, None
        audit.record(session, self.clock, kind="proposal.confirmed", version=conv.proposal_version, **ctx)
        audit.record(session, self.clock, kind="action.requested", action_id=action.id, action="reattempt",
                     idempotency_key=str(action.idempotency_key), payload={"date": payload["date"], "slot": slot},
                     **ctx)
        conv.state = "booking"
        return None, {}, action.id

    def _clear_proposal(self, session: Session, conv: Conversation, reason: str) -> None:
        if conv.proposal_date is not None:
            audit.record(session, self.clock, kind="proposal.withdrawn", version=conv.proposal_version,
                         reason=reason, **self._ctx(conv))
        conv.proposal_date = None
        conv.proposal_slot = None

    def _unclear(self, session: Session, conv: Conversation, key: str, kwargs: dict[str, Any]):
        conv.unclear_count += 1
        if conv.unclear_count >= MAX_UNCLEAR:
            self._escalate(session, conv, "not_understood")
            return "handoff", {}, None
        return key, kwargs, None

    def _escalate(self, session: Session, conv: Conversation, reason: str) -> None:
        conv.state = "escalated"
        conv.escalation_reason = reason
        audit.record(session, self.clock, kind="conversation.escalated", reason=reason, **self._ctx(conv))

    def _opt_out(self, session: Session, conv: Conversation, ndr: Ndr) -> uuid.UUID | None:
        """STOP: suppress first, then cancel unsent writes, then record the opt-out in the TMS."""
        ctx = self._ctx(conv)
        now = self.clock.now()
        conv.opted_out = True
        conv.state = "opted_out"
        audit.record(session, self.clock, kind="conversation.opted_out", **ctx)
        for action in session.scalars(
            select(Action).where(Action.ndr_pk == ndr.id, Action.kind == "reattempt").with_for_update()
        ):
            if action.status == "pending":
                action.status = "cancelled"
                action.settled_at = now
                action.next_attempt_at = None
                audit.record(session, self.clock, kind="action.cancelled", reason="customer_stop",
                             action_id=action.id, **ctx)
            elif action.status in ("in_flight", "uncertain", "acknowledged"):
                audit.record(session, self.clock, kind="stop.write_already_sent", status=action.status,
                             action_id=action.id, **ctx)
        opt = Action(
            tenant_id=conv.tenant_id, conversation_id=conv.id, ndr_pk=ndr.id, awb=ndr.awb, kind="opt_out",
            proposal_version=0, idempotency_key=uuid.uuid4(), payload={}, status="pending",
            attempt_count=0, next_attempt_at=now, created_at=now, updated_at=now,
        )
        try:
            with session.begin_nested():
                session.add(opt)
                session.flush()
        except IntegrityError:
            return None
        audit.record(session, self.clock, kind="action.requested", action_id=opt.id, action="opt_out",
                     idempotency_key=str(opt.idempotency_key), **ctx)
        return opt.id

    # ------------------------------------------------------------------
    # write outcomes (called by the runner inside its transaction)
    # ------------------------------------------------------------------
    def on_action_settled(self, session: Session, action: Action) -> None:
        if action.kind != "reattempt" or action.conversation_id is None:
            return
        conv = session.get(Conversation, action.conversation_id, with_for_update=True)
        if conv is None:
            return
        ctx = self._ctx(conv)
        if action.status in ("acknowledged", "verified"):
            if conv.state in ("booking", "escalated") and not conv.opted_out:
                conv.state = "resolved"
                audit.record(session, self.clock, kind="conversation.resolved", action_id=action.id, **ctx)
            if not action.customer_notified:
                action.customer_notified = True
                if self._can_message(conv):
                    self._say(session, conv, "booked", action_id=action.id, date=date.fromisoformat(action.payload["date"]),
                              slot=action.payload["slot"])
        elif action.status == "failed" or action.escalated:
            reason = "write_failed" if action.status == "failed" else "write_unconfirmed"
            if not conv.opted_out and conv.state != "escalated":
                self._escalate(session, conv, reason)
            if not action.customer_notified:
                action.customer_notified = True
                if self._can_message(conv):
                    self._say(session, conv, "failed" if action.status == "failed" else "handoff", action_id=action.id)

    def _pending_notice(self, conversation_id: str, action_id: uuid.UUID) -> None:
        with self.sf.begin() as session:
            conv = session.get(Conversation, conversation_id, with_for_update=True)
            action = session.get(Action, action_id)
            if conv is None or action is None or action.status in SETTLED or action.customer_notified:
                return
            if conv.state == "booking" and self._can_message(conv):
                self._say(session, conv, "pending", action_id=action_id)

    # ------------------------------------------------------------------
    # desk actions
    # ------------------------------------------------------------------
    def set_takeover(self, conversation_id: str, agent: str, active: bool) -> None:
        with self.sf.begin() as session:
            conv = session.get(Conversation, conversation_id, with_for_update=True)
            if conv is None:
                raise ConversationNotFound(conversation_id)
            conv.human_takeover = active
            conv.updated_at = self.clock.now()
            audit.record(session, self.clock, kind="conversation.takeover" if active else "conversation.released",
                         actor="agent", agent=agent, **self._ctx(conv))

    # ------------------------------------------------------------------
    def _say(self, session: Session, conv: Conversation, key: str, *,
             action_id: uuid.UUID | None = None, **kwargs: Any) -> str:
        now = self.clock.now()
        text = templates.render(key, conv.language, ist_now(self.clock), **kwargs)
        session.add(Message(conversation_id=conv.id, actor="bot", text=text, language=conv.language,
                            template=key, action_id=action_id, channel=conv.channel, created_at=now))
        conv.last_bot_at = now
        audit.record(session, self.clock, kind="message.sent", actor="bot", template=key,
                     language=conv.language, **self._ctx(conv))

        return text

    @staticmethod
    def _can_message(conv: Conversation) -> bool:
        return not conv.opted_out and not conv.human_takeover

    @staticmethod
    def _ctx(conv: Conversation) -> dict[str, Any]:
        return {"tenant_id": conv.tenant_id, "ndr_pk": conv.ndr_pk, "conversation_id": conv.id}
