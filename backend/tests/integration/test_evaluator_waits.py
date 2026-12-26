"""A key may make 30 requests a minute. When that is used up, the TMS says how long
to wait. The evaluator's chat waits for it and answers with the result, and the other
chats of the same key do not run into the same refusal one after the other."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from relay.db.models import Action, Tenant
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import say, seed_ndr, start


@pytest.fixture(autouse=True)
def waits(monkeypatch, clock):
    """Seconds the reads of the TMS client slept, on the test's own clock."""
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        clock.advance(seconds=seconds)

    monkeypatch.setattr("relay.integrations.tms.client.time.sleep", sleep)
    return slept


@pytest.mark.parametrize("seconds", [3, 25, 35, 60])
def test_the_booking_is_made_before_the_evaluator_gets_the_answer(client, fake, transport, tenant_key, clock, seconds):
    ndr = seed_ndr(fake, tenant_key)
    cid, _ = start(client, tenant_key, ndr["awb"])
    say(client, cid, "tomorrow evening")
    transport.add(FaultRule("POST", "/reattempt", Fault.RATE_LIMIT, retry_after=seconds))
    before = clock.now()
    assert "booked" in say(client, cid, "yes")[0]
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1
    assert seconds <= (clock.now() - before).total_seconds() < 70  # a request may take 120 seconds on the host


@pytest.mark.parametrize("read_first", [True, False])
def test_a_longer_wait_is_told_and_booked_later(client, engine, fake, transport, tenant_key, clock, read_first):
    ndr = seed_ndr(fake, tenant_key)
    cid, _ = start(client, tenant_key, ndr["awb"])
    say(client, cid, "tomorrow evening")
    rule = ("GET", "/shipments/" + ndr["awb"]) if read_first else ("POST", "/reattempt")
    transport.add(FaultRule(*rule, Fault.RATE_LIMIT, retry_after=300))
    assert "confirm" in say(client, cid, "yes")[0]  # never "booked"
    assert not fake.bookings(tenant_key, ndr["awb"])
    clock.advance(seconds=301)
    engine.runner.run_due()
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1


def test_an_outage_without_a_known_end_is_not_waited_for_that_long(client, fake, transport, tenant_key, clock):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    say(client, cid, "tomorrow evening")
    transport.add(FaultRule("POST", "/reattempt", Fault.ERROR_500_BEFORE, times=50))
    before = clock.now()
    assert "confirm" in say(client, cid, "yes")[0]
    assert (clock.now() - before).total_seconds() <= 21


def test_the_chat_can_be_started_when_the_tms_says_wait(client, fake, transport, tenant_key, waits):
    ndr = seed_ndr(fake, tenant_key)
    transport.add(FaultRule("GET", "/ndr", Fault.RATE_LIMIT, retry_after=35))
    cid, messages = start(client, tenant_key, ndr["awb"])
    assert cid and messages and waits == [35]


def test_the_pin_code_is_checked_when_the_tms_says_wait(client, fake, transport, tenant_key, clock):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE")["awb"])
    transport.add(FaultRule("GET", "/pincodes/411014", Fault.RATE_LIMIT, retry_after=30))
    before = clock.now()
    asked = say(client, cid, "Flat 9, Rose Street, near City Bakery, Pune 411014")
    assert "411014" in asked[0] and "Rose Street" in asked[0]
    assert 30 <= (clock.now() - before).total_seconds() < 60
    say(client, cid, "yes")
    assert [w.payload["pincode"] for w in fake.writes("/address")] == ["411014"]


def test_a_customer_in_the_app_is_told_at_once(client, engine, fake, transport, tenant_key, clock):
    """Nobody watches a chat for half a minute: Relay says that it is being confirmed."""
    ndr = seed_ndr(fake, tenant_key)
    cid, _ = start(client, tenant_key, ndr["awb"])
    engine.handle_customer_message(cid, "tomorrow evening", wait_s=6)
    transport.add(FaultRule("POST", "/reattempt", Fault.RATE_LIMIT, retry_after=30))
    before = clock.now()
    assert "confirm" in engine.handle_customer_message(cid, "yes", wait_s=6)[0]
    assert (clock.now() - before).total_seconds() <= 6


def test_one_refusal_holds_for_every_chat_of_the_key(client, engine, fake, transport, tenant_key, clock):
    first, second = (seed_ndr(fake, tenant_key) for _ in range(2))
    chats = [start(client, tenant_key, ndr["awb"])[0] for ndr in (first, second)]
    for cid in chats:
        say(client, cid, "tomorrow evening")
    transport.add(FaultRule("POST", "/reattempt", Fault.RATE_LIMIT, retry_after=30))
    # The first is told to wait and gives up at once, as the app's own chat does.
    engine.handle_customer_message(chats[0], "yes", wait_s=0)
    before = clock.now()
    say(client, chats[1], "yes")
    assert (clock.now() - before).total_seconds() >= 30  # it did not ask before the time was up
    engine.runner.run_due()
    assert [len(fake.bookings(tenant_key, ndr["awb"])) for ndr in (first, second)] == [1, 1]


def test_another_key_is_not_held_back(client, fake, transport, tenant_key, sf, clock):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    say(client, cid, "tomorrow evening")
    transport.add(FaultRule("POST", "/reattempt", Fault.RATE_LIMIT, retry_after=300))
    say(client, cid, "yes")
    before = clock.now()
    other = fake.create_tenant("another account")
    assert start(client, other, seed_ndr(fake, other)["awb"])[1]
    assert (clock.now() - before).total_seconds() < 1
    with sf() as db:
        full = [len([t for t in row.request_times if t > clock.now().timestamp() - 60]) for row in db.scalars(select(Tenant))]
        assert sorted(full)[0] <= 2 and sorted(full)[-1] == 30


def test_twelve_chats_of_one_key_are_all_booked(client, fake, tenant_key, sf, clock):
    """An evaluator that goes through its chats without a pause: 12 of them need more than 30 requests."""
    fake.rate_limit_per_minute = 30
    ndrs = [seed_ndr(fake, tenant_key) for _ in range(12)]
    for ndr in ndrs:
        cid, _ = start(client, tenant_key, ndr["awb"])
        say(client, cid, "tomorrow evening")
        before = clock.now()
        said = say(client, cid, "yes")[0]
        assert (clock.now() - before).total_seconds() < 70
        assert ("booked" in said) == (len(fake.bookings(tenant_key, ndr["awb"])) == 1), said
        assert "booked" in said, said
        clock.advance(seconds=2)
    with sf() as db:
        assert len(list(db.scalars(select(Action)))) == 12
    assert len(fake.writes("/reattempt")) == 12
