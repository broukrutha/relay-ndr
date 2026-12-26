"""Where a chat stands, in one line of plain English for the language model.

Made only of the shipment's state: no name, address, number or word of the customer."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from relay.conversation.policy import SLOTS, has_passed
from relay.db.models import Conversation, Ndr

_MISSED = {
    "CUSTOMER_NOT_REACHABLE": "The courier came and could not reach the customer.",
    "FUTURE_DELIVERY_REQUESTED": "The courier noted that the customer wants the parcel on a later day.",
    "ADDRESS_ISSUE": "The courier could not find the address.",
    "COD_NOT_READY": "The customer had no cash for the courier.",
    "CUSTOMER_REFUSED": "The courier noted that the customer did not take the parcel.",
}
_ASKED = {
    "reattempt": "Relay asked which day and part of the day suits them.",
    "address": "Relay asked for the correct address.",
    "prepaid": "Relay asked whether they want to pay online or get another delivery time.",
    "refusal": "Relay asked whether they still want the parcel or want to return it.",
    "rto": "Relay asked whether they still want the parcel or want to return it.",
}
_OFFERED = {
    "address": "Relay read back the new address and waits for yes or no.",
    "prepaid": "Relay asked whether to switch to online payment and waits for yes or no.",
    "refusal": "Relay asked whether to return the parcel and waits for yes or no.",
    "rto": "Relay asked whether to return the parcel and waits for yes or no.",
}


def describe(conv: Conversation, ndr: Ndr, booked: dict[str, Any] | None, now_ist: datetime) -> str:
    today = now_ist.date()
    flow = conv.workflow or "reattempt"
    said = [_MISSED.get(ndr.reason_code, "The parcel could not be delivered.")]
    if booked and has_passed(booked["date"], booked["slot"], now_ist):
        said.append(f"A new delivery was booked for {_when(booked['date'], booked['slot'], today)}, but that time has passed.")
    elif booked:
        said.append(f"A new delivery is booked for {_when(booked['date'], booked['slot'], today)}.")
    if conv.state == "escalated":
        said.append("A person from the delivery team will answer here." + ("" if booked else " No new delivery is booked yet."))
    elif conv.state == "awaiting_confirmation" and flow == "reattempt" and conv.proposal_date:
        said.append(f"Relay offered {_when(conv.proposal_date, conv.proposal_slot, today)} and waits for yes or no.")
    elif conv.state == "awaiting_confirmation":
        said.append(_OFFERED.get(flow, ""))
    elif conv.state in ("opened", "collecting"):
        said.append(_ASKED[flow] if flow in _ASKED else _ASKED["reattempt"])
    elif not booked:
        said.append("Their last request is done.")
    return " ".join(part for part in said if part)


def _when(day: date, slot: str | None, today: date) -> str:
    name = {today: "today", today + timedelta(days=1): "tomorrow"}.get(day, f"{day:%A}")
    return f"{name} {slot}" if slot in SLOTS else name
