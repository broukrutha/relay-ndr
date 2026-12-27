"""The desk's numbers, added up by PostgreSQL from stored cases and events."""

from __future__ import annotations

import os
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.orm import Session

from relay.db.models import (
    LAPSED,
    LIVE_ACTION_STATUSES,
    Action,
    Call,
    Conversation,
    Event,
    Message,
    Ndr,
    UsageRecord,
    latest_attempt,
)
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
DISPUTED = "attempt.disputed"  # the courier noted an attempt, the customer says nobody came or called
OPEN_WRITES = ("pending", "in_flight", "uncertain", "acknowledged")

# Prices behind the estimate, in rupees. docs/runbook.md says where each comes from.
MESSAGE_INR = 0.145  # one WhatsApp utility message in India; the web chat in use today is free
MODEL_INR = 25 / 1_000_000  # one token, at the model's dearer output price
HANDOVER_INR = 6.0  # three minutes of the team's time at 2 a minute
DELIVERED_SHARE = 0.70  # an open booking counts for this much of a delivery: the re-attempt target
HANDOVERS = ("conversation.escalated", "conversation.takeover", "action.escalated", "agent.replied")


def _cost_per_rescue(rescued: int) -> float | None:
    cost = os.getenv("RELAY_TOTAL_COST_INR", "")
    return round(float(cost) / rescued, 2) if rescued and cost.replace(".", "", 1).isdigit() else None


def _estimate(session: Session, scope, delivered: int, waiting: int) -> dict[str, Any]:
    """What one rescue costs, from stored use. Every chat counts, also those that end without a booking."""
    messages = session.scalar(
        select(func.count())
        .select_from(Message)
        .join(Conversation, Message.conversation_id == Conversation.id)
        .join(Ndr, Conversation.ndr_pk == Ndr.id)
        .where(scope, Message.actor.in_(("bot", "agent")))
    )
    used = session.execute(
        select(
            func.count(Event.conversation_id.distinct()).filter(Event.kind.in_(HANDOVERS)).label("handovers"),
            func.coalesce(func.sum(Event.detail["tokens"].as_integer()).filter(Event.kind == "model.read"), 0).label("tokens"),
        )
        .join(Conversation, Event.conversation_id == Conversation.id)
        .join(Ndr, Conversation.ndr_pk == Ndr.id)
        .where(scope, Event.kind.in_((*HANDOVERS, "model.read")))
    ).one()
    speech = session.scalar(
        select(func.coalesce(func.sum(UsageRecord.cost_inr), 0.0))
        .join(Conversation, UsageRecord.conversation_id == Conversation.id)
        .join(Ndr, Conversation.ndr_pk == Ndr.id)
        .where(scope, UsageRecord.operation.in_(("stt", "tts", "english", "reply")))
    )
    spent = messages * MESSAGE_INR + used.tokens * MODEL_INR + speech + used.handovers * HANDOVER_INR
    rescued = delivered + DELIVERED_SHARE * waiting
    return {
        "per_rescue_inr": round(spent / rescued, 2) if rescued else None,
        "messages": messages,
        "model_tokens": int(used.tokens),
        "speech_inr": round(speech, 2),
        "handovers": used.handovers,
        "delivered": delivered,
        "open_bookings": waiting,
        "prices_inr": {"message": MESSAGE_INR, "handover": HANDOVER_INR},
    }


def not_contacted(session: Session, deliveries) -> int:
    """Failed deliveries Relay knows of whose customer has no chat yet, among `deliveries` (a condition on Ndr)."""
    return session.scalar(
        select(func.count()).select_from(Ndr).where(deliveries, ~exists().where(Conversation.ndr_pk == Ndr.id))
    )


