"""STOP: does the customer want Relay to stop contacting them?

A STOP is permanent and is written to the TMS, so it must be neither missed
nor guessed. One set of rules serves every language; the word lists differ.

    "don't message me", "stop", "band karo", "unsubscribe"      STOP
    "kal mat bhejo" (not tomorrow), "please stop by tomorrow"   about the visit
    "stop the delivery", "order mat bhejo"                      about the parcel
    "don't call, just message me", "my phone was on dnd"        neither
    "don't text, call me"                                       neither: another way to reach them
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from relay.conversation.nlu import Message

STOP, REFUSAL = "stop", "refusal"
_REACH = 3  # words allowed between "messages" and "don't send"


def read(m: Message) -> str | None:
    """STOP, a refusal of the parcel itself, or None."""
    decoys = m.at("stop_decoys")
    if any(decoys.isdisjoint(range(*span)) for span in m.spans("stop_always") if not _call_instead(m, *span)):
        return STOP
    if m.at("leave_alone") - decoys and not (m.has("frustration") or m.has("abuse")):
        return STOP
    if m.has("messages") and _call_instead(m, *m.spans("messages")[0]):
        return None
    if _no_messages(m, decoys):
        return STOP
    calls = m.at("dont_call")
    verdicts = {
        _aim(m, *span)
        for name in ("stop_word", "stop_command")
        for span in m.spans(name)
        if decoys.isdisjoint(range(*span)) and calls.isdisjoint(range(*span))
        and not (name == "stop_command" and m.is_(span[1], "not_after"))  # "band karo mat"
    }
    if STOP in verdicts:
        return STOP
    if m.mentions:  # "stop delivery today", "kal mat bhejo": about that day
        return None
    if REFUSAL in verdicts or m.has("dont_deliver"):
        return REFUSAL
    if m.has("dont_send"):
        if m.has("parcel"):
            return REFUSAL
        if _says_only(m, "dont_send"):
            return STOP
        # "Why so many messages? Don't send any more": the clause is about them
        about_messages = m.has("messages") and any(_clause_says_only(m, s, "dont_send") for s, _ in m.spans("dont_send"))
        return STOP if about_messages else None
    if m.has("stop_if_alone") or m.has("dont_call"):
        return STOP if _says_only(m, "stop_if_alone", "dont_call") else None
    return None


def _call_instead(m: Message, start: int, end: int) -> bool:
    """The span is about messages, and the customer asks for a call: "don't text, call me"."""
    if m.at("messages").isdisjoint(range(start, end)):
        return False
    dont = m.at("dont_call")
    for s, e in m.spans("calls"):
        asked = m.words[e : e + 1] in (["me"], ["us"]) or m.is_(e, "imperatives", "do_it")
        refused = m.is_(s - 1, "join", "no") or any(m.is_(i, "prohibit", "not_after") for i in (e, e + 1))
        if asked and not refused and dont.isdisjoint(range(s, e)):
            return True
    return False


def _no_messages(m: Message, decoys: set[int]) -> bool:
    """"messages" and "don't send / not wanted" together in one clause."""
    kind = m.at("neutral") - m.at("no_need")  # "message karna mat bhoolna": don't forget to message
    for start, end in m.spans("messages"):
        if m.is_(end, "imperatives") and not m.is_(end, "prohibit") and not m.is_(end + 1, "prohibit"):
            continue  # "message karo": please do message; "message bhejo mat" is not that
        for s, e in m.spans("prohibit"):
            if not decoys.isdisjoint(range(s, e)) or not kind.isdisjoint(range(s, e)):
                continue  # "my whatsapp was off"
            if m.is_(s - 1, "off") or (m.is_(s, "off") and m.is_(e, "prohibit", "not_after")):
                continue  # "message band mat karo": do not stop
            if s >= end:
                gap = range(end, s)
            elif e <= start:
                gap = range(e, start)
                if m.is_(s - 1, "calls", "parcel", "stop_objects"):
                    continue  # "call mat karna message karna"
            else:
                gap = range(0)
            wide = e - s > 1 or m.words[s].endswith("n't") or m.is_(s, "off")
            if len(gap) > (_REACH if wide else 1) or (m.is_(s, "off") and m.is_(s - 1, "stop_objects")):
                continue
            joined = any(m.is_(i, "join") for i in gap)  # "message ya call mat karo"
            blocked = ("parcel", "imperatives", "but") if joined else ("parcel", "imperatives", "but", "calls")
            # "message bhejo mat": the order right before the "don't" is the one it stops
            own = s - 1 if s > end and not m.is_(e, "ask") else None
            if all(m.words[i] != "," and (i == own or not m.is_(i, *blocked)) for i in gap):
                return True
    return False


def _aim(m: Message, start: int, end: int) -> str | None:
    """What a "stop" is aimed at: the parcel, some other thing, or the contact."""
    days = {i for mention in m.mentions for i in range(mention.start, mention.end)}  # "stop today's delivery"
    for step, index in ((1, end), (-1, start - 1)):
        skipped = 0
        while 0 <= index < len(m) and m.words[index] != ",":
            if m.is_(index, "messages"):
                return STOP
            if m.is_(index, "parcel"):
                # "stop delivery messages"
                return STOP if m.is_(index + step, "messages") else REFUSAL
            if m.is_(index, "stop_objects"):
                return None
            small = (m.is_(index, "filler", "aux") or index in days) and not (step < 0 and m.words[index] == "please")
            if not small or skipped == 2:
                break
            index, skipped = index + step, skipped + 1
    return STOP


def _clause_says_only(m: Message, index: int, *names: str) -> bool:
    return all(m.is_(i, *names, "again", "filler", "aux", "neutral") for i in m.clause(index))


def _says_only(m: Message, *names: str) -> bool:
    """Nothing but these words and small ones: "don't send", "ab mat bhejo"."""
    if any(any(c.isdigit() for c in word) for word in m.words):
        return False
    return all(
        word == "," or m.is_(i, *names, "again", "filler", "aux", "yes", "no", "be", "neutral")
        for i, word in enumerate(m.words)
    )
