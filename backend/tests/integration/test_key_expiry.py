"""A TMS key that somebody lent Relay is kept for a limited time. A demo account's key was made by Relay."""

from __future__ import annotations

import pytest
from sqlalchemy import select, update

from relay.db.models import Action, Conversation, Tenant
from relay.ops import resolve
from tests.support.factories import say, seed_ndr, start

FOUR_DAYS = 4 * 24 * 60


def test_a_demo_chat_can_still_be_booked_days_later(client, fake, tenant_key, sf, clock):
    ndr = seed_ndr(fake, tenant_key, language="en")
    cid, _ = start(client, tenant_key, ndr["awb"])
    with sf.begin() as db:
        db.execute(update(Tenant).values(practice_tag="a-browser"))
    clock.advance(minutes=FOUR_DAYS)  # Friday to Tuesday
    say(client, cid, "tomorrow evening")
    [reply] = say(client, cid, "yes")
    assert reply == "Done. Your re-delivery is booked for Wed, 13 Jan (tomorrow), evening."
    assert len(fake.bookings(tenant_key)) == 1


def test_a_borrowed_key_is_not_used_after_its_time(client, fake, tenant_key, sf, clock):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    clock.advance(minutes=FOUR_DAYS)
    say(client, cid, "tomorrow evening")
    sent = len(fake.request_log)
    [reply] = say(client, cid, "yes")
    assert reply == "I've passed this to our delivery team. They will reply to you here."
    assert len(fake.request_log) == sent and fake.bookings(tenant_key) == []


@pytest.mark.parametrize("closed", [False, True])  # by the desk, while the STOP was waiting
def test_a_stop_reaches_the_tms_once_the_key_is_given_again(engine, client, fake, tenant_key, sf, clock, closed):
    ndr = seed_ndr(fake, tenant_key, language="en")
    cid, _ = start(client, tenant_key, ndr["awb"])
    clock.advance(minutes=FOUR_DAYS)
    say(client, cid, "tomorrow evening")
    say(client, cid, "yes")  # cannot be sent, a person has it
    say(client, cid, "stop messaging me")
    engine.maintain()
    with sf() as db:
        assert db.get(Conversation, cid).opted_out
    assert ndr["awb"] not in fake.opt_outs(tenant_key)
    if closed:
        resolve.finish(engine, cid, agent="desk", checked=True)

    start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])  # the same key, for another parcel
    engine.maintain()
    assert ndr["awb"] in fake.opt_outs(tenant_key)
    with sf() as db:
        writes = {a.kind: a for a in db.scalars(select(Action).where(Action.conversation_id == cid))}
        assert writes["opt_out"].status == "verified" and not writes["opt_out"].escalated
        assert writes["reattempt"].escalated and fake.bookings(tenant_key) == []  # a late booking is never sent by itself