def totals(session: Session, scope) -> dict[str, Any]:
    status = func.upper(func.trim(func.coalesce(Ndr.tms_status, "")))
    final = or_(status.in_(END_STATES), status.startswith("RTO"))  # live returns are RTO_CONFIRMED
    # Conversation creation and the opening message are atomic. An opted-out
    # contact with no opener has no outreach time. Ignore future/missing timestamps.
    # A backlog imported on request is as old as the TMS made it: there the clock starts at the import.
    since = case((Ndr.source == "import", Ndr.first_seen_at), else_=Ndr.attempted_at)
    measured = and_(Conversation.last_bot_at.is_not(None), since <= Conversation.created_at)
    on_time = Conversation.created_at <= since + timedelta(minutes=30)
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
    # A customer who cancelled after booking has no delivery to come.
    cancelled = select(Action.ndr_pk).where(Action.kind == "rto", Action.status.in_(LIVE_ACTION_STATUSES))
    booked = (
        select(Action.ndr_pk)
        .where(Action.kind == "reattempt", Action.status.in_(("verified", LAPSED)), Action.ndr_pk.not_in(cancelled))
        .distinct()
        .subquery()
    )
    # A new NDR proves the previous attempt failed. Counting that booking
    # as still on the way would inflate projected rescues and understate cost.
    latest = Ndr.id == latest_attempt()
    attempts = session.execute(
        select(
            func.count().label("booked"),
            func.count().filter(or_(final, ~latest)).label("checked"),
            func.count().filter(latest, status == DELIVERED).label("delivered"),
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
        .where(scope, final, latest)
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
        .where(scope, ~Conversation.waiting_for_slot)
    ).one()

    unknown = and_(Action.escalated, Action.settled_at.is_(None))
    is_open = Action.status.in_(OPEN_WRITES)
    writes = session.execute(
        select(
            func.count().filter(Action.status.in_(("verified", LAPSED))).label("verified"),
            func.count().filter(is_open, ~unknown).label("confirming"),
            func.count().filter(is_open, Action.kind == "reattempt").label("bookings_open"),
            func.count().filter(is_open, unknown).label("needs_person"),
            func.count().filter(Action.status == "failed").label("failed"),
            func.count().filter(Action.status == "cancelled").label("cancelled"),
            func.coalesce(func.sum(func.greatest(Action.attempt_count - 1, 0)), 0).label("retries"),
        )
        .join(Conversation, Action.conversation_id == Conversation.id)
        .where(scope)
    ).one()

    relays = Call.by.not_in(("customer", "person"))  # Relay calls, not the customer and not an operator
    calls = session.execute(
        select(
            func.count().filter(relays).label("made"),
            func.count().filter(relays, Call.answered_at.is_not(None)).label("answered"),
            func.count().filter(Call.by == "person", Call.answered_at.is_not(None)).label("by_operators"),
            func.count().filter(Call.by == "customer").label("received"),
        )
        .join(Conversation, Call.conversation_id == Conversation.id)
        .join(Ndr, Conversation.ndr_pk == Ndr.id)
        .where(scope)
    ).one()

    disputed = session.scalar(
        select(func.count(Event.conversation_id.distinct()))
        .join(Conversation, Event.conversation_id == Conversation.id)
        .join(Ndr, Conversation.ndr_pk == Ndr.id)
        .where(scope, Event.kind == DISPUTED)
    )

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
        "cost_estimate": _estimate(session, scope, outcomes.delivered, attempts.booked - attempts.checked),
        "calls": dict(calls._mapping),
        "disputed": disputed,
        "writes": {name: int(value) for name, value in writes._mapping.items()},
        "safety": {name: sum(events.get(kind, 0) for kind in group) for name, group in SAFETY_EVENTS.items()},
    }


def outreach(session: Session, scope, now, deliveries) -> dict[str, Any]:
    """Pilot SLA starts at the courier attempt even when the desk imports a backlog.
    A customer still inside the 30-minute window has not missed the target.
    The older within_30m fields measure speed after import for contacted cases.
    """
    contacted = Conversation.last_bot_at.is_not(None)
    awaiting = and_(~contacted, Conversation.opted_out.is_not(True))
    valid = Ndr.attempted_at <= case((contacted, Conversation.created_at), else_=now)
    deadline = Ndr.attempted_at + timedelta(minutes=30)
    row = session.execute(
        select(
            func.count().filter(awaiting).label("awaiting"),
            func.count().filter(awaiting, valid, deadline < now).label("overdue"),
            func.count().filter(contacted, valid, Conversation.created_at <= deadline).label("on_time"),
            func.count().filter(contacted, valid, Conversation.created_at > deadline).label("late"),
            func.count().filter(
                ~Conversation.opted_out, ~Conversation.human_takeover, Conversation.reminder_count == 0,
                Conversation.last_customer_at.is_(None), Conversation.followup_due_at <= now,
            ).label("reminders_due"),
        )
        .select_from(Ndr)
        .outerjoin(Conversation, Conversation.ndr_pk == Ndr.id)
        .where(or_(scope, and_(Conversation.id.is_(None), deliveries)))
    ).one()
    measured = row.on_time + row.late + row.overdue
    return {
        **row._mapping,
        "measured": measured,
        "on_time_pct": round(100 * row.on_time / measured, 1) if measured else None,
    }
