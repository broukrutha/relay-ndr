"""Changes made with a button: by an operator on the desk, or by the customer
in the company's app.

Neither writes to the TMS itself. A button stores one action, exactly like a
customer's "yes" in the chat does, and the same runner sends it: one
idempotency key, the shipment read before the first send, success only on the
TMS's word. An operator states that the customer agreed; that is kept in the
audit trail.
"""

from __future__ import annotations

import math
import re
import time
import unicodedata
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from relay.conversation import templates
from relay.conversation.calls import waits_for_team
from relay.conversation.engine import CLOSED_BY_DESK, ConversationNotFound, Engine
from relay.conversation.policy import check_booking, eligible_dates, is_over, open_slots
from relay.core import audit, place
from relay.core.clock import Clock, ist_now
from relay.core.tenants import TenantKeyExpired
from relay.db.models import Action, BrandSetting, Conversation, Ndr, Tenant
from relay.integrations.tms.client import TmsError, TmsRateLimited
from relay.integrations.tms.status import is_terminal
from relay.writeback.runner import MAX_READ_CHECKS

KINDS = ("reattempt", "address", "prepaid", "rto")
OPEN = ("pending", "in_flight", "uncertain", "acknowledged")
LIVE = (*OPEN, "verified")
FINISHED = ("resolved", "closed", "opted_out")
UNNAMED = "desk"  # what the page sends for an operator who gave no name
PATIENCE_S = 5  # how long somebody waits for the next free request to the TMS
# Sentences the operator can send in the customer's language, already reviewed as templates.
REPLIES = {"day": "ask_both", "address": "address", "return": "refusal", "payment": "prepaid"}
REFUSALS = {
    "past": "That day has passed.",
    "too_far": "The courier takes bookings up to three days ahead.",
    "sunday": "There is no delivery on Sundays.",
    "today_closed": "Today's slots have already started.",
    "slot_passed": "That slot has already started today.",
}


class Refused(Exception):
    """The change is not possible now; the text is for the operator. The app has
    its own sentence for each `code`, in the customer's language."""

    def __init__(self, text: str, code: str = "moved_on"):
        super().__init__(text)
        self.code = code


class Invalid(Refused):
    """The operator's input has to change first."""


# --- which cases need a person -------------------------------------------------

def needs_person():
    """SQL: a person has to act. The queue, its counts and the case view share it."""
    opt_out_stuck = exists().where(
        Action.conversation_id == Conversation.id,
        Action.kind == "opt_out",
        or_(Action.status == "failed", and_(Action.status.in_(OPEN), Action.escalated)),
    )
    return or_(
        and_(
            Conversation.opted_out.is_(False),
            or_(Conversation.state == "escalated", Conversation.human_takeover),
        ),
        and_(Conversation.state == "opted_out", opt_out_stuck),
    )


def view_of():
    """SQL: the queue tab a case belongs to. Every case is in exactly one."""
    return case(
        (needs_person(), "needs"),
        (and_(~Conversation.opted_out, Conversation.waiting_for_slot), "active"),
        (or_(Conversation.opted_out, Conversation.state.in_(FINISHED)), "done"),
        else_="active",
    )


def counts(session: Session, *where) -> dict[str, int]:
    """How many cases each tab holds. `waiting`: those in "needs" that no operator has taken."""
    tab = view_of().label("tab")
    untaken = func.count().filter(Conversation.human_takeover.is_(False))
    rows = session.execute(
        select(tab, func.count(), untaken).select_from(Conversation).join(Ndr, Conversation.ndr_pk == Ndr.id).where(*where).group_by(tab)
    )
    found, waiting = {}, 0
    for name, n, nobody_on_it in rows:
        found[name] = n
        if name == "needs":
            waiting = nobody_on_it
    return {"needs": 0, "active": 0, "done": 0, **found, "all": sum(found.values()), "waiting": waiting}


# --- what is possible on one case ----------------------------------------------

