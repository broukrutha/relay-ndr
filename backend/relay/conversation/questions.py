"""Ordinary talk: greetings, thanks and the questions people ask about a parcel.

`topic()` names what is asked, from the word lists of the customer's language.
`answer()` picks the reply, from facts on the shipment only. Nothing here
decides anything: after an answer the engine repeats its open question.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from relay.conversation.nlu import Message, Parsed
    from relay.db.models import Ndr

# In this order: "when will the delivery boy come" is about the time, "what
# happened to my order" about the reason, not the contents.
_TOPICS = ("about", "time", "amount", "why", "where", "what")
_ABOUT_US = ("my_order", "parcel", "delivery_talk", "deliver_verbs", "calls", "booking", "prepaid", "address")
_HAND = ("give", "hand", "handover", "leave", "drop", "deliver")  # "give it to my neighbour"
_ASKING = re.compile(  # how a question opens when nobody types the "?"
    r"(is|are|can|could|will|would|do|does|did|has|have|should|may|shall)"
    r" (it|you|u|i|we|they|he|she|this|that|the|there|my|your|any|anyone|someone)\b"
)
_SHORT = 6  # words: "how much?", "ekkada undi" need no mention of the parcel
WHY = {
    "CUSTOMER_NOT_REACHABLE": "why_unreachable",
    "FUTURE_DELIVERY_REQUESTED": "why_later",
    "ADDRESS_ISSUE": "why_address",
    "COD_NOT_READY": "why_payment",
    "CUSTOMER_REFUSED": "why_refused",
}
# Topics that need no second thought when they come up again.
SMALL_TALK = ("greeting", "thanks")
# Not questions, so nothing to answer twice: "my phone was on silent", "third time this happens".
REMARKS = ("missed_it", "unhappy")
# What Relay can say while a person has the case: the shipment's own facts, and manners.
KNOWN = (*SMALL_TALK, *REMARKS, "note", "about", "where", "why", "what", "amount", "courier")
# Asked beside a day, these still want an answer. "When" and "where" then get the day itself.
WITH_A_DAY = ("courier", "amount", "what", "note")


def topic(parsed: Parsed) -> str | None:
    """greeting, thanks, confused, courier, days, a remark, one of _TOPICS, "note" for the delivery person,
    "other" for a question Relay has no answer to, or None when nothing is asked."""
    m = parsed.message
    spoken = [i for i, word in enumerate(m.words) if word != ","]
    # The "who" of "intlo evaru leru", nobody at home, asks nothing.
    asked = "?" in m.text or "؟" in m.text or bool(m.at("questions") - m.at("missed_it") - m.at("nobody_came")) or asks(m)
    if m.at("nobody_came") - m.at("missed_it"):
        return "why"  # "I was at home, nobody came", but not "nobody was at home"
    if is_note(m) and not (asked and m.has("ask_why")):
        return "note"  # but not "why didn't he ring the bell"
    if m.has("which_days"):
        return "days"
    remark = next((name for name in REMARKS if m.has(name)), None) or ("missed_it" if m.has("leaves_home") and not m.has("ask_where") else None)
    if remark and not (remark == "missed_it" and asked):
        return remark
    if m.has("at_fault"):
        return "why"  # "what is wrong with my address"
    if spoken and all(m.is_(i, "who", "greeting", "vocatives") for i in spoken) and m.has("who"):
        return "about"  # "kaun?"
    if m.has("ask_courier") or _names_courier(m, spoken):
        return "courier"
    if m.has("ask_about"):
        return "about"
    if m.has("confused") or (asked and len(spoken) <= 2 and all(m.is_(i, "questions") for i in spoken)):
        return "confused"  # "what do you mean?", "what?"
    if len(spoken) <= _SHORT or any(m.has(name) for name in _ABOUT_US):
        found = next((name for name in _TOPICS if m.has("ask_" + name)), None)
        if found:
            return found
    if m.has("not_received"):
        return "where"
    if m.has("thanks"):
        return "thanks"
    if m.has("greeting"):
        rest = [i for i in spoken if not m.is_(i, "greeting", "vocatives", "filler")]
        if len(rest) <= (0 if asked else 2):
            return "greeting"
    return "other" if asked or m.has("pay_at_door") else None


def asks(m: Message) -> bool:
    """A question, with or without its "?": "is it fragile", "card machine hai kya"."""
    if m.text.rstrip().endswith(("?", "؟")) or m.has("pay_at_door"):
        return True
    said = [i for i in range(len(m)) if m.words[i] != "," and not m.is_(i, "greeting", "vocatives")]
    if said and _ASKING.match(" ".join(m.words[said[0]:])):
        return True
    said = [i for i in said if not m.is_(i, "filler")]
    return len(said) > 1 and any(m.is_(i, "questions") for i in (said[0], said[-1]))


def is_note(m: Message) -> bool:
    """Something the person at the door should know: "call before you come",
    "leave it with security", "my brother will take it"."""
    if m.has("note") or (m.has("call_ahead") and not m.has("not_past")):
        return True
    for start, end in m.spans("receivers"):
        clause = m.clause(start)
        if any(m.is_(i, "receives") for i in clause if i >= end) or any(m.words[i] in _HAND for i in clause if i < start):
            return True
    return False


def agrees_first(m: Message) -> bool:
    """"yes, and leave it with security", but not "giving it to security is fine"."""
    first = next((i for i in range(len(m)) if not m.is_(i, "filler", "vocatives")), None)
    return first is not None and m.is_(first, "yes", "do_it")


def _names_courier(m: Message, spoken: list[int]) -> bool:
    """"delivery boy name", "delivery wala kaun hai", but not "the rider was rude"."""
    asked = m.at("contact_words") | m.at("questions")
    return any(
        len(spoken) <= 3 or any(start - 3 <= i < start or end <= i < end + 3 for i in asked)
        for start, end in m.spans("courier_person")
    )


def answer(name: str, ndr: Ndr, courier: dict[str, Any] | None) -> tuple[str, dict[str, Any]]:
    """(template, values) that answers the question."""
    if name == "greeting":
        return "hello", {}
    if name == "thanks":
        return "welcome", {}
    if name == "note":
        return "noted", {}
    if name in REMARKS:
        return ("no_problem" if name == "missed_it" else "sorry"), {}
    if name == "about":
        return "about", {}
    if name == "time":
        return "what_time", {}
    if name == "where":
        return "where", {}
    if name == "why" and ndr.reason_code in WHY:
        return WHY[ndr.reason_code], {}
    if name == "what" and ndr.item:
        return "what", {"item": ndr.item}
    if name == "amount":
        if (ndr.payment_mode or "").upper() == "PREPAID":
            return "pay_prepaid", {}
        if ndr.cod_amount:
            return "pay_cod", {"amount": rupees(ndr.cod_amount)}
    if name == "courier":
        return ("courier_known", courier) if courier else ("courier_unknown", {})
    return "cant_answer", {}


def rupees(amount: float) -> str:
    """₹1,23,456 the Indian way, without needless decimals."""
    whole, _, part = f"{amount:.2f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join([*groups, tail]) + ("" if part == "00" else "." + part)
