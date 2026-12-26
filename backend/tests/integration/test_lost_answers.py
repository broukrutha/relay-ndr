"""The TMS sometimes makes a change and loses its answer. Whatever the change, Relay reads
the shipment before it sends anything again, and the evaluator gets the result."""

from __future__ import annotations

import random
from collections import Counter

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from relay.api.app import create_app
from relay.db.models import Action
from relay.simulators.faketms.transport import Fault, FaultRule, fake_tms_transport
from tests.support.factories import say, seed_ndr, start

ADDRESS = "Flat 9, Main Road, near Test Park, 110042"
CHANGES = {
    "reattempt": ("CUSTOMER_NOT_REACHABLE", "tomorrow evening", "/reattempt", "REATTEMPT_SCHEDULED", "booked"),
    "address": ("ADDRESS_ISSUE", ADDRESS, "/address", "ADDRESS_UPDATED", "updated"),
    "prepaid": ("COD_NOT_READY", "Please send the payment link", "/payment-mode", "PAYMENT_LINK_SENT", "link"),
    "rto": ("CUSTOMER_REFUSED", "I never ordered this", "/rto", "RTO_CONFIRMED", "return"),
}


@pytest.fixture
def ask(client, fake, tenant_key):
    """A chat that is one yes away from the change."""

    def to(kind):
        reason, wish, path, event, word = CHANGES[kind]
        awb = seed_ndr(fake, tenant_key, reason=reason, language="en")["awb"]
        cid, _ = start(client, tenant_key, awb)
        assert say(client, cid, wish) and not fake.writes(path)
        return cid, awb, path, event, word

    return to


def _tms(fake, key, method, path, body=None):
    """What another channel, or the evaluator afterwards, does with the same key."""
    status, _, answer = fake.handle(method, "/v1/shipments/" + path, {}, {"authorization": "Bearer " + key}, body)
    assert status == 200, answer
    return answer


def _times(fake, key, awb, event):
    return [entry["event"] for entry in _tms(fake, key, "GET", awb)["timeline"]].count(event)


@pytest.mark.parametrize("fault", [Fault.COMMIT_THEN_TIMEOUT, Fault.COMMIT_THEN_500])
@pytest.mark.parametrize("kind", CHANGES)
def test_a_change_that_is_never_answered_is_read_from_the_shipment(ask, client, fake, transport, tenant_key, sf, clock, kind, fault):
    cid, awb, path, event, word = ask(kind)
    transport.add(FaultRule("POST", path, fault, times=99))
    before = clock.now()
    assert word in " ".join(say(client, cid, "Yes")).lower()
    assert (clock.now() - before).total_seconds() < 5
    assert len(fake.writes(path)) == 1 and _times(fake, tenant_key, awb, event) == 1
    with sf() as db:
        action = db.scalars(select(Action)).one()
        assert action.status == "verified" and "Main Road" not in str(action.evidence)


@pytest.mark.parametrize("fault", [Fault.COMMIT_THEN_TIMEOUT, Fault.COMMIT_THEN_500])
def test_a_stop_that_is_never_answered_is_read_from_the_shipment(client, fake, transport, tenant_key, sf, fault):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    transport.add(FaultRule("POST", "/opt-out", fault, times=99))
    assert say(client, cid, "STOP") == []
    assert fake.opt_outs(tenant_key) == [awb] and len(fake.writes("/opt-out")) == 1
    with sf() as db:
        assert db.scalars(select(Action)).one().status == "verified"


def test_a_stop_does_not_wait_for_a_shipment_that_cannot_be_read(client, fake, transport, tenant_key, clock):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    transport.add(FaultRule("POST", "/opt-out", Fault.ERROR_500_BEFORE))
    transport.add(FaultRule("GET", "/shipments/" + awb, Fault.ERROR_500_BEFORE, times=99))
    before = clock.now()
    say(client, cid, "STOP")
    assert fake.opt_outs(tenant_key) == [awb] and (clock.now() - before).total_seconds() < 5


@pytest.mark.parametrize("kind", ["address", "prepaid"])
def test_what_stood_there_before_is_no_proof(ask, client, fake, transport, tenant_key, clock, kind):
    """The same change, made by another channel an hour earlier. Relay's own never arrived."""
    cid, awb, path, event, _ = ask(kind)
    body = {"line1": "Flat 9, Main Road", "landmark": "Test Park", "city": "Testpur", "pincode": "110042"}
    _tms(fake, tenant_key, "POST", awb + path, body if kind == "address" else {"mode": "prepaid"})
    clock.advance(minutes=10)
    transport.add(FaultRule("POST", path, Fault.ERROR_500_BEFORE))
    assert say(client, cid, "Yes")
    assert _times(fake, tenant_key, awb, event) == 2  # sent again, and this time it arrived


