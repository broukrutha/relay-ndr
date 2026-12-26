"""The order's own address stays when the customer says it is right (tests/data/same_address.txt)."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select

from relay.db.models import Conversation, Event, Message
from tests.acceptance.test_unseen_chats import read_chats, wrong
from tests.support.factories import say, seed_ndr, start

FILE = Path(__file__).parents[1] / "data" / "same_address.txt"


def play(client, fake, key, reason, language, turns):
    ndr = seed_ndr(fake, key, reason=reason, language=language)
    cid, _ = start(client, key, ndr["awb"])
    return cid, [say(client, cid, turn) for turn in turns]


@pytest.mark.parametrize("reason,language,turns,expected", read_chats([FILE]))
def test_what_the_customer_says_is_right_stays(client, fake, sf, tenant_key, reason, language, turns, expected):
    cid, said = play(client, fake, tenant_key, reason, language, turns)
    with sf() as db:
        conv = db.get(Conversation, cid)
        keys = list(db.scalars(select(Message.template).where(Message.conversation_id == cid, Message.actor == "bot").order_by(Message.id)))
        if expected.startswith("asks "):
            assert (keys[-1], fake.writes("")) == (expected.removeprefix("asks "), []), said
            assert conv.workflow == "address"
        else:
            assert wrong(expected, fake.writes(""), conv, keys[-1]) is None, f"{wrong(expected, fake.writes(''), conv, keys[-1])}; {said}"


def test_the_desk_sees_that_the_customer_disputes_the_address(client, fake, sf, tenant_key):
    cid, said = play(client, fake, tenant_key, "ADDRESS_ISSUE", "en", ["The address is correct, nobody came", "tomorrow evening"])
    assert said[0][0].startswith("I'm sorry about that. We'll keep the same address. ")
    with sf() as db:
        events = list(db.scalars(select(Event.kind).where(Event.conversation_id == cid).order_by(Event.id)))
        assert events.count("address.stands") == events.count("attempt.disputed") == 1
        assert db.get(Conversation, cid).workflow == "reattempt"
