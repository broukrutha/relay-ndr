"""When does a customer agree? Only when the whole message is a yes.

Looking for doubt ("maybe", "let me ask my wife", "yes, tell me") can never be
complete: people hesitate in more ways than any list holds, and each one missed
changes a real shipment. So it is the other way round. Every word must belong
to a yes: the yes itself, politeness, or the change Relay has just named. One
word that does not, in any language, and Relay writes nothing and asks again.
An agreeable phrase missing from the lists costs the customer one more "yes".
"""

from __future__ import annotations

import re
from itertools import takewhile

from relay.conversation.intents import keeps_address
from relay.conversation.nlu import Message, Parsed
from relay.conversation.questions import another_house, asks, asks_in_order, is_note, only_a_time, own_door

# "ok bhai, do it, thanks"
_YES = ("yes", "yes_alone", "do_it", "do_it_objects", "vocatives", "thanks", "beside_yes", "particles", "be")
# The change itself, said again: "yes, return it" to "Return this parcel?"
_NAMED = {
    "reattempt": ("deliver_verbs", "booking", "beside_booking", "home"),
    "address": ("beside_address",),
    "prepaid": ("prepaid", "beside_payment"),
    "rto": ("rto", "rto_weak", "beside_return"),
}
_BESIDE = {"reattempt": "beside_booking", "address": "beside_address", "prepaid": "beside_payment", "rto": "beside_return"}
# Things, not agreement: "yes, my parcel" says nothing yet, "yes, send my parcel" does.
_THINGS = ("parcel", "my_order", "beside_things")
# Whatever else is said, these leave the answer open.
_OPEN = ("conditional", "before_booking", "pause_request", "recognised", "sooner_later", "complaint", "unhappy", "no_promise")
_HAND_OVER = ("give", "hand", "handover", "leave", "drop", "deliver")
_AT = {"at", "on", "to", "the", "pe", "par", "me", "mein", "पर", "पे", "में"}
# Words that go with a day or an hour, and mean something else without one: "yes, about that ..."
_WITH_A_TIME = {"about", "around", "in", "on", "at", "by", "for", "between", "coming", "aane", "karib", "करीब", "tak", "तक", "time", "slot"}

# "yes, send it again" asks for another delivery, not for a payment link, an address or a return.
_AGAIN = {"మళ్ళీ", "మళ్లీ", "malli", "phir", "fer", "fari", "farithi", "puni", "veendum", "dobara", "फिर", "दोबारा"}


# Calling before arrival is a delivery instruction. Calling before the
# booking is a prerequisite and cannot be swallowed by a free-form note.
_BEFORE_BOOKING = re.compile(
    r"\bbefore\s+(?:(?:you|we|i)\s+)?(?:book|reschedul|schedul|confirm|chang|process|finali[sz])\w*|"
    r"\b(?:book|confirm|schedule)\w* (?:karne )?se peh?le|(?:बुक|कन्फर्म|पुष्टि).{0,14}पहले|"
    r"(?:பதிவு|உறுதி).{0,18}முன்|\b(?:call|ring|ask|check)(?: me| us)? first\b|"
    r"(?<!se )\bpeh?le (?:mujhe |ek baar )?(?:call|phone) (?:karo|kariye|kijiye|kar lo)\b|(?<!से )पहले (?:मुझे )?(?:कॉल|फोन|फ़ोन) (?:करो|करिए|कीजिए|कर लो)",
    re.I,
)


# What people add to a yes, by topic: the lists it needs a word of, and the list of words that may
# stand around them. Each topic is closed: "bhai ke ghar pe" is another house, "I need time" a doubt.
_ADDED = (
    (("at_home",), "at_home_beside"),  # "I'm around all evening"
    (("cash_at_hand", "kept_ready"), "cash_beside"),  # "haan, paise ready rakhunga"
    (("needs_it",), "needs_it_beside"),  # "I need it that day"
    (("waits",), "waits_beside"),  # "okay, will wait"
    (("comes_down",), "comes_down_beside"),  # "neeche aa jaunga"
    (("with_care",), "with_care_beside"),  # "it's a gift, please be careful"
    (("in_time",), "in_time_beside"),  # "please send him on time"
)


