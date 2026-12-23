"""What the customer sees in their own chat."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.conversation.choices import choices
from relay.conversation.engine import last_said
from relay.core.clock import Clock, ist_now
from relay.core.privacy import local_voice_only
from relay.db.models import Action, Conversation, Message, Ndr
from relay.integrations.tms.status import is_delivered, is_terminal
from relay.live import presence

DONE = ("acknowledged", "verified")
MOVING = ("pending", "in_flight", "uncertain")


def delivery(ndr: Ndr, actions: list[Action]) -> dict[str, Any]:
    """Where the parcel stands, from the TMS status and confirmed changes only."""
    live = {a.kind: a for a in actions if a.status in (*DONE, *MOVING)}
    confirmed = {kind for kind, action in live.items() if action.status in DONE}
    step: dict[str, Any] = {"state": "missed"}
    if is_delivered(ndr.tms_status):
        step = {"state": "delivered"}
    elif is_terminal(ndr.tms_status) or "rto" in confirmed:
        step = {"state": "returning"}
    elif "reattempt" in live:
        payload = live["reattempt"].payload
        step = {
            "state": "booked" if "reattempt" in confirmed else "confirming",
            "date": payload.get("date"),
            "slot": payload.get("slot"),
        }
    elif any(kind in live and kind not in confirmed for kind in ("address", "prepaid", "rto")):
        step = {"state": "confirming"}
    return {**step, "address_updated": "address" in confirmed, "payment_link": "prepaid" in confirmed}


def chat_view(session: Session, clock: Clock, conv: Conversation) -> dict[str, Any]:
    ndr = session.get(Ndr, conv.ndr_pk)
    assert ndr is not None
    messages = session.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)).all()
    actions = session.scalars(select(Action).where(Action.ndr_pk == ndr.id).order_by(Action.created_at)).all()
    desk = presence.view(session, clock, conv.id, "desk")
    # Relay reads a message as it arrives. While a person has the chat, theirs count.
    with_team = conv.human_takeover or (conv.state == "escalated" and (desk["online"] or desk["typing"]))
    answered = max((m.id for m in messages if m.actor != "customer"), default=0)
    read = max(desk["seen"], answered) if conv.human_takeover or conv.state == "escalated" else max((m.id for m in messages), default=0)
    return {
        "practice": conv.channel == "demo",
        "opted_out": conv.opted_out,
        "language": conv.language,
        "human_takeover": conv.human_takeover,
        "waiting_for_team": conv.state == "escalated" and not conv.human_takeover,
        "agent": {"online": desk["online"], "typing": desk["typing"]} if with_team else None,
        "read": read,
        "choices": choices(conv, last_said(session, conv.id), ist_now(clock)),
        "shipment": {
            "awb": ndr.awb,
            "brand": ndr.brand,
            "item": ndr.item,
            "cod_amount": ndr.cod_amount if (ndr.payment_mode or "").upper() == "COD" else None,
            "attempted_at": ndr.attempted_at,
        },
        "delivery": delivery(ndr, list(actions)),
        "messages": [
            {
                "id": m.id,
                "ref": m.client_ref if m.actor == "customer" else None,
                "actor": m.actor,
                "voice": m.channel == "voice",
                "local_voice_only": local_voice_only(m.actor, m.template, m.text),
                "text": m.text,
                "at": m.created_at,
            }
            for m in messages
        ],
    }