def _unknown(action: Action) -> bool:
    """Sent, but the TMS never confirmed it, and nobody has checked since."""
    return action.status in OPEN and action.escalated and action.settled_at is None


def _on_its_way(ndr: Ndr, actions: list[Action]) -> bool:
    return not is_terminal(ndr.tms_status) and not any(a.kind == "rto" and a.status in LIVE for a in actions)


def _standing(actions: list[Action], now_ist: datetime) -> set[str]:
    """The changes in place. A booking whose time has passed is not: another can be made."""
    return {a.kind for a in actions if a.status in LIVE and not (a.kind == "reattempt" and is_over(a.payload, now_ist))}


def _possible(conv: Conversation, ndr: Ndr, actions: list[Action], now_ist: datetime) -> list[str]:
    if conv.opted_out or is_terminal(ndr.tms_status):
        return []
    live = _standing(actions, now_ist)
    if "rto" in live or any(a.status in OPEN and a.status != "acknowledged" for a in actions):
        return []
    if any(_unknown(a) for a in actions):
        return []
    return [
        kind for kind in KINDS
        if kind not in live and (kind != "prepaid" or (ndr.payment_mode or "COD").upper() == "COD")
    ]


def customer_changes(conv: Conversation, ndr: Ndr, actions: list[Action], brand: BrandSetting | None, now_ist: datetime) -> list[str]:
    """What the customer can change alone, in the app. The brand's rules apply as
    in the chat, and a case that is with a person stays with that person."""
    if waits_for_team(conv) or conv.escalation_reason == CLOSED_BY_DESK:
        return []
    if brand and brand.languages and conv.language not in brand.languages:
        return []
    coming = "reattempt" in _standing(actions, now_ist)
    return [
        kind for kind in _possible(conv, ndr, actions, now_ist)
        if (brand is None or kind in brand.actions_enabled) and not (kind == "rto" and coming)
    ]


def open_days(clock: Clock) -> list[dict[str, Any]]:
    now = ist_now(clock)
    return [{"date": day.isoformat(), "slots": list(open_slots(day, now))} for day in eligible_dates(now.date(), now)]


def options(session: Session, clock: Clock, conv: Conversation, ndr: Ndr, actions: list[Action]) -> dict[str, Any]:
    now = ist_now(clock)
    return {
        "view": session.scalar(select(view_of()).where(Conversation.id == conv.id)),
        "actions": _possible(conv, ndr, actions, now),
        "dates": open_days(clock),
        "courier": not conv.opted_out and _on_its_way(ndr, actions),
        "recheck": any(_unknown(a) for a in actions),
        "replies": {name: templates.render(key, conv.language, now) for name, key in REPLIES.items()},
    }


# --- the buttons ----------------------------------------------------

def _case(session: Session, cid: str) -> tuple[Conversation, Ndr, list[Action]]:
    conv = session.get(Conversation, cid, with_for_update=True)
    if conv is None:
        raise ConversationNotFound(cid)
    ndr = session.get(Ndr, conv.ndr_pk)
    assert ndr is not None
    actions = session.scalars(select(Action).where(Action.ndr_pk == ndr.id).order_by(Action.created_at)).all()
    return conv, ndr, list(actions)


def _why_not(conv: Conversation, ndr: Ndr, actions: list[Action], kind: str) -> str:
    if conv.opted_out:
        return "The customer opted out. Nothing can be changed from here."
    if not _on_its_way(ndr, actions):
        return "This shipment is finished or on its way back."
    if any(_unknown(a) or (a.status in OPEN and a.status != "acknowledged") for a in actions):
        return "An earlier change is still being confirmed by the TMS."
    if kind == "reattempt":
        return (
            "A delivery is already booked. A second booking would send the courier twice, "
            "so change the date in the TMS, then mark this case done."
        )
    if kind == "prepaid" and (ndr.payment_mode or "COD").upper() != "COD":
        return "This order is already prepaid."
    return "This change is already in place."


