"""What a customer is asking for, beyond a day and a slot.

One classifier for every language: the word lists in lexicon.py and packs/
differ, the order of the checks does not. Runs locally; no message text
leaves the process.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from relay.conversation.nlu import Message, Parsed


def intent(parsed: Parsed) -> str | None:
    """Coarse intent of a parsed message. A day or slot in the same message
    outranks ambiguous refusal or frustration words: "cancel evening, make it
    morning" is a request, not a cancellation."""
    m = parsed.message
    dated = parsed.has_fields
    actionable = dated or any(any(c.isdigit() for c in word) for word in m.words)
    if m.has("complaint") and not dated:
        return "handoff"  # "your delivery boy was rude": about someone else, so not abuse
    if m.has("abuse") or (m.has("frustration") and not actionable):
        return "close_politely"
    if m.has("no_promise"):
        return "no_promise"
    about_address = bool(m.at("address") - _not_known(m)) and not m.has("address_same") and not (m.has("at_fault") and not actionable)
    if (
        any(not _names_place(m, *span) for span in m.spans("off_topic"))
        or (m.has("weather") and not dated and not m.has("missed_it") and not m.at("deliver_verbs") - m.at("weather"))
        or (m.has("shopping") and not dated and not m.has("phone_number"))
        or (m.has("match") and not about_address)
    ):
        return "redirect"
    curious = {i for start, _ in m.spans("ask_about") for i in m.clause(start)}  # "am I talking to a person?"
    noted = {i for start, _ in m.spans("note") for i in m.clause(start)}  # "tell him to call me from the gate"
    parting = {i for span in m.spans("handoff") if not m.at("goodbye").isdisjoint(range(*span)) for i in range(*span)}  # "call me later"
    if m.at("handoff") - curious - noted - parting - m.at("nobody_came") and not m.has("call_ahead") and not m.has("dont_call"):
        return "handoff"
    if m.has("keep_order"):
        return "recognised"  # "don't cancel": the parcel is wanted
    if (m.has("recognised") and not m.has("not_wanted")) or _ordered_by_family(m):
        return "recognised"
    if m.has("resend") and not (parsed.no or parsed.refuses or m.has("prohibit") or m.has("prepaid") or m.has("messages")):
        return "recognised"  # "send it again": the parcel is wanted
    not_today = _not_that_day(m)
    if m.at("rto") - m.unchanged - m.at("not_received") - _asked_why(m) - not_today or parsed.refuses:
        return "rto"
    weak = m.at("rto_weak") - m.at("say_again") - m.used - m.unchanged - _asked_why(m) - not_today
    if any(mention.label == "now" for mention in m.mentions):
        weak = weak - m.at("leave_it")  # "leave it for now" is no return
    if weak and not dated and not m.has("come_back") and not m.has("booking"):
        return "rto"
    paid = m.has("says_paid")  # "I already paid online": nothing to switch to
    if m.at("prepaid") - m.at("online_shopping") and not paid and not m.has("other_links") and not m.has("pay_at_door"):
        if m.has("no_online"):
            return None if dated else "redirect"
        return "prepaid"
    if _pays_by_phone(m) and not paid:
        return "prepaid"
    if about_address:
        return "address"
    if m.has("wants_it") and not (parsed.no or m.has("not_wanted")):
        return "recognised"  # "I want my delivery": last, because "but at my new address" says more
    if m.has("can_help") and not dated:
        return "redirect"
    if m.has("help") and not (dated or parsed.yes or parsed.no or m.has("thanks")):
        return "handoff"
    return None


def wants_courier_number(parsed: Parsed) -> bool:
    """"delivery boy ka number do", and nothing else a person is needed for."""
    m = parsed.message
    numbers = m.at("contact_words")
    return m.has("courier_person") and all(not numbers.isdisjoint(range(*span)) for span in m.spans("handoff"))


