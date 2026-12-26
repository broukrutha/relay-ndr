"""What a customer is asking for, beyond a day and a slot.

One classifier for every language: the word lists in lexicon.py and packs/
differ, the order of the checks does not. Runs locally; no message text
leaves the process.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from relay.conversation.questions import another_house, own_door
from relay.conversation.scripts import normalise

if TYPE_CHECKING:
    from relay.conversation.nlu import Message, Parsed

# English puts its "not" in front of what it denies, the other languages behind it.
_NOT = frozenset("not isn't wasn't aren't don't doesn't didn't never".split())
_SMALL = frozenset("the a my at to in on this that our is it".split())
# "right opposite the bank" says where the house is, not that the address is right.
_PLACED = frozenset("opposite opp behind next near beside side turn hand after before across in at there outside now away".split())
# Tamil asks with the ending alone: "முகவரி சரியா" is a question, "முகவரி சரியா இருக்கு" is none.
_ASKS = frozenset(map(normalise, "சரியா கரெக்டா ஓகேவா sariya sariyaa seriya correcta okva okeva".split()))
_KEEPS = {"place_stands": "all", "place_no_fault": "all", "place_rest": "rest", "place_only": "rest", "place_add": "rest", "place_pin_stands": "pin"}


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
    same = [span for span in m.spans("address_same") if not _changes(m, *span)]
    elsewhere = m.elsewhere  # it needs no word like "address"
    about_address = elsewhere or (bool(m.at("address") - _not_known(m) - own_door(m)) and not same and not (m.has("at_fault") and not actionable))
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
    if m.has("keep_order") and not elsewhere:
        return "recognised"  # "don't cancel": the parcel is wanted
    mistaken = m.has("by_mistake") and m.has("ordered") and not about_address
    if not elsewhere and ((m.has("recognised") and not m.has("not_wanted")) or (_ordered_by_family(m) and not mistaken)):
        return "recognised"
    if m.has("resend") and not (elsewhere or parsed.no or parsed.refuses or m.has("prohibit") or m.has("prepaid") or m.has("messages")):
        return "recognised"  # "send it again": the parcel is wanted
    not_today = _not_that_day(m)
    if m.at("rto") - m.unchanged - m.at("not_received") - _asked_why(m) - not_today or parsed.refuses or (mistaken and not dated):
        return "rto"
    weak = m.at("rto_weak") - m.at("say_again") - m.used - m.unchanged - _asked_why(m) - not_today
    if any(mention.label == "now" for mention in m.mentions):
        weak = weak - m.at("leave_it")  # "leave it for now" is no return
    if weak and not dated and not m.has("come_back") and not m.has("booking"):
        return "rto"
    if elsewhere:
        return "address"  # "I'll pay online, send it to 14 Rose Lane ...": the payment is offered after it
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


def pays_online(parsed: Parsed) -> bool:
    """They ask to pay online: "send me the link". "No cash right now" alone only says why."""
    m = parsed.message
    return intent(parsed) == "prepaid" and (bool(m.at("prepaid") - m.at("no_cash")) or _pays_by_phone(m))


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


def keeps_address(m: Message) -> set[str]:
    """What the customer calls right about the address on the order: "all" of it, the
    "rest" beside the part they name, or its "pin". Nothing that they deny ("not
    correct"), ask ("is it correct?") or want done ("correct it"), and nothing at all
    when they live somewhere else now."""
    said = [(name, start, end) for name in _KEEPS for start, end in m.spans(name)]
    inside = {i for _, start, end in said for i in range(start, end)}
    if not said or any(_elsewhere(m, i) for i in m.at("place_new") - inside):
        return set()
    parts = re.findall(r"([^,;.।!|\n?؟]+)([,;.।!|\n?؟]*)", m.text)
    asked = {normalise(part) for part, end in parts if "?" in end or "؟" in end}
    return {
        _KEEPS[name] for name, start, end in said
        if " ".join(m.words[i] for i in m.clause(start)) not in asked and not _taken_back(m, name, start, end)
    }


# The place on the order in the customer's own words: "my home", "yahin", "the old address".
_OWN_PLACE = re.compile(
    r"(?:home|house|here|ghar(?:pe|par|e)?|yah(?:in|i|aa?n|a)|isi|veetl?a|vee?t{1,2}(?:uk+[aeu]*|il|ula)|inge(?:ye)?|intik[ei]|ikkad[ae]\w*|"
    r"घर\S*|यहीं|यही|यहाँ|यहां|इधर|इथे\S*|वहीं|வீட்டுக்\S*|வீட்டில்\S*|வீட்டுல\S*|வீட்ல\S*|வீடு|இங்க\S*|ఇంటి\S*|ఇంట్లో\S*|ఇల్లు|ఇక్కడ\S*|ಮನೆ\S*|ಇಲ್ಲಿ\S*|വീട്\S*|ഇവിടെ\S*|"
    r"বাড়ি\S*|বাড়ী\S*|বাসা\S*|এখানে\S*|ঘর\S*|ঘৰ\S*|ইয়াতে\S*|ઘર\S*|ઘેર|અહીં\S*|ਘਰ\S*|ਇੱਥੇ|ਇਥੇ|ଘର\S*|ଏଠି\S*|ଏଠାରେ|گھر|یہیں|یہاں)$"
)
_OLD = re.compile(r"(?:old|previous|earlier|original|purana|purani|purane|pehle ?wal[aei]|pahle ?wal[aei]|pazhaya|palaya|patha|pata|पुरान[ािे]|जुन[ाे]\S*|பழைய|పాత|ಹಳೆ\S*|പഴയ|পুরনো|পুরানো|পুৰণি|જૂન\S*|ਪੁਰਾਣ\S*|ପୁରୁଣା|پران[اےی])$")
_NO_NEED = re.compile(r"(?:v[ae]n?d+a+m|venam|வேண்டாம்\S*|வேணாம்\S*|வேண்டா|vaddu|వద్దు|beda|ಬೇಡ|venda|വേണ്ട|nako|नको|নালাগে)$")


def takes_place_back(p: Parsed, *, offered: bool) -> bool:
    """"Send it to papa's house." "Which address?" "No, right here at home." The address on the order
    stands after all. `offered`: the other one is up for a yes, so only words against it count."""
    m = p.message
    unneeded = {i for i, word in enumerate(m.words) if _NO_NEED.match(word)}
    gone = m.at("rto") | (m.at("rto_weak") - m.at("leave_it") - m.at("no_need") - unneeded)
    if gone or p.refuses or m.has("questions") or any(c.isdigit() for word in m.words for c in word) or another_house(m):
        return False
    old = any(_OLD.match(word) and any(m.is_(j, "address") for j in m.clause(i)) for i, word in enumerate(m.words))
    against = p.no or m.only("leave_it_alone") or m.has("leave_it") or bool(unneeded)
    own = old or keeps_address(m) == {"all"} or (any(map(_OWN_PLACE.match, m.words)) and not m.has("place_new") and not m.has("address"))
    if old and not p.yes:
        return True
    return against and (own or m.has("leave_it") or m.only("leave_it_alone")) if offered else own or (against and len(m.words) <= 4 and not m.has("address"))


def _elsewhere(m: Message, i: int) -> bool:
    """"We have moved", "my new flat". Not "we haven't moved", "a different day" or
    "my office address is right"."""
    if {m.word(i - 1), m.word(i - 2)} & {*_NOT, "haven't", "hasn't", "nothing"} or m.is_(i + 1, "no"):
        return False
    if m.is_(i + 1, "address"):
        return not m.is_(i, "work")
    return not m.is_(i + 1, "beside_things", "place_not")


def _changes(m: Message, start: int, end: int) -> bool:
    """"change my address, ok" and "address change ok": nothing in it stays the same."""
    before = [i for i in range(m.clause(start).start, start) if m.words[i] not in _SMALL]
    return bool(m.at("change") & {*before[-1:], *range(start, end)})


def _taken_back(m: Message, name: str, start: int, end: int) -> bool:
    clause = m.clause(start)
    denied = m.at("no") | m.at("prohibit")
    if name != "place_no_fault" and not denied.isdisjoint(range(start, end)):
        return True
    before = [i for i in range(clause.start, start) if m.words[i] not in _SMALL]
    if (before and m.words[before[-1]] in _NOT) or any(clause.start <= first and last <= start for first, last in m.spans("prohibit")):
        return True  # "not at the same address", "don't send it to the same address"
    if any(m.words[i] in _NOT and m.is_(i + 1, "deliver_verbs") for i in before):
        return True  # "don't deliver to the same address"
    if name == "place_stands" and _changes(m, start, end):
        return True
    for i in range(end, min(end + 3, clause.stop)):
        if m.is_(i, "place_is", "but"):
            break
        if i in denied and m.words[i] not in (*_NOT, "no") and not m.is_(i, "pin_is_wrong"):
            return True  # "sahi nahi hai", but "pata sahi pin galat"
    return (
        (name not in ("place_only", "place_add") and m.end_of(end, "place_put_right") is not None)
        or any(first in clause for first, _ in m.spans("place_in_doubt"))
        or (m.words[end - 1] == "right" and m.word(end) in _PLACED)
        or (end == clause.stop and m.words[end - 1] in _ASKS)
    )


def _names_place(m: Message, start: int, end: int) -> bool:
    """"near the cinema", "film city road": a landmark, not another topic."""
    return any(m.is_(i, "place_near") for i in range(max(0, start - 2), start)) or any(
        m.is_(i, "place_beside", "place_words") for i in range(end, end + 2)
    )


def conditional(parsed: Parsed) -> bool:
    """"yes, but ..." is not a plain yes."""
    return parsed.message.has("conditional")
