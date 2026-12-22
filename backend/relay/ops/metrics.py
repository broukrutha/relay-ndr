"""The desk's numbers, added up by PostgreSQL from stored cases and events."""

from __future__ import annotations

import os
from typing import Any

from sqlalchemy import and_, distinct, func, or_, select, tuple_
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
    shipment = tuple_(Ndr.tenant_id, Ndr.awb)
    row = session.execute(
        select(
            func.count().label("total"),
            func.count(Conversation.last_bot_at).label("contacted"),
            func.count(Conversation.last_customer_at).label("replied"),
            func.count().filter(needs_person()).label("escalated"),
            func.count(distinct(shipment)).filter(final).label("final"),
            func.count(distinct(shipment)).filter(status == DELIVERED).label("delivered"),
        )
        .join(Ndr, Conversation.ndr_pk == Ndr.id)
        .where(scope)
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
        "median_seconds": round(done.median) if done.median is not None else None,
        "final_shipments": row.final,
        "delivered": row.delivered,
        "rescued_pct": round(100 * row.delivered / row.final, 1) if row.final else None,
        "cost_per_rescue_inr": _cost_per_rescue(row.delivered),
        "writes": {name: int(value) for name, value in writes._mapping.items()},
        "safety": {name: sum(events.get(kind, 0) for kind in group) for name, group in SAFETY_EVENTS.items()},
    }