def _booking(engine: Engine, day: str | None, slot: str | None) -> dict[str, Any]:
    try:
        wanted = date.fromisoformat(day or "")
    except ValueError:
        raise Invalid("Pick a day.", "slot_gone") from None
    if slot not in ("morning", "afternoon", "evening"):
        raise Invalid("Pick a time of day.", "slot_gone")
    issue = check_booking(wanted, slot, ist_now(engine.clock))
    if issue:
        raise Invalid(REFUSALS.get(issue, "That day or time cannot be booked."), "slot_gone")
    return {"date": wanted.isoformat(), "slot": slot}


def _sealed_address(engine: Engine, cid: str, address: dict[str, str] | None) -> dict[str, Any]:
    fields = {name: str((address or {}).get(name) or "").strip() for name in ("line1", "landmark", "city", "pincode")}
    if not all(fields.values()):
        raise Invalid("Fill in the house and street, landmark, city and PIN code.", "fill_in")
    if not any(c.isdigit() for c in fields["line1"]) and _letters(fields["line1"]) < 5:
        raise Invalid("Write the house number and the street.", "house")
    if not _is_name(fields["landmark"]):
        raise Invalid("Write a landmark near the house.", "landmark")
    if not _is_name(fields["city"]):
        raise Invalid("Write the name of the city.", "city")
    if not delivers_to(engine, cid, fields["pincode"]):
        raise Invalid("The courier does not deliver to this PIN code.", "pin")
    if spot := place.find(str((address or {}).get("place") or ""))[0]:
        fields["digipin"] = spot
    return {"sealed": engine.vault.encrypt_json(fields)}


def _letters(text: str) -> int:
    return sum(unicodedata.category(c)[0] in "LM" for c in text)


def _is_name(text: str) -> bool:
    return _letters(text) >= (3 if text.isascii() else 2)  # KFC and Goa, मऊ


def delivers_to(engine: Engine, cid: str, pin: str) -> bool:
    """Whether the courier serves this PIN code. Somebody waits for the answer,
    so a short wait for the next free request to the TMS is better than a refusal."""
    if not (pin.isascii() and pin.isdigit() and len(pin) == 6 and pin[0] != "0"):
        raise Invalid("The PIN code needs six digits.", "pin")
    with engine.sf() as session:
        conv = session.get(Conversation, cid)
        if conv is None:
            raise ConversationNotFound(cid)
        tenant = session.get(Tenant, conv.tenant_id)
        session.expunge(tenant)
    try:
        with engine.tms_for_tenant(tenant) as client:
            try:
                found = client.check_pincode(pin)
            except TmsRateLimited as limit:
                if limit.retry_after > PATIENCE_S:
                    raise
                time.sleep(limit.retry_after)
                found = client.check_pincode(pin)
    except TmsRateLimited as limit:
        raise Refused(
            f"The TMS takes no more requests this minute. Try again in {math.ceil(limit.retry_after)} seconds.", "pin_wait"
        ) from None
    except (TmsError, TenantKeyExpired, ValueError):
        raise Refused("The PIN code could not be checked just now. Try again.", "pin_wait") from None
    return isinstance(found, dict) and found.get("valid", True) is True and found.get("serviceable") is True


def switched_off(brand: BrandSetting | None) -> list[str]:
    """The changes this brand does not want. Relay never offers them; an operator
    can still make one, with a name and a reason that stay in the record."""
    return [kind for kind in KINDS if brand and kind not in brand.actions_enabled]