def test_another_address_is_no_proof(ask, client, fake, transport, tenant_key, monkeypatch):
    """While Relay's change got lost on its way, another channel wrote a different one."""
    cid, awb, path, event, _ = ask("address")
    transport.add(FaultRule("POST", path, Fault.ERROR_500_BEFORE))
    passes, first = transport.handle_request, []

    def meanwhile(request):
        if request.method == "GET" and transport.injected and not first:
            theirs = {"line1": "Shop 3", "landmark": "Lake", "city": "Testpur", "pincode": "110099"}
            first.append(_tms(fake, tenant_key, "POST", awb + path, theirs))
        return passes(request)

    monkeypatch.setattr(transport, "handle_request", meanwhile)
    assert say(client, cid, "Yes")
    assert first and _times(fake, tenant_key, awb, event) == 2
    assert _tms(fake, tenant_key, "GET", awb)["address"]["pincode"] == "110042"


def test_a_failed_look_does_not_cost_the_evaluator_half_a_minute(ask, client, fake, transport, tenant_key, clock):
    """The sandbox fails about one read in six: three in a row after a lost answer."""
    cid, awb, path, _, word = ask("reattempt")
    transport.add(FaultRule("POST", path, Fault.COMMIT_THEN_500))
    passes, failed = transport.handle_request, []

    def looks_fail(request):
        if request.method == "GET" and transport.injected and len(failed) < 3:
            failed.append(1)
            transport.add(FaultRule("GET", awb, Fault.ERROR_500_BEFORE))
        return passes(request)

    transport.handle_request = looks_fail
    before = clock.now()
    assert word in say(client, cid, "Yes")[0]
    assert len(failed) == 3 and (clock.now() - before).total_seconds() < 5
    assert len(fake.bookings(tenant_key, awb)) == 1


def test_a_chat_starts_although_five_reads_fail(client, fake, transport, tenant_key, clock):
    transport.add(FaultRule("GET", "/v1/ndr", Fault.ERROR_500_BEFORE, times=5))
    before = clock.now()
    assert start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])[1]
    assert (clock.now() - before).total_seconds() < 10


def test_a_pin_code_is_checked_although_six_reads_fail(client, fake, transport, tenant_key, clock):
    awb = seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE", language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    transport.add(FaultRule("GET", "/v1/pincodes/110042", Fault.ERROR_500_BEFORE, times=6))
    before = clock.now()
    [asked] = say(client, cid, ADDRESS)
    assert "110042" in asked and "Main Road" in asked and (clock.now() - before).total_seconds() < 10
    say(client, cid, "Yes")
    assert _times(fake, tenant_key, awb, "ADDRESS_UPDATED") == 1


def test_half_a_minute_without_the_tms_still_ends_with_the_booking(ask, client, fake, transport, tenant_key, clock):
    cid, awb, path, _, word = ask("reattempt")
    passes, begun = transport.handle_request, clock.now()

    def out(request):
        if (clock.now() - begun).total_seconds() < 20:
            transport.add(FaultRule(request.method, request.url.path, Fault.ERROR_500_BEFORE))
        return passes(request)

    transport.handle_request = out
    assert word in say(client, cid, "Yes")[0]
    assert len(fake.bookings(tenant_key, awb)) == 1 and (clock.now() - begun).total_seconds() <= 60


class Rough(httpx.BaseTransport):
    """A TMS on a very bad day: a third of all requests fail, and half of all changes it makes are never confirmed."""

    def __init__(self, inner, clock, rng):
        self.inner, self.clock, self.rng, self.seen = inner, clock, rng, Counter()

    def handle_request(self, request):
        if self.rng.random() < 0.3:
            self.seen["failed"] += 1
            return httpx.Response(500, json={"error": {"code": "INTERNAL"}}, request=request)
        answer = self.inner.handle_request(request)
        if request.method == "GET" or answer.status_code >= 300 or self.rng.random() < 0.5:
            return answer
        self.seen["lost"] += 1
        if self.rng.random() < 0.5:
            return httpx.Response(500, json={"error": {"code": "INTERNAL"}}, request=request)
        self.clock.advance(seconds=5)  # no answer at all: the client waits this long
        raise httpx.ReadTimeout("lost", request=request)


def test_forty_chats_on_a_very_bad_day(settings, sf, clock, fake):
    tms = Rough(fake_tms_transport(fake), clock, random.Random(2612))
    app = create_app(settings, session_factory=sf, clock=clock, tms_transport=tms)
    app.state.engine.runner.rng = random.Random(1)
    slowest = 0
    with TestClient(app) as client:
        for kind in [*CHANGES] * 10:
            reason, wish, path, event, word = CHANGES[kind]
            key = fake.create_tenant("rough")
            awb = seed_ndr(fake, key, reason=reason, language="en")["awb"]
            cid, _ = start(client, key, awb)
            asked = clock.now()
            say(client, cid, wish)
            assert word in " ".join(say(client, cid, "Yes")).lower()
            slowest = max(slowest, (clock.now() - asked).total_seconds())
            assert _times(fake, key, awb, event) == 1
    assert tms.seen["failed"] > 40 and tms.seen["lost"] > 15 and slowest < 60
