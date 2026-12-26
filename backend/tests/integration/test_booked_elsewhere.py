"""The TMS books again whenever it is asked. Another channel (the brand's own team, a call centre,
the courier) may have booked while the customer was still writing, so Relay looks before it sends."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from relay.db.models import Action, Conversation, Event
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import expect_deferred, say, seed_ndr, start

ELSEWHERE = {"date": "2027-01-11", "slot": "morning", "note": "call centre"}


def book_elsewhere(fake, key, awb, **changes):
    status, _, _ = fake.handle("POST", f"/v1/shipments/{awb}/reattempt", {}, {"authorization": f"Bearer {key}"}, {**ELSEWHERE, **changes})
    assert status == 200


@pytest.fixture
def chat(client, fake, tenant_key, sf):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow evening")

    def state():
        with sf() as db:
            return db.get(Conversation, cid), db.scalars(select(Action)).one()

    return awb, lambda text: " ".join(say(client, cid, text)), state


def slots(fake, key):
    return [(b["date"], b["slot"]) for b in fake.bookings(key)]


def test_a_different_booking_of_another_channel_is_not_doubled(chat, fake, tenant_key):
    awb, write, state = chat
    book_elsewhere(fake, tenant_key, awb)
    said = write("yes")
    assert "Mon, 11 Jan" in said and "morning" in said and "team" in said  # what stands, and who goes on
    assert slots(fake, tenant_key) == [("2027-01-11", "morning")]
    conv, action = state()
    assert (conv.state, conv.escalation_reason, action.status) == ("escalated", "booked_elsewhere", "failed")


def test_the_same_booking_of_another_channel_is_what_the_customer_wants(chat, fake, tenant_key):
    awb, write, state = chat
    book_elsewhere(fake, tenant_key, awb, date="2027-01-09", slot="evening")
    assert "booked" in write("yes")
    assert slots(fake, tenant_key) == [("2027-01-09", "evening")]
    conv, action = state()
    assert (conv.state, action.status, action.evidence["source"]) == ("resolved", "verified", "standing_booking")


@pytest.mark.parametrize("fault", [Fault.ERROR_500_BEFORE, Fault.NOT_SENT])
def test_a_retry_looks_again(chat, client, sf, fake, tenant_key, transport, clock, engine, fault):
    """Relay's first try did not arrive. Before the second one the call centre books."""
    awb, write, state = chat
    transport.add(FaultRule("POST", "/reattempt", fault, times=99))
    with sf() as db:
        cid = db.scalars(select(Conversation.id)).one()
    expect_deferred(client, cid, "yes")
    transport.rules.clear()
    book_elsewhere(fake, tenant_key, awb)
    clock.advance(minutes=5)
    engine.maintain()
    assert slots(fake, tenant_key) == [("2027-01-11", "morning")]
    conv, action = state()
    assert (conv.escalation_reason, action.status) == ("booked_elsewhere", "failed")


def test_an_old_booking_does_not_stand_in_the_way(chat, fake, tenant_key):
    """Its time is over and the delivery failed again, so there is nothing to double."""
    awb, write, state = chat
    book_elsewhere(fake, tenant_key, awb)
    fake._tenants[tenant_key].shipments[awb]["next_attempt"] = {"date": "2027-01-07", "slot": "evening"}
    assert "booked" in write("yes")
    assert slots(fake, tenant_key)[-1] == ("2027-01-09", "evening") and state()[1].status == "verified"


def test_a_new_failed_delivery_after_a_booking_can_be_booked(chat, fake, tenant_key):
    awb, write, state = chat
    book_elsewhere(fake, tenant_key, awb)
    fake._tenants[tenant_key].shipments[awb]["status"] = "NDR"  # the courier came early and found nobody
    write("yes")
    assert slots(fake, tenant_key)[-1] == ("2027-01-09", "evening") and state()[1].status == "verified"


def test_two_channels_in_the_same_moment_are_seen(chat, fake, tenant_key, transport, sf):
    """The other booking arrives after Relay looked and before Relay's own write. The TMS cannot
    prevent that; Relay sees both and calls a person."""
    awb, write, state = chat

    class Meanwhile:
        def __init__(self, inner):
            self.inner = inner

        def handle_request(self, request):
            if request.method == "POST" and request.url.path.endswith("/reattempt"):
                book_elsewhere(fake, tenant_key, awb)
            return self.inner.handle_request(request)

    transport.inner = Meanwhile(transport.inner)
    assert "booked" in write("yes")
    conv, action = state()
    assert (action.status, conv.state, conv.escalation_reason) == ("verified", "escalated", "booked_elsewhere")
    with sf() as db:
        assert db.scalars(select(Event).where(Event.kind == "action.second_booking")).one().detail["slot"] == "morning"


def test_the_desk_is_told_too(chat, fake, tenant_key, client, ops_headers):
    """An operator who books beside another channel gets no second visit either, and the customer no message."""
    awb, write, state = chat
    book_elsewhere(fake, tenant_key, awb)
    cid = client.get("/api/ops/conversations", headers=ops_headers).json()["items"][0]["conversation_id"]
    before = client.get(f"/api/ops/conversations/{cid}", headers=ops_headers).json()
    body = {"action": "reattempt", "date": "2027-01-09", "slot": "evening", "customer_agreed": True}
    answer = client.post(f"/api/ops/conversations/{cid}/resolve", headers=ops_headers, json=body)
    assert answer.status_code == 200, answer.text
    assert slots(fake, tenant_key) == [("2027-01-11", "morning")]
    after = client.get(f"/api/ops/conversations/{cid}", headers=ops_headers).json()
    assert after["escalation_reason"] == "booked_elsewhere" and len(after["messages"]) == len(before["messages"])
