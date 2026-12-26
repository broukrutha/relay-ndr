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
    with sf() as db:
        action = db.scalars(select(Action)).one()
        assert action.attempt_count == int(during_retry)
        if slot == "morning":
            assert "booked" in " ".join(reply)
            assert action.status == "verified" and action.evidence["source"] == "standing_booking"
        else:
            assert action.status == "failed" and action.last_error.endswith("booked_elsewhere")
            assert db.get(Conversation, cid).escalation_reason == "booked_elsewhere"


@pytest.mark.parametrize("held", [None, "unknown", {"date": "2027-01-09", "slot": "private-text"}])
def test_unreadable_existing_booking_is_never_overwritten(client, fake, tenant_key, sf, held):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow morning")
    record = fake._tenants[tenant_key].shipments[awb]
    record.update(status="REATTEMPT_SCHEDULED", next_attempt=held)
    say(client, cid, "yes")
    assert not fake.writes("/reattempt")
    with sf() as db:
        action = db.scalars(select(Action)).one()
        assert action.status == "failed" and action.last_error.endswith("unreadable_booking")
        assert "private-text" not in str(action.evidence)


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


def test_a_new_failure_cancels_old_consent_but_stop_still_works(client, fake, tenant_key, ops_headers):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    old, _ = start(client, tenant_key, awb)
    say(client, old, "tomorrow afternoon")
    seed_ndr(fake, tenant_key, language="en", awb=awb, attempt_no=2)
    current, _ = start(client, tenant_key, awb)
    assert old != current
    say(client, old, "yes")
    assert not fake.writes("/reattempt")
    case = client.get(f"/api/ops/conversations/{old}", headers=ops_headers).json()
    assert case["escalation_reason"] == "shipment_state_changed"
    assert case["actions"][0]["attempts"] == 0
    assert say(client, old, "STOP") == []
    assert fake.opt_outs(tenant_key) == [awb]
    assert say(client, current, "hello") == []


def test_only_the_latest_attempt_sends_a_reminder(client, fake, tenant_key, engine, clock, sf):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    old, _ = start(client, tenant_key, awb)
    seed_ndr(fake, tenant_key, language="en", awb=awb, attempt_no=2)
    current, _ = start(client, tenant_key, awb)
    clock.advance(minutes=31)
    engine.followups()
    with sf() as db:
        assert db.get(Conversation, old).reminder_count == 0
        assert db.get(Conversation, old).followup_due_at is None
        assert db.get(Conversation, current).reminder_count == 1


@pytest.mark.parametrize("drop", [True, False])
def test_confirmed_return_enters_final_cohort_without_manual_refresh(
    client, fake, tenant_key, ops_headers, transport, drop,
):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "cancel my order")
    if drop:
        transport.add(FaultRule("POST", "/rto", Fault.COMMIT_THEN_TIMEOUT))
    say(client, cid, "yes")
    assert len(fake.writes("/rto")) == 1
    stats = client.get("/api/ops/metrics", headers=ops_headers).json()
    assert stats["returns"] == stats["final_shipments"] == 1
    assert stats["rto_pct"] == 100 and stats["rescued_pct"] == 0
