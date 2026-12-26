"""How a booking came about, for "they booked the wrong time": what the customer wrote, what Relay
read back, what they agreed to, what was sent and what the TMS has now, and at which of these steps
two things differ. Made from the record and one fresh read of the TMS, without a model."""

from __future__ import annotations

from contextlib import suppress
from datetime import date, datetime
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select

from relay.conversation import templates
from relay.conversation.engine import YES_OR_NO, Engine
from relay.core.clock import IST, ist_now
from relay.core.tenants import TenantKeyExpired
from relay.db.models import CONFIRMED, LAPSED, Action, Conversation, Event, Message, Tenant
from relay.integrations.tms.client import TmsError, shipment_timeline
from relay.integrations.tms.status import is_terminal, normalise
from relay.writeback.runner import later_bookings, reference_of

Booking = tuple[str, str] | None  # day, slot
SAYS = {
    "matches": "Booked as agreed, and the TMS still has it. If the courier comes at another time, the reason is not in the booking.",
    "relay_sent_other": "Relay sent something else than was agreed. This is a fault in Relay. Correct it in the TMS and report it.",
    "tms_took_other": "The TMS recorded something else than Relay sent. Correct it in the TMS.",
    "changed_in_tms": "The booking was right. It was changed in the TMS afterwards, and not by Relay{at}. Ask the courier partner who changed it.",
    "lapsed": "Booked as agreed, but that time passed without a delivery, so Relay asked the customer for a new one. Ask the courier partner why nobody came.",
    "over": "The booking was as agreed. No attempt is open any more: the TMS says {status}.",
    "held": "Relay did not send this booking, because another channel had already booked {held}. One visit is enough: agree on a time with the customer.",
    "refused": "The TMS did not take this booking, so nothing is booked by it.",
    "open": "The TMS has not confirmed this booking yet.",
    "unknown": "The TMS does not answer right now. When it was booked, it had what was agreed. Try again in a minute.",
}


def of(engine: Engine, conv: Conversation, action_id: UUID) -> dict[str, Any] | None:
    """None when this case has no such booking."""
    with engine.sf() as session:
        action = session.get(Action, action_id)
        if action is None or action.ndr_pk != conv.ndr_pk or action.kind != "reattempt":
            return None
        steps, agreed = _agreement(session, action)
        unclear = session.scalar(select(Event.id).where(Event.action_id == action.id, Event.kind == "action.outcome_unknown").limit(1))
        tenant = session.get(Tenant, action.tenant_id)
        session.expunge_all()
    evidence, sent = action.evidence or {}, _booking(action.payload)
    recorded = _booking(evidence.get("timeline")) or _booking((evidence.get("response") or {}).get("next_attempt"))
    steps.append({
        "step": "sent", "at": action.first_sent_at, **_named(sent), "times": action.attempt_count, "reference": reference_of(action.payload),
        "unclear": unclear is not None,
    })
    shipment = _in_the_tms(engine, tenant, action.awb)
    now, later = _booking((shipment or {}).get("next_attempt")), later_bookings(shipment or {}, action.payload, action.first_sent_at)
    status = normalise((shipment or {}).get("status"))
    steps.append({
        "step": "tms", "at": engine.clock.now() if shipment else None, **_named(now), "status": status or None,
        "bookings": sum("REATTEMPT" in normalise(e.get("event", e.get("type"))) for e in shipment_timeline(shipment or {})),
    })

    held = _booking(evidence.get("standing"))
    if action.status == "failed" and held:
        verdict = "held"
    elif action.status in ("failed", "cancelled"):
        verdict = "refused"
    elif agreed and agreed != sent:
        verdict = "relay_sent_other"
    elif action.status not in CONFIRMED:
        verdict = "open"
    elif recorded and recorded != sent:
        verdict = "tms_took_other"
    elif action.status == LAPSED:
        verdict = "lapsed"
    elif shipment is None:
        verdict = "unknown"
    elif now is None or is_terminal(status):
        verdict = "over"
    else:
        verdict = "matches" if now == sent else "changed_in_tms"
    at = f", on {_when(later[-1])}" if later and later[-1] else ""
    already = f"{date.fromisoformat(held[0]):%a %-d %b}, {held[1]}" if held else ""
    says = SAYS[verdict].format(at=at, held=already, status=status.replace("_", " ").lower() or "nothing about it")
    today = ist_now(engine.clock).date()
    for step in steps:
        step["at"] = step["at"] and step["at"].isoformat()
    return {"steps": steps, "verdict": verdict, "says": says, "report": _report(action, steps, says, today)}


