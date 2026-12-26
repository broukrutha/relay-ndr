"""What the customer sees in their own chat."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.conversation.calls import view as call_view
from relay.conversation.calls import waits_for_team
from relay.conversation.choices import choices
from relay.conversation.engine import ACTIVE_STATES, last_said
from relay.conversation.policy import is_over
from relay.core.clock import ist_now
from relay.core.crypto import Vault
from relay.core.privacy import local_voice_only
from relay.db.models import LAPSED, Action, BrandSetting, Conversation, Message, Ndr
from relay.integrations.tms.status import is_delivered, is_terminal
from relay.live import presence
from relay.ops import parcel

if TYPE_CHECKING:
    from relay.conversation.engine import Engine

DONE = ("acknowledged", "verified")
MOVING = ("pending", "in_flight", "uncertain")


def delivery(ndr: Ndr, actions: list[Action], now_ist: datetime) -> dict[str, Any]:
    """Where the parcel stands, from the TMS status and confirmed changes only."""
    live = {a.kind: a for a in actions if a.status in (*DONE, *MOVING)}
    confirmed = {kind for kind, action in live.items() if action.status in DONE}
    given_up = [a.payload for a in actions if a.status == LAPSED]  # the customer is choosing a new time
    step: dict[str, Any] = {"state": "late", "date": given_up[-1]["date"], "slot": given_up[-1]["slot"]} if given_up else {"state": "missed"}
    if is_delivered(ndr.tms_status):
        step = {"state": "delivered"}
    elif is_terminal(ndr.tms_status) or "rto" in confirmed:
        step = {"state": "returning"}
    elif "reattempt" in live:
        booking = live["reattempt"].payload
        booked = "late" if is_over(booking, now_ist) else "booked"
        step = {"state": booked if "reattempt" in confirmed else "confirming", "date": booking.get("date"), "slot": booking.get("slot")}
    elif any(kind in live and kind not in confirmed for kind in ("address", "prepaid", "rto")):
        step = {"state": "confirming"}
    return {**step, "address_updated": "address" in confirmed, "payment_link": "prepaid" in confirmed}


def place(vault: Vault, ndr: Ndr, actions: list[Action]) -> str | None:
    """City and PIN code the parcel goes to, enough to notice a wrong address.
    The street is only ever read back in the chat, before a change."""
    corrected = next((a for a in reversed(actions) if a.kind == "address" and a.status in DONE), None)
    if corrected and corrected.payload.get("sealed"):
        address = vault.decrypt_json(corrected.payload["sealed"])
    else:
        address = (vault.decrypt_json(ndr.pii_enc) if ndr.pii_enc else {}).get("address")
    if not isinstance(address, dict):
        return None
    return " ".join(str(address[part]) for part in ("city", "pincode") if address.get(part)) or None


def shipment(engine: Engine, conv: Conversation, ndr: Ndr, actions: list[Action], brand: BrandSetting | None) -> dict[str, Any]:
    return {
        "awb": ndr.awb,
        "brand": ndr.brand,
        "item": ndr.item,
        "items": parcel.items(ndr, brand.photos if brand else None, demo=conv.channel == "demo"),
        "prepaid": (ndr.payment_mode or "").upper() == "PREPAID",
        "cod_amount": ndr.cod_amount if (ndr.payment_mode or "").upper() == "COD" else None,
        "reason": ndr.reason_code,
        "attempt_no": ndr.attempt_no,
        "attempted_at": ndr.attempted_at,
        "place": place(engine.vault, ndr, actions),
    }


def chat_view(session: Session, engine: Engine, conv: Conversation) -> dict[str, Any]:
    clock = engine.clock
    ndr = session.get(Ndr, conv.ndr_pk)
    assert ndr is not None
    brand = engine.brand_policy(session, conv.tenant_id, ndr.brand)
    messages = session.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)).all()
    actions = session.scalars(select(Action).where(Action.ndr_pk == ndr.id).order_by(Action.created_at)).all()
    desk = presence.view(session, clock, conv.id, "desk")
    # Relay reads a message as it arrives. While a person has the chat, theirs count.
    with_team = conv.human_takeover or (conv.state == "escalated" and (desk["online"] or desk["typing"]))
    answered = max((m.id for m in messages if m.actor != "customer"), default=0)
    read = max(desk["seen"], answered) if conv.human_takeover or conv.state == "escalated" else max((m.id for m in messages), default=0)
    calls = engine.calls.of(session, conv.id)
    stands = delivery(ndr, list(actions), ist_now(clock))
    missed = stands["state"] == "late" and engine._can_book(session, conv, ndr)
    return {
        "practice": conv.channel == "demo",
        "opted_out": conv.opted_out,
        "language": conv.language,
        "human_takeover": conv.human_takeover,
        "waiting_for_team": waits_for_team(conv) and not conv.human_takeover,
        "agent": {"online": desk["online"], "typing": desk["typing"]} if with_team else None,
        "read": read,
        "asks_place": conv.workflow == "address" and conv.state in ACTIVE_STATES and not (conv.human_takeover or conv.opted_out),
        "choices": choices(conv, last_said(session, conv.id), ist_now(clock), missed=missed),
        "can_call": engine.calls.why_not(session, conv, ndr, "customer") is None,
        "calls": [call_view(call) for call in calls],
        "shipment": shipment(engine, conv, ndr, list(actions), brand),
        "courier": parcel.courier(engine.vault, ndr),
        "delivery": stands,
        "messages": [
            {
                "id": m.id,
                "ref": m.client_ref if m.actor == "customer" else None,
                "actor": m.actor,
                "voice": m.channel == "voice",
                "email": m.channel == "email",
                "local_voice_only": local_voice_only(m.actor, m.template, m.text),
                "text": m.text,
                "at": m.created_at,
            }
            for m in messages
        ],
    }
