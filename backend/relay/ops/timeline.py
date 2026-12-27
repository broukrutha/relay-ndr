"""Read models for the desk: what happened to a shipment, in order, with evidence."""

from __future__ import annotations

from typing import Any

from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from relay.core.clock import Clock
from relay.db.models import Action, Conversation, Event, Message, Ndr
from relay.ops.resolve import options
from relay.simulators.faketms.stored import AWB as TEST_AWB
from relay.writeback.runner import MOVED


def _ts(value) -> str | None:
    return value.isoformat() if value else None


def action_view(a: Action) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "kind": a.kind,
        "status": a.status,
        "escalated": a.escalated,
        "proposal_version": a.proposal_version,
        "idempotency_key": str(a.idempotency_key),
        "payload": {k: v for k, v in a.payload.items() if k in ("date", "slot", "note")},
        "attempts": a.attempt_count,
        "first_sent_at": _ts(a.first_sent_at),
        "last_attempt_at": _ts(a.last_attempt_at),
        "next_attempt_at": _ts(a.next_attempt_at),
        "last_error": a.last_error,
        "last_http_status": a.last_http_status,
        "evidence": a.evidence,
        "settled_at": _ts(a.settled_at),
        "created_at": _ts(a.created_at),
    }


def conversation_summary(conv: Conversation, ndr: Ndr, actions: list[Action]) -> dict[str, Any]:
    return {
        "conversation_id": conv.id,
        "tenant_id": conv.tenant_id,
        "workflow": conv.workflow,
        "reminders": conv.reminder_count,
        "waiting_for_slot": conv.waiting_for_slot,
        "state": conv.state,
        "language": conv.language,
        "human_takeover": conv.human_takeover,
        "opted_out": conv.opted_out,
        "escalation_reason": conv.escalation_reason,
        "proposal": {
            "version": conv.proposal_version,
            "date": conv.proposal_date.isoformat() if conv.proposal_date else None,
            "slot": conv.proposal_slot,
        },
        "shipment": {
            "awb": ndr.awb,
            "test_tms": ndr.awb.startswith(TEST_AWB),  # made in the demo's stand-in for the sandbox
            "ndr_id": ndr.ndr_id,
            "brand": ndr.brand,
            "reason_code": ndr.reason_code,
            "courier_remark": ndr.courier_remark,
            "attempt_no": ndr.attempt_no,
            "tms_status": ndr.tms_status,
            "attempted_at": _ts(ndr.attempted_at),
            "payment_mode": ndr.payment_mode,
            "cod_amount": ndr.cod_amount,
            "item": ndr.item,
            "preferred_language": ndr.preferred_language,
        },
        "actions": [action_view(a) for a in actions],
        "replied": conv.last_customer_at is not None,
        "created_at": _ts(conv.created_at),
        "updated_at": _ts(conv.updated_at),
    }


def conversation_view(session: Session, conv: Conversation, clock: Clock, *, scope, with_events: bool = True) -> dict[str, Any]:
    ndr = session.get(Ndr, conv.ndr_pk)
    assert ndr is not None
    messages = session.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)).all()
    actions = session.scalars(select(Action).where(Action.ndr_pk == ndr.id).order_by(Action.created_at)).all()
    view = conversation_summary(conv, ndr, list(actions))
    if session.scalar(select(exists().where(Event.ndr_pk == ndr.id, Event.kind == MOVED))):
        view["shipment"]["test_tms"] = True
    view["desk"] = options(session, clock, conv, ndr, list(actions))
    view["messages"] = [
        {
            "id": m.id,
            "ref": m.client_ref if m.actor == "agent" else None,
            "actor": m.actor,
            "channel": m.channel,
            "text": m.text,
            "english": m.english,
            "template": m.template,
            "language": m.language,
            "at": _ts(m.created_at),
        }
        for m in messages
    ]
    if with_events:
        view["timeline"] = _events(session, ndr)
        view["other_attempts"] = _other_attempts(session, ndr, scope)
    return view


def _events(session: Session, ndr: Ndr) -> list[dict[str, Any]]:
    events = session.scalars(select(Event).where(Event.ndr_pk == ndr.id).order_by(Event.id)).all()
    return [
        {"at": _ts(e.created_at), "kind": e.kind, "actor": e.actor, "detail": e.detail,
         "action_id": str(e.action_id) if e.action_id else None}
        for e in events
    ]


def _other_attempts(session: Session, ndr: Ndr, scope) -> list[dict[str, Any]]:
    """The same parcel's other failed attempts. Each is a case of its own, but
    whoever opens one has to see what was agreed after the last."""
    rows = session.execute(
        select(Ndr, Conversation.id)
        .outerjoin(Conversation, Conversation.ndr_pk == Ndr.id)
        .where(Ndr.tenant_id == ndr.tenant_id, Ndr.awb == ndr.awb, Ndr.id != ndr.id, or_(Conversation.id.is_(None), scope))
        .order_by(Ndr.attempt_no.asc().nulls_first(), Ndr.attempted_at, Ndr.id)
    ).all()
    return [
        {
            "conversation_id": cid,
            "attempt_no": other.attempt_no,
            "attempted_at": _ts(other.attempted_at),
            "reason_code": other.reason_code,
            "actions": [action_view(a) for a in session.scalars(
                select(Action).where(Action.ndr_pk == other.id).order_by(Action.created_at))],
            "timeline": _events(session, other),
        }
        for other, cid in rows
    ]