def _agreement(session, action: Action) -> tuple[list[dict[str, Any]], Booking]:
    """What stands before the write: a chat with a plain yes, the order page, or an operator."""
    events = session.scalars(select(Event).where(Event.ndr_pk == action.ndr_pk).order_by(Event.id)).all()
    asked_for = next((e for e in events if e.action_id == action.id and e.kind == "action.requested"), None)
    if asked_for is not None and asked_for.actor in ("agent", "customer"):
        agreed = _booking(asked_for.detail.get("payload"))
        who = {"step": "entered", "by": asked_for.detail.get("agent")} if asked_for.actor == "agent" else {"step": "chosen"}
        return [{**who, "at": asked_for.created_at, **_named(agreed)}], agreed

    def event(kind: str) -> Event | None:
        return next((e for e in events if e.kind == kind and e.detail.get("version") == action.proposal_version), None)

    offer, yes = event("proposal.created"), event("proposal.confirmed")
    if offer is None or yes is None:
        return [], None
    agreed = _booking(offer.detail)
    said = session.scalars(
        select(Message)
        .where(Message.conversation_id == action.conversation_id, Message.created_at <= yes.created_at)
        .order_by(Message.id)
    ).all()
    # Their yes is the last thing they wrote before it was accepted. It answers the last question for a yes above it.
    at = max((i for i, m in enumerate(said) if m.actor == "customer"), default=None)
    asked = [i for i, m in enumerate(said[:at]) if m.actor == "bot" and m.template in YES_OR_NO] if at else []
    if not asked:
        return [], agreed
    # What led to this offer. Three messages, because "no, morning" leaves the day to an earlier one.
    first = next((i for i in asked if said[i].created_at >= offer.created_at), asked[-1])
    wish = [m for m in said[:first] if m.actor == "customer"][-3:]
    steps = [_said("asked", wish)] if wish else []
    return [*steps, {**_said("read_back", [said[asked[-1]]]), **_named(agreed)}, _said("agreed", [said[at]])], agreed


def _said(step: str, messages: list[Message]) -> dict[str, Any]:
    english = [m.english or m.text for m in messages] if any(m.english for m in messages) else None
    return {
        "step": step, "at": messages[-1].created_at, "text": "\n".join(m.text for m in messages),
        "english": english and "\n".join(english), "spoken": messages[-1].channel == "voice",
    }


def _in_the_tms(engine: Engine, tenant: Tenant, awb: str) -> dict[str, Any] | None:
    with suppress(TmsError, ValueError, TenantKeyExpired, httpx.HTTPError), engine.tms_for_tenant(tenant) as client:
        shipment = client.shipment_now(awb)
        return shipment if shipment.get("awb") == awb else None
    return None


def _booking(record: dict[str, Any] | None) -> Booking:
    day, slot = (record or {}).get("date"), (record or {}).get("slot")
    return (str(day), str(slot)) if day and slot else None


def _named(booking: Booking) -> dict[str, str | None]:
    day, slot = booking or (None, None)
    return {"day": day, "slot": slot}


def _when(at: datetime) -> str:
    return at.astimezone(IST).strftime("%-d %b at %H:%M")


def _report(action: Action, steps: list[dict[str, Any]], says: str, today: date) -> str:
    """The facts in a few lines, to pass on. Nothing that the customer wrote."""
    def line(step: dict[str, Any]) -> str | None:
        at = step["at"] and _when(datetime.fromisoformat(step["at"]))
        what = step.get("day") and f"{templates.format_date(date.fromisoformat(step['day']), 'en', today)}, {step['slot']}"
        return {
            "read_back": f"Read back to the customer, {at}: {what}",
            "agreed": f"Customer said yes, {at}",
            "chosen": f"Chosen by the customer on the order page, {at}: {what}",
            "entered": f"Entered by {step.get('by') or 'an operator'}, {at}: {what}",
            "sent": f"Sent to the TMS, {at}, reference {step.get('reference')}: {what}" + (". No clear reply came back" if step.get("unclear") else "")
            if at else "Not sent to the TMS yet",
            "tms": f"In the TMS, {at}: {what or (step.get('status') or 'no attempt').replace('_', ' ').lower()}" if at else "The TMS did not answer",
        }.get(step["step"])

    return "\n".join([f"Shipment {action.awb}", *(text for step in steps if (text := line(step))), says])
