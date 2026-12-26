"""A customer who wants two things: "I'll pay online, bring it tomorrow evening."

Relay makes one change at a time, each after its own yes. What else was asked for waits in
the draft as `next`, and is offered as soon as the first change is made or turned down."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime, timedelta
from typing import Any

from relay.conversation.intents import intent
from relay.conversation.nlu import Parsed, parse
from relay.conversation.questions import only_a_time
from relay.core.text import canonical

TIME = ("date", "slot", "day_any", "slot_any")
EITHER = "?"  # behind a date: "tomorrow", said just after midnight, is that day or the next
# What may stand beside a day or a slot: "and please deliver it to my new address tomorrow evening, thanks"
_BESIDE = (
    "yes", "do_it", "thanks", "beside_yes", "particles", "and_words", "be", "parcel", "my_order", "beside_things", "own", "beside_address",
    "place_new", "place_address", "place_announces", "ask", "requests", "imperatives", "questions", "soon", "any_day",
)  # fmt: skip
_VERBS = ("deliver_verbs", "ask", "requests", "imperatives")
_CLAUSE = re.compile(r"[,;\n।]|[.!?:](?=\s|$)")


def names_time(wish: Mapping[str, Any]) -> bool:
    return any(name in wish for name in TIME)


def time_of(p: Parsed, now: datetime) -> dict[str, Any]:
    """The day and the slot a message asks for. "Tomorrow night" leaves the day: there is no delivery at night."""
    if p.past_day:
        return {}
    day = now.date().isoformat() + EITHER if p.date_ambiguous else p.date and p.date.isoformat()
    said = {"date": day, "slot": p.slot, "day_any": p.day_any, "slot_any": p.slot_any}
    return {name: value for name, value in said.items() if value}


def beside_address(text: str, fields: Mapping[str, str], now: datetime, language: str | None) -> dict[str, Any]:
    """The time and the payment in a message that gives an address: "14, Rose Lane, near SBI bank, tomorrow
    evening". `fields` is the address that was read from it. A part of the address names no time ("12 Morning
    Star Apartments"), and neither does a sentence about something else ("nobody came on Monday")."""
    rest = canonical(text)
    for value in fields.values():
        for part in (value, *value.split(",")):
            rest = rest.replace(part.strip(), ",", 1) if part.strip() else rest
    wish: dict[str, Any] = {}
    for clause in filter(str.strip, _CLAUSE.split(rest)):
        p = parse(clause, now, language)
        verb = any(p.message.has(name) for name in _VERBS)  # beside it one word may be new: "send it tomorrow, bhaiya"
        time = time_of(p, now)
        if time and not p.no and only_a_time(p, _BESIDE, unknown=1 if verb else 0):
            wish |= time
        elif intent(p) == "prepaid":
            wish["prepaid"] = True
    return wish


def as_said(wish: Mapping[str, Any], now: datetime, language: str | None) -> Parsed:
    """The time that waited, as if the customer named it now: a day may be over by then."""
    p = parse("", now, language)
    day = date.fromisoformat(wish["date"].removesuffix(EITHER)) if "date" in wish else None
    if day and wish["date"].endswith(EITHER):
        p.date_ambiguous = day == now.date()  # asked which of the two, until the first one is over
        day = None if p.date_ambiguous else day + timedelta(days=1)
    p.date = day
    p.slot, p.day_any, p.slot_any = wish.get("slot"), "day_any" in wish, "slot_any" in wish
    return p
