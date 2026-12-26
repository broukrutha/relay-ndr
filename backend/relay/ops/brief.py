"""What an operator should know before they call: what Relay did, what the customer
said last, and what is still open. Made from the case itself, without a model."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.conversation import templates
from relay.conversation.calls import PERSON
from relay.conversation.engine import Engine
from relay.core.clock import IST, ist_now
from relay.db.models import Call, Conversation, Message

OPEN = {
    "address": "the correct address",
    "prepaid": "online payment, or a day for the delivery",
    "refusal": "deliver again or return",
    "rto": "deliver again or return",
}
THEIR_YES = {
    "address": "their yes to the new address",
    "prepaid": "their yes to online payment",
    "refusal": "their yes to a return",
    "rto": "their yes to a return",
}


def of(session: Session, engine: Engine, conv: Conversation, calls: list[Call]) -> dict[str, str | None]:
    said = session.scalars(
        select(Message).where(Message.conversation_id == conv.id, Message.actor == "customer").order_by(Message.id.desc()).limit(1)
    ).first()
    last = next((call for call in reversed(calls) if call.by != PERSON and call.ended_at), None)
    return {
        "call": last and _relay_called(last),
        "said": said and (said.english or said.text)[:160],
        "open": _still_open(session, engine, conv),
    }


def _relay_called(call: Call) -> str | None:
    when = "at " + call.rang_at.astimezone(IST).strftime("%H:%M")
    who = "The customer called" if call.by == "customer" else "Relay called"
    if call.answered_at:
        minutes, seconds = divmod(round((call.ended_at - call.answered_at).total_seconds()), 60)
        return f"{who} {when}. Relay talked with the customer for {minutes}:{seconds:02}."
    ends = {"declined": "The customer declined.", "missed": "Nobody answered." if call.received_at else "The app was not open."}
    return f"{who} {when}. {ends[call.status]}" if call.status in ends else None


def _still_open(session: Session, engine: Engine, conv: Conversation) -> str | None:
    flow = conv.workflow or "reattempt"
    booked = engine._booking(session, conv)
    if (booked and not engine._is_over(booked)) or conv.state in ("resolved", "closed", "booking"):
        return None
    if flow != "reattempt":
        return (THEIR_YES if conv.state == "awaiting_confirmation" else OPEN).get(flow)
    if conv.state == "awaiting_confirmation" and conv.proposal_date:
        day = templates.format_date(conv.proposal_date, "en", ist_now(engine.clock).date())
        return f"their yes to {day}, {conv.proposal_slot}"
    return "a day and a time"
