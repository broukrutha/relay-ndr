"""Separate attempts, a stale read, and a second writer are different failures."""

import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from relay.db.models import Action, Conversation
from relay.integrations.tms.client import TmsClient
from relay.simulators.faketms.transport import Fault, FaultRule
from relay.writeback.runner import find_timeline_match
from tests.support.factories import say, seed_ndr, start


@pytest.mark.parametrize("slot", ["morning", "evening"])
@pytest.mark.parametrize("during_retry", [False, True])
def test_other_writer_wins_even_if_their_slot_matches(
    client, fake, tenant_key, transport, sf, slot, during_retry, monkeypatch,
):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow morning")
    original = transport.handle_request

    def other_channel():
        with TmsClient("http://tms.test", tenant_key, transport=transport) as tms:
            tms.reattempt(awb, {"date": "2027-01-09", "slot": slot, "note": "Desk"}, str(uuid.uuid4()))

    if during_retry:
        def intercepted(request):
            if request.method == "POST" and request.url.path.endswith("/reattempt"):
                monkeypatch.setattr(transport, "handle_request", original)
                other_channel()
                return httpx.Response(500, request=request)
            return original(request)

        monkeypatch.setattr(transport, "handle_request", intercepted)
    else:
        other_channel()

    reply = say(client, cid, "yes")
    assert len(fake.bookings(tenant_key, awb)) == len(fake.writes("/reattempt")) == 1
    assert "booked" not in " ".join(reply)
    with sf() as db:
        action = db.scalars(select(Action)).one()
        assert action.status == "failed" and action.last_error.endswith("active_reattempt")
        assert action.attempt_count == int(during_retry)
        assert db.get(Conversation, cid).escalation_reason == "shipment_state_changed"


def test_a_preexisting_noteless_booking_is_not_confirmation(clock):
    sent = clock.now()
    data = {"date": "2027-01-09", "slot": "morning"}
    entry = {**data, "event": "REATTEMPT_SCHEDULED", "at": (sent - timedelta(seconds=90)).isoformat()}
    assert find_timeline_match({"timeline": [entry]}, data, sent) is None


def test_only_timeline_lags_do_not_repost_over_a_visible_booking(client, fake, tenant_key, transport):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow morning")
    fake.timeline_lag_reads = 1
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    assert "booked" in " ".join(say(client, cid, "yes"))
    assert len(fake.bookings(tenant_key, awb)) == len(fake.writes("/reattempt")) == 1


def test_stop_while_shipment_check_runs_prevents_dispatch(engine, client, fake, tenant_key, transport, monkeypatch):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow morning")
    original = transport.handle_request

    def stop_during_check(request):
        result = original(request)
        if request.method == "GET" and request.url.path.endswith("/" + awb):
            monkeypatch.setattr(transport, "handle_request", original)
            engine.handle_customer_message(cid, "STOP")
        return result

    monkeypatch.setattr(transport, "handle_request", stop_during_check)
    assert say(client, cid, "yes") == []
    assert fake.opt_outs(tenant_key) == [awb]
    assert not fake.writes("/reattempt")