def solve(
    engine: Engine,
    cid: str,
    kind: str,
    *,
    agent: str | None,
    exception: str | None = None,
    day: str | None = None,
    slot: str | None = None,
    address: dict[str, str] | None = None,
) -> Action:
    """Store the change the customer agreed to and send it. Relay has the chat
    again from here: it tells the customer the outcome, or the case comes back.
    `agent` is the operator, or None when the customer chose it in the app."""
    source = "Customer agreed with the delivery desk" if agent else "Customer chose this in the app"
    if kind == "reattempt":
        payload = _booking(engine, day, slot)
    elif kind == "address":
        payload = _sealed_address(engine, cid, address)
    else:
        payload = {"mode": "prepaid"} if kind == "prepaid" else {"reason": source}

    with engine.sf.begin() as session:
        conv, ndr, actions = _case(session, cid)
        now_ist = ist_now(engine.clock)
        if kind not in _possible(conv, ndr, actions, now_ist):
            raise Refused(_why_not(conv, ndr, actions, kind))
        brand = engine.brand_policy(session, conv.tenant_id, ndr.brand)
        against = bool(agent) and kind in switched_off(brand)
        if against and not (exception and agent != UNNAMED):
            raise Invalid(f"{ndr.brand} has switched this change off. Write your name and choose why it is needed.")
        if not agent:
            if kind not in customer_changes(conv, ndr, actions, brand, now_ist):
                raise Refused("The customer cannot make this change alone.")
        now = engine.clock.now()
        action_id = uuid.uuid4()
        if kind == "reattempt":
            engine.lapse(session, conv)  # one whose time has passed
            # The reference lets reconciliation recognise this exact write.
            payload["note"] = f"{source}. Ref RL-{action_id.hex[:12]}"
        conv.proposal_version += 1
        action = Action(
            id=action_id,
            tenant_id=conv.tenant_id,
            conversation_id=conv.id,
            ndr_pk=ndr.id,
            awb=ndr.awb,
            kind=kind,
            proposal_version=conv.proposal_version,
            idempotency_key=uuid.uuid4(),
            payload=payload,
            status="pending",
            attempt_count=0,
            next_attempt_at=now,
            created_at=now,
            updated_at=now,
        )
        try:
            with session.begin_nested():
                session.add(action)
                session.flush()
        except IntegrityError:
            raise Refused("This change is already in place.") from None
        conv.proposal_date = date.fromisoformat(payload["date"]) if kind == "reattempt" else None
        conv.proposal_slot = payload["slot"] if kind == "reattempt" else None
        conv.workflow, conv.draft, conv.state = kind, {}, "booking"
        conv.escalation_reason = None
        conv.unclear_count = 0
        conv.human_takeover = False
        conv.followup_due_at = None
        conv.updated_at = now
        audit.record(
            session,
            engine.clock,
            kind="action.requested",
            actor="agent" if agent else "customer",
            **({"agent": agent} if agent else {"via": "app"}),
            **({"exception": exception} if against else {}),
            action_id=action.id,
            action=kind,
            customer_agreed=True,
            idempotency_key=str(action.idempotency_key),
            payload={k: payload[k] for k in ("date", "slot") if k in payload},
            **engine._ctx(conv),
        )
    return engine.runner.run_until_settled(action_id, engine.settings.chat_write_deadline_s)


def recheck(engine: Engine, cid: str, *, agent: str) -> Action:
    """Ask the TMS once more about a write it never confirmed: the timeline is
    read first, and a resend uses the same key, so nothing can happen twice."""
    with engine.sf.begin() as session:
        conv, _, actions = _case(session, cid)
        action = next((a for a in actions if _unknown(a)), None)
        if action is None:
            raise Refused("There is no unconfirmed change to check.")
        now = engine.clock.now()
        action.escalated = False
        action.next_attempt_at = now
        action.lease_owner = action.lease_expires_at = None
        # One read settles it or hands it straight back to the operator.
        action.evidence = {**(action.evidence or {}), "verify_checks": MAX_READ_CHECKS - 1, "reconcile_checks": MAX_READ_CHECKS - 1}
        action.customer_notified = action.status == "acknowledged"  # told on the acknowledgement
        action.updated_at = conv.updated_at = now
        conv.human_takeover = False
        audit.record(
            session, engine.clock, kind="action.recheck", actor="agent", agent=agent, action_id=action.id, **engine._ctx(conv)
        )
        action_id = action.id
    return engine.runner.run_until_settled(action_id, engine.settings.chat_write_deadline_s)


