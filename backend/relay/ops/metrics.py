"""The desk's numbers, added up by PostgreSQL from stored cases and events."""

from __future__ import annotations

import os
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from relay.db.models import Action, Conversation, Event, Ndr
from relay.integrations.tms.status import DELIVERED, END_STATES
from relay.ops.resolve import needs_person

# Safety events counted on the desk: each is recorded where the guard fires.
SAFETY_EVENTS = {
    "lost_responses_recovered": ("action.reconciled_found",),
    "duplicates_blocked": ("action.duplicate_blocked", "action.already_applied"),
    "stale_writes_blocked": ("action.blocked_stale_state",),
    "messages_held": ("message.suppressed",),
    "reminders_deferred": ("message.deferred",),
    "payment_data_masked": ("privacy.payment_data_masked",),
    "resends_ignored": ("message.duplicate_ignored",),
}
OPEN_WRITES = ("pending", "in_flight", "uncertain", "acknowledged")


def _cost_per_rescue(rescued: int) -> float | None:
    cost = os.getenv("RELAY_TOTAL_COST_INR", "")
    return round(float(cost) / rescued, 2) if rescued and cost.replace(".", "", 1).isdigit() else None


def totals(session: Session, scope) -> dict[str, Any]:
    status = func.upper(func.trim(func.coalesce(Ndr.tms_status, "")))
    final = or_(status.in_(END_STATES), status.startswith("RTO"))  # live returns are RTO_CONFIRMED
    # Conversation creation and the opening message are atomic. An opted-out
    # contact with no opener has no outreach time. Ignore future/missing timestamps.
    measured = and_(Conversation.last_bot_at.is_not(None), Ndr.attempted_at <= Conversation.created_at)
    on_time = Conversation.created_at <= Ndr.attempted_at + timedelta(minutes=30)
    row = session.execute(
        select(
            func.count().label("total"),
            func.count(Conversation.last_bot_at).label("contacted"),
            func.count(Conversation.last_customer_at).label("replied"),
            func.count().filter(needs_person()).label("escalated"),
            func.count().filter(measured).label("timed"),
            func.count().filter(measured, on_time).label("on_time"),
        )
        .join(Ndr, Conversation.ndr_pk == Ndr.id)
        .where(scope)
    ).one()

    # Each verified booking belongs to one failed attempt. Attribute delivery
    # only when checked on that NDR. A later attempt can have a different result.
    booked = (
        select(Action.ndr_pk)
        .where(Action.kind == "reattempt", Action.status == "verified")
        .distinct()
        .subquery()
    )
    attempts = session.execute(
        select(
            func.count().label("booked"),
            func.count().filter(final).label("checked"),
            func.count().filter(status == DELIVERED).label("delivered"),
        )
        .select_from(Conversation)
        .join(Ndr, Conversation.ndr_pk == Ndr.id)
        .join(booked, booked.c.ndr_pk == Ndr.id)
        .where(scope)
    ).one()

    # For shipment outcomes, use only one final result per tenant and AWB.
    checked = (
        select(status.label("status"))
        .select_from(Conversation)
        .join(Ndr, Conversation.ndr_pk == Ndr.id)
        .where(scope, final)
        .ext(distinct_on(Ndr.tenant_id, Ndr.awb))
        .order_by(Ndr.tenant_id, Ndr.awb, Ndr.attempt_no.desc().nulls_last(), Ndr.first_seen_at.desc(), Ndr.id.desc())
        .subquery()
    )
    outcomes = session.execute(
        select(
            func.count().label("final"),
            func.count().filter(checked.c.status == DELIVERED).label("delivered"),
            func.count().filter(or_(checked.c.status.startswith("RTO"), checked.c.status == "RETURNED")).label("returns"),
        ).select_from(checked)
    ).one()

    first = (
        select(Event.conversation_id, func.min(Event.created_at).label("at"))
        .where(Event.kind == "conversation.resolved")
        .group_by(Event.conversation_id)
        .subquery()
    )
    took = func.greatest(0, func.extract("epoch", first.c.at - func.coalesce(Ndr.attempted_at, Conversation.created_at)))
    done = session.execute(
        select(
            func.count().label("resolved"),
            func.count().filter(Conversation.workflow == "reattempt").label("scheduled"),
            func.percentile_cont(0.5).within_group(took).label("median"),
        )
        .select_from(first)
        .join(Conversation, Conversation.id == first.c.conversation_id)
        .join(Ndr, Conversation.ndr_pk == Ndr.id)
        .where(scope)
    ).one()

    unknown = and_(Action.escalated, Action.settled_at.is_(None))
    is_open = Action.status.in_(OPEN_WRITES)
    writes = session.execute(
        select(
            func.count().filter(Action.status == "verified").label("verified"),
            func.count().filter(is_open, ~unknown).label("confirming"),
            func.count().filter(is_open, unknown).label("needs_person"),
            func.count().filter(Action.status == "failed").label("failed"),
            func.count().filter(Action.status == "cancelled").label("cancelled"),
            func.coalesce(func.sum(func.greatest(Action.attempt_count - 1, 0)), 0).label("retries"),
        )
        .join(Conversation, Action.conversation_id == Conversation.id)
        .where(scope)
    ).one()

    kinds = [kind for group in SAFETY_EVENTS.values() for kind in group]
    events = dict(
        session.execute(
            select(Event.kind, func.count())
            .join(Conversation, Event.conversation_id == Conversation.id)
            .where(scope, Event.kind.in_(kinds))
            .group_by(Event.kind)
        ).all()
    )
    return {
        "total": row.total,
        "contacted": row.contacted,
        "replied": row.replied,
        "escalated": row.escalated,
        "resolved": done.resolved,
        "scheduled": done.scheduled,
        "timed_contacts": row.timed,
        "within_30m": row.on_time,
        "within_30m_pct": round(100 * row.on_time / row.timed, 1) if row.timed else None,
        "returns": outcomes.returns,
        "rto_pct": round(100 * outcomes.returns / outcomes.final, 1) if outcomes.final else None,
        "verified_reattempts": attempts.booked,
        "reattempts_pending_outcome": attempts.booked - attempts.checked,
        "reattempts_delivered": attempts.delivered,
        "reattempt_success_pct": round(100 * attempts.delivered / attempts.booked, 1) if attempts.booked else None,
        "median_seconds": round(done.median) if done.median is not None else None,
        "final_shipments": outcomes.final,
        "delivered": outcomes.delivered,
        "rescued_pct": round(100 * outcomes.delivered / outcomes.final, 1) if outcomes.final else None,
        "cost_per_rescue_inr": _cost_per_rescue(outcomes.delivered),
        "writes": {name: int(value) for name, value in writes._mapping.items()},
        "safety": {name: sum(events.get(kind, 0) for kind in group) for name, group in SAFETY_EVENTS.items()},
    }
