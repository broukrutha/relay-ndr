"""Whole chats in wording Relay was not built for (tests/data/unseen_chats.txt, _2, _3 and _4).

The chats were written before the fixes that followed from them, and the score of that first run is
kept in docs/evidence.md. New wording goes to the end of a group, and never into the word lists first.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import select

from relay.db.models import Action, Conversation, Message
from tests.support.factories import say, seed_ndr, start

DAYS = {"fri": "2027-01-08", "sat": "2027-01-09", "mon": "2027-01-11"}
FILES = [Path(__file__).parents[1] / "data" / name for name in ("unseen_chats.txt", "unseen_chats_2.txt", "unseen_chats_3.txt", "unseen_chats_4.txt")]


def read_chats(files: list[Path]) -> list:
    group, chats = "", []
    for line in (line for file in files for line in file.read_text(encoding="utf-8").splitlines()):
        if line.startswith("["):
            group = line.strip("[]")
        elif line and not line.startswith("#"):
            reason, language, turns, expected = line.split(" | ")
            chats.append(pytest.param(reason, language, turns.split(" >> "), expected, id=f"{group}-{language}-{turns[:60]}"))
    return chats


def wrong(expected: str, writes: list, conv: Conversation, last_key: str | None) -> str | None:
    """What is not as it must be at the end of the chat, or None."""
    if " + " in expected:  # two changes, in any order, each made once
        parts = expected.split(" + ")
        left = [part for part in parts if all(wrong(part, [w], conv, last_key) for w in writes)]
        return None if len(writes) == len(parts) and not left else f"sent {[w.path for w in writes]}, not as in {left}"
    done = [(w.path.rsplit("/", 1)[-1], w.payload or {}) for w in writes]
    kind, *wanted = expected.split(" ", 1)
    if kind == "book":
        day, slot = wanted[0].split()
        return None if [(n, p.get("date"), p.get("slot")) for n, p in done] == [("reattempt", DAYS[day], slot)] else f"sent {done}"
    if kind == "address":
        if [n for n, _ in done] != ["address"]:
            return f"sent {done}"
        for field, value in re.findall(r"(\w+)=(.+?)(?= \w+=|$)", wanted[0]):
            if value.casefold() not in str(done[0][1].get(field, "")).casefold():
                return f"{field} is {done[0][1].get(field)!r}"
        return None
    if kind == "stop":
        names = ["reattempt", "opt-out"] if wanted else ["opt-out"]
        return None if conv.opted_out and [n for n, _ in done] == names else f"opted_out={conv.opted_out}, sent {done}"
    if kind in ("rto", "prepaid"):
        return None if [n for n, _ in done] == [{"rto": "rto", "prepaid": "payment-mode"}[kind]] else f"sent {done}"
    if kind == "rto-or-person":
        return None if [n for n, _ in done] == ["rto"] or conv.state == "escalated" else f"{conv.state}, sent {done}"
    if done or conv.opted_out:
        return f"opted_out={conv.opted_out}, sent {done}"
    if kind == "person":
        return None if conv.state == "escalated" else f"state is {conv.state}"
    return None if kind == "nothing" or conv.state in ("collecting", "awaiting_confirmation") else f"state is {conv.state}"


@pytest.mark.parametrize("reason,language,turns,expected", read_chats(FILES))
def test_an_unseen_chat_ends_as_it_must(client, fake, sf, tenant_key, reason, language, turns, expected):
    ndr = seed_ndr(fake, tenant_key, reason=reason, language=language)
    cid, _ = start(client, tenant_key, ndr["awb"])
    for turn in turns:
        said = say(client, cid, turn)
    with sf() as db:
        conv = db.get(Conversation, cid)
        keys = list(db.scalars(select(Message.template).where(Message.conversation_id == cid, Message.actor == "bot").order_by(Message.id)))
        verified = {a.kind for a in db.scalars(select(Action).where(Action.status.in_(("verified", "acknowledged"))))}
        assert wrong(expected, fake.writes(""), conv, keys[-1]) is None, f"{wrong(expected, fake.writes(''), conv, keys[-1])}; last reply: {said}"
        assert conv.opted_out or said, "the customer got no answer"
        # Relay says that something is done only when it is.
        for key, kind in (("booked", "reattempt"), ("done_address", "address"), ("done_prepaid", "prepaid"), ("done_rto", "rto")):
            assert key not in keys or kind in verified