def _covered(m: Message, *names: str) -> set[int]:
    return {i for name in names for i in m.at(name)}


def _note(m: Message) -> set[int]:
    """The words of a note for the delivery person: "yes, my brother will take it"."""
    if not is_note(m):
        return set()
    starts = [start for name in ("note", "call_ahead") for start, _ in m.spans(name)]
    for start, _ in m.spans("receivers"):
        clause = [i for i in m.clause(start) if i <= start]
        first = next((i for i in clause if m.words[i] in _HAND_OVER), start)
        starts.append(first - 1 if m.is_(first - 1, "own") else first)
    return {i for start in starts for i in m.clause(start) if i >= start}


def _added(p: Parsed) -> set[int]:
    """The parts of the message, between commas, that only add something about these topics."""
    m, out = p.message, set()
    times = m.used | {i for mention in m.mentions for i in range(mention.start, mention.end)} if p.has_fields else set()
    for start in [0, *(i + 1 for i, word in enumerate(m.words) if word == ",")]:
        part = [i for i in m.clause(start) if m.word(i) != ","]
        topics = [(keys, beside) for keys, beside in _ADDED if all(any(m.is_(i, key) for i in part) for key in keys)]
        if not topics or asks_in_order(m, part):
            continue
        known = _covered(m, "yes", "yes_alone", "thanks", "vocatives", "and_words", "small_words", "that_time", "on_arrival") | times
        for keys, beside in topics:
            known |= _covered(m, *keys, beside)
            if beside in ("with_care_beside", "in_time_beside", "needs_it_beside"):
                known |= m.at("deliver_verbs")  # "deliver it to my brother home" names a place, so not with "at_home"
        if known.issuperset(part):
            out.update(part)
    return out


def _says_yes(p: Parsed, kind: str) -> bool:
    m = p.message
    if kind == "address" and keeps_address(m) == {"all"}:
        return True  # "the address is correct" to "Use this corrected address?"
    if p.yes or kind != "rto" or p.changes or m.has("keep_order") or m.has("leave_it"):
        return p.yes
    # "yes, cancel the order": to a return, the "no" in it is the request itself
    request = _covered(m, "rto", "rto_weak")
    return bool(m.at("yes") - request) and m.at("no") - m.at("neutral") <= request


def _known(p: Parsed, kind: str) -> set[int]:
    """The words that belong to a yes to this change."""
    m = p.message
    named = _covered(m, *_NAMED[kind])
    loose = (set() if p.has_fields else _WITH_A_TIME) | (set() if kind == "reattempt" else _AGAIN)
    known = _covered(m, *_YES) | {i for i in m.at("filler") if m.words[i] not in loose}
    if kind in ("prepaid", "rto"):
        if m.has(kind):  # "yes, send the link", "yes, send it back"
            known |= m.at("deliver_verbs")
        else:  # "ok, deliver it" does not agree to a return
            known -= m.at("deliver_verbs") - _covered(m, "do_it", "beside_yes")
    if kind == "rto" and named:
        known |= m.at("send_back")
    known |= named
    if kind == "reattempt" and p.yes:
        known |= m.at("soon")  # "haan jaldi bhejo": yes to the day Relay has just named
    if kind == "reattempt" and p.has_fields:  # the caller compares the day and the slot with what was offered
        known |= m.used | _covered(m, "hour_words", "hour_at", "day_marks")
        known |= {i for mention in m.mentions for i in range(mention.start, mention.end) if mention.label != "now"}
    if kind in ("reattempt", "address"):
        known |= _note(m)
        if keeps_address(m) == {"all"}:  # "yes, to the same address", "haan, usi pate par"
            known |= _covered(m, "place_stands", "place_no_fault", "place_polite")
            known |= {i for start, end in m.spans("place_stands") for i in (start - 2, start - 1, end) if m.word(i) in _AT}
    if kind == "reattempt":
        known |= _added(p) | m.at("keep_order")
        if not m.at("deliver_verbs"):  # "yes, deliver to flat 14" names a place: asked again
            known |= own_door(m)
    if m.has("thanks") or m.has("do_it") or m.has("booking"):  # "book it, bye"; "ok bye" may be a no
        known |= m.at("good_night")
    # "yes, send the parcel" agrees to no payment
    things = _covered(m, "beside_things") - _covered(m, "parcel", "my_order") if kind == "prepaid" and not m.has("prepaid") else _covered(m, *_THINGS)
    if (m.at("do_it") | named) - things or len({m.words[i] for i in m.at("yes") - things}) > 1:
        known |= things
    return known