def wants_call(parsed: Parsed) -> bool:
    """"Call", "call me please", "naaku call cheyandi": a call, now. Not a call from
    the delivery person, not one at a later time, and not a person by name."""
    m = parsed.message
    another = any(m.has(name) for name in ("dont_call", "call_ahead", "another_call", "courier_person", "questions"))
    if another or parsed.no or parsed.has_fields or parsed.other_time:
        return False
    said = {i for i, word in enumerate(m.words) if word != "," and not m.is_(i, "vocatives", "filler")}
    if m.has("calls") and said <= m.at("calls") | m.at("just_a_call"):
        return True
    asked = m.spans("handoff")
    return bool(asked) and intent(parsed) == "handoff" and not m.has("complaint") and all(
        any(m.is_(i, "calls", "call_me") for i in range(*span)) for span in asked
    )


def _pays_by_phone(m: Message) -> bool:
    """"can I scan and pay", "phone se paise bhej du", "send me the scanner".
    The delivery person's own QR code or machine is for the team to answer."""
    if m.has("money_moved") or m.has("no_online") or m.has("courier_person") or m.has("pay_at_door"):
        return False
    return m.has("scanner_please") or (m.has("pays_by") and bool(m.at("money") - m.at("pays_by")))


def _not_that_day(m: Message) -> set[int]:
    """"I don't want the parcel today", "aaj nahi chahiye": the day is refused,
    not the parcel. "nahi chahiye, kal bhi mat aana" refuses both."""
    out: set[int] = set()
    no = m.at("no")
    for mention in m.mentions:
        for start, end in (*m.spans("rto"), *m.spans("rto_weak")):
            # "ajke chai na, kal chai": another day is wanted
            other = any(o.status == "live" and o.start >= end for o in m.mentions)
            if mention.status != "negated" and not other:
                continue
            follows = end == mention.start and not any(i >= mention.end for i in no & set(m.clause(mention.start)))
            after = mention.end <= start and set(range(mention.end, start)) <= m.at("deliver_verbs")  # "kal delivery nahi chahiye"
            if (follows or after) and no & set(range(start, end)):
                out.update(range(start, end))
    return out


def _asked_why(m: Message) -> set[int]:
    """"why was my order cancelled?", "cancel kyun hua": a question, not a request."""
    why = m.at("ask_why")
    return {
        i for start, end in (*m.spans("rto"), *m.spans("rto_weak")) for i in range(start, end)
        if any(w in m.clause(start) and (start - 5 <= w < start or end <= w < end + 2) for w in why)
    }


def _ordered_by_family(m: Message) -> bool:
    """"I didn't, my wife ordered it": the customer knows the order after all."""
    return any(
        any(start <= s and all(m.words[i] != "," for i in range(end, s)) for s, _ in m.spans("ordered"))
        and not any(s >= start for s, _ in m.spans("not_wanted"))
        for start, end in m.spans("family")
    )


def _not_known(m: Message) -> set[int]:
    """The "पता" of "मुझे नहीं पता": the word for an address also means known. Not in
    "नहीं, पता बदलना है" or "नहीं पता बदलना है", which is about the address."""
    ends = (",", "है", "हैं", "था", "थी", "थे", "ਹੈ", "ਸੀ", "ہے", "تھا")
    return {
        i for i in m.at("address")
        if m.words[i] in ("पता", "ਪਤਾ", "پتہ", "پتا") and i and m.is_(i - 1, "no") and (i + 1 == len(m) or m.words[i + 1] in ends)
    }


def _names_place(m: Message, start: int, end: int) -> bool:
    """"near the cinema", "film city road": a landmark, not another topic."""
    return any(m.is_(i, "place_near") for i in range(max(0, start - 2), start)) or any(
        m.is_(i, "place_beside", "place_words") for i in range(end, end + 2)
    )


def conditional(parsed: Parsed) -> bool:
    """"yes, but ..." is not a plain yes."""
    return parsed.message.has("conditional")
