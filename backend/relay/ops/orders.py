"""Orders as customers see them in the company's own app: where the parcel is,
what they can change there, and the way into the chat.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from relay.conversation import templates
from relay.conversation.calls import waits_for_team
from relay.conversation.phrases import phrase
from relay.conversation.policy import SUNDAY
from relay.core.capability import chat_path
from relay.core.clock import ist_now
from relay.db.models import Action, Call, Conversation, Message, Ndr, Presence
from relay.ops import chat, parcel, resolve

if TYPE_CHECKING:
    from relay.conversation.engine import Engine

SHOWN = 20  # the newest orders of one account


def orders(session: Session, engine: Engine, *where) -> list[dict[str, Any]]:
    """The newest first. One query each for the changes and the unread messages."""
    rows = session.execute(
        select(Conversation, Ndr).join(Ndr, Conversation.ndr_pk == Ndr.id).where(*where)
        .order_by(Conversation.created_at.desc(), Conversation.id).limit(SHOWN)
    ).all()
    changes: dict[UUID, list[Action]] = {ndr.id: [] for _, ndr in rows}
    for action in session.scalars(select(Action).where(Action.ndr_pk.in_(list(changes))).order_by(Action.created_at, Action.id)):
        changes[action.ndr_pk].append(action)
    unread = {
        cid: count
        for cid, count in session.execute(
            select(Message.conversation_id, func.count())
            .outerjoin(Presence, Presence.conversation_id == Message.conversation_id)
            .where(
                Message.conversation_id.in_([conv.id for conv, _ in rows]),
                Message.actor != "customer",
                Message.id > func.coalesce(Presence.customer_seen, 0),
            )
            .group_by(Message.conversation_id)
        )
    }
    ringing = set(session.scalars(
        select(Call.conversation_id).where(Call.conversation_id.in_([conv.id for conv, _ in rows]), Call.status == "ringing", Call.by != "customer")
    ))
    brands = {ndr.brand: engine.brand_policy(session, conv.tenant_id, ndr.brand) for conv, ndr in rows}
    return [
        _order(engine, conv, ndr, changes[ndr.id], brands[ndr.brand], unread.get(conv.id, 0), conv.id in ringing) for conv, ndr in rows
    ]


def _order(engine: Engine, conv: Conversation, ndr: Ndr, actions: list[Action], brand, unread: int, ringing: bool) -> dict[str, Any]:
    possible = resolve.customer_changes(conv, ndr, actions, brand, ist_now(engine.clock))
    return {
        "id": conv.id,
        "awb": ndr.awb,
        "language": conv.language,
        # A customer who wrote STOP has no chat to open, but still sees the order.
        "chat": None if conv.opted_out else chat_path(engine.vault, conv.id),
        "unread": 0 if conv.opted_out else unread,
        "ringing": ringing,  # Relay calls: open the chat, it rings there
        "opted_out": conv.opted_out,
        "with_team": not conv.opted_out and waits_for_team(conv),
        "shipment": chat.shipment(engine, conv, ndr, actions, brand),
        "courier": parcel.courier(engine.vault, ndr),
        "delivery": chat.delivery(ndr, actions, ist_now(engine.clock)),
        "changes": possible,
        "days": resolve.open_days(engine.clock) if "reattempt" in possible else [],
    }


def explain(why: resolve.Refused, language: str) -> str:
    """Why a change was not possible, for the customer."""
    if why.code in ("house", "landmark", "city", "pin", "pin_wait"):  # as the chat asks for them
        return templates.texts(language)[why.code]
    return phrase(why.code, language)


def samples(engine: Engine) -> list[dict[str, Any]]:
    """The demo account's other orders. They are examples, not shipments in the
    TMS: Relay has nothing to do with a parcel that arrives as planned."""
    now = ist_now(engine.clock)

    def weekday(days: int) -> datetime:
        day = now + timedelta(days=days)
        return day + timedelta(days=1 if days > 0 else -1) if day.weekday() == SUNDAY else day

    return [
        _sample("DLV00418825", "Kinara Home", "Cotton bedsheet, double", 1, 1249, weekday(2), "moving"),
        _sample("DLV00290617", "Strido", "Running shoes, size 8", 1, None, weekday(-5), "delivered"),
        _sample("DLV00951140", "Neem Lane", "Copper water bottle, 900 ml", 1, 899, weekday(-12), "delivered"),
    ]


def _sample(awb: str, brand: str, item: str, qty: int, cod: int | None, day: datetime, state: str) -> dict[str, Any]:
    goods = [{"name": item, "qty": qty, "sku": None, "photo": parcel.sample_photo(item), "sample": True}]
    return {
        "awb": awb, "sample": True, "chat": None, "unread": 0, "opted_out": False, "with_team": False,
        "shipment": {
            "awb": awb, "brand": brand, "item": item, "items": goods, "prepaid": cod is None, "cod_amount": cod,
            "reason": None, "attempt_no": 1, "attempted_at": None, "place": "Bengaluru 560034",
        },
        "courier": None,
        "delivery": {"state": state, "date": day.date().isoformat(), "slot": None, "address_updated": False, "payment_link": False},
        "changes": [], "days": [],
    }