def agrees_and_names_a_time(p: Parsed) -> bool:
    """"Yes, and send it tomorrow evening", "yes, please hurry" to a question about the payment or
    the address: a yes in front, and behind it a day, a slot or "fast" and nothing else. "Ok,
    tomorrow evening" may as well mean "just bring it", so a weak yes is asked again."""
    m = p.message
    in_front = takewhile(lambda i: m.is_(i, "yes", "yes_alone", "vocatives", "plain_yes") or m.words[i] == ",", range(len(m.words)))
    names_one = p.has_fields or p.soon or p.date_ambiguous  # just after midnight Relay asks which day "tomorrow" is
    if not (p.yes and names_one and any(m.is_(i, "plain_yes") for i in in_front)) or p.no or p.changes:
        return False
    if p.past_day or p.slot_unavailable or p.hour_ambiguous or p.excludes:
        return False
    if any(mark in m.text for mark in "?？؟") or m.has("conditional") or m.has("pause_request") or _BEFORE_BOOKING.search(m.text):
        return False
    return only_a_time(p, beside=("yes", "do_it", "thanks", "beside_yes", "particles", "and_words", "soon", "parcel", "my_order", "beside_things"))


def agrees(p: Parsed, kind: str) -> bool:
    """A plain yes to the proposed change of this kind: reattempt, address, prepaid or rto."""
    kind = "rto" if kind == "refusal" else kind
    m = p.message
    # "yes, change it" agrees to a change of payment or of address, not to a day or a return
    if _BEFORE_BOOKING.search(m.text) or (kind == "reattempt" and another_house(m)):
        return False
    added = _added(p) if kind == "reattempt" else set()
    beside = own_door(m) | added if kind == "reattempt" else m.at(_BESIDE[kind]) if kind in ("prepaid", "address") else set()
    other = p.changes and not (m.at("change") <= beside)  # "दूसरी मंजिल", the second floor, is no other day
    if not _says_yes(p, kind) or other or any(mark in m.text for mark in "?？؟"):
        return False
    if m.at("questions") - m.at("neutral") - m.at("yes") - m.at("on_arrival") or asks(m) or _covered(m, *_OPEN) - m.at(_BESIDE[kind]) - (added & _covered(m, "recognised", "waits")):
        return False
    said = [i for i, word in enumerate(m.words) if word != ","]
    if any(asks_in_order(m, m.clause(i)) for i in said):  # "yes, will he be on time"
        return False
    if kind == "prepaid" and m.has("no_online"):
        return False
    if m.is_(said[-1], "particles") or (kind == "rto" and m.has("keep_order")):
        return False  # "haan toh ..." goes on
    known = _known(p, kind)
    if [m.words[i] for i in said if not m.is_(i, "yes")] == ["hi"]:
        return False  # a greeting here, not the Hindi "hi" of "haan wahi hi"
    return all(i in known for i in said)