def _a_name(text: str) -> bool:
    """Letters of any script, with spaces, full stops, hyphens and apostrophes:
    it is shown to a customer, so it can carry no number, link or markup."""
    kinds = [unicodedata.category(c)[0] for c in text if c not in " .-'’\u200c\u200d"]
    return not text or (text[0].isalpha() and all(kind in "LM" for kind in kinds) and not re.search(r"\.\w{2,}$", text))


def name_courier(engine: Engine, cid: str, *, agent: str, name: str, phone: str) -> bool:
    """Show the customer who brings the parcel; no name takes the person off
    again. Once a delivery is booked Relay also writes it in the chat. The
    number stays on the page and is encrypted here. True when Relay wrote."""
    name, digits = " ".join(name.split()), re.sub(r"[\s().-]", "", phone)
    if not name and digits:
        raise Invalid("Write the delivery person's name.")
    if not _a_name(name):
        raise Invalid("Use only letters in the name.")
    number = re.fullmatch(r"(?:\+?91|0)?([6-9]\d{9})", digits)
    if digits and not number:
        raise Invalid("Write a mobile number with ten digits, or leave it empty.")
    courier = {"name": name, "phone": f"+91{number[1]}" if number else None}
    with engine.sf.begin() as session:
        conv, ndr, actions = _case(session, cid)
        if conv.opted_out:
            raise Refused("The customer opted out, so their chat is closed.")
        if not _on_its_way(ndr, actions):
            raise Refused("This shipment is finished or on its way back.")
        before = engine.vault.decrypt_json(ndr.courier_enc) if ndr.courier_enc else {"name": "", "phone": None}
        if before == courier:
            return False
        ndr.courier_enc = engine.vault.encrypt_json(courier) if name else None
        conv.updated_at = engine.clock.now()
        audit.record(
            session, engine.clock, kind="courier.named" if name else "courier.removed", actor="agent", agent=agent,
            phone=bool(number), **engine._ctx(conv),
        )
        booked = conv.state == "resolved" and any(a.kind == "reattempt" and a.status in ("acknowledged", "verified") for a in actions)
        if not (name and booked and engine._can_message(conv)):
            return False
        engine._say(session, conv, "courier_known", **engine.courier_message(conv, ndr))
        return True


def finish(engine: Engine, cid: str, *, agent: str, checked: bool = False) -> None:
    """The operator dealt with it. Anything the customer asks for later brings
    the case back; an unknown TMS result needs the operator's word first."""
    with engine.sf.begin() as session:
        conv, _, actions = _case(session, cid)
        now = engine.clock.now()
        for action in actions:
            if action.status not in OPEN or action.settled_at is not None:
                continue
            if not action.escalated:
                if action.status == "acknowledged":
                    continue  # accepted; Relay is only waiting to see it on the timeline
                raise Refused("A change is still being confirmed by the TMS. Try again in a moment.")
            if not checked:
                raise Refused("The TMS has not confirmed the last change. Check it in the TMS first.")
            action.settled_at = action.updated_at = now
            audit.record(
                session, engine.clock, kind="action.checked_by_desk", actor="agent", agent=agent,
                action_id=action.id, status=action.status, **engine._ctx(conv),
            )
        engine.calls.stop(session, conv, "closed")
        conv.human_takeover = False
        conv.followup_due_at = None
        conv.updated_at = now
        if conv.waiting_for_slot:
            conv.draft = {}
        if conv.state != "resolved":
            conv.state = "closed"
            conv.escalation_reason = CLOSED_BY_DESK
        audit.record(session, engine.clock, kind="conversation.closed", actor="agent", agent=agent, **engine._ctx(conv))
