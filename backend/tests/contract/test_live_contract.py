"""Behaviour observed on the live TMS sandbox (2026-12-21, owned synthetic
tenants, shapes only), pinned as offline regression tests.

These run against the fake TMS, which now mirrors those shapes. Passing here
is NOT live evidence; docs/evidence.md records what was seen live.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from relay.db.models import Action, Message
from relay.integrations.tms.client import TmsAmbiguous, TmsClient, TmsRejected
from relay.simulators.faketms.transport import Fault, FaultRule
from relay.writeback.runner import find_timeline_match, reference_of
from tests.support.factories import say, seed_ndr, start

SENT = datetime(2027, 1, 8, 5, 0, tzinfo=UTC)
PAYLOAD = {"date": "2027-01-09", "slot": "morning", "note": "Customer confirmed by chat. Ref RL-0123456789ab"}


def _entry(detail: str, at: datetime, event: str = "REATTEMPT_SCHEDULED") -> dict:
    return {"at": at.isoformat().replace("+00:00", "Z"), "event": event, "detail": detail}


def test_reference_is_parsed_from_the_note():
    assert reference_of(PAYLOAD) == "RL-0123456789ab"
    assert reference_of({"note": "no ref here"}) is None


def test_live_detail_format_with_our_reference_is_evidence():
    shipment = {"timeline": [_entry(f"2027-01-09 morning: {PAYLOAD['note']}", SENT + timedelta(seconds=1))]}
    match = find_timeline_match(shipment, PAYLOAD, SENT)
    assert match and match["matched_by"] == "reference" and (match["date"], match["slot"]) == ("2027-01-09", "morning")


def test_reference_wins_even_if_tms_clock_is_behind():
    shipment = {"timeline": [_entry(f"2027-01-09 morning: {PAYLOAD['note']}", SENT - timedelta(minutes=10))]}
    assert find_timeline_match(shipment, PAYLOAD, SENT)["matched_by"] == "reference"


def test_someone_elses_same_slot_booking_is_not_evidence():
    """An ops agent booking the same slot after our lost send must not make us
    tell the customer their own confirmation went through."""
    shipment = {"timeline": [_entry("2027-01-09 morning: booked by courier desk", SENT + timedelta(seconds=30))]}
    assert find_timeline_match(shipment, PAYLOAD, SENT) is None


def test_wrong_slot_or_date_is_not_evidence():
    shipment = {"timeline": [
        _entry(f"2027-01-09 evening: {PAYLOAD['note']}", SENT + timedelta(seconds=1)),
        _entry(f"2027-01-11 morning: {PAYLOAD['note']}", SENT + timedelta(seconds=1)),
    ]}
    assert find_timeline_match(shipment, PAYLOAD, SENT) is None


def test_noteless_entry_counts_only_if_recorded_after_our_send():
    after = {"timeline": [_entry("2027-01-09 morning", SENT + timedelta(seconds=2))]}
    before = {"timeline": [_entry("2027-01-09 morning", SENT - timedelta(hours=3))]}
    assert find_timeline_match(after, PAYLOAD, SENT)["matched_by"] == "date_slot_after_send"
    assert find_timeline_match(before, PAYLOAD, SENT) is None


def test_structured_entries_are_still_understood():
    shipment = {"timeline": [{"at": (SENT + timedelta(seconds=1)).isoformat(), "event": "REATTEMPT_SCHEDULED",
                              "date": "2027-01-09", "slot": "morning"}]}
    assert find_timeline_match(shipment, PAYLOAD, SENT)["matched_by"] == "date_slot_after_send"


def test_client_reads_the_live_replay_header(fake, transport, tenant_key):
    ndr = seed_ndr(fake, tenant_key)
    key = str(uuid.uuid4())
    with TmsClient("http://tms.test", tenant_key, transport=transport) as tms:
        first = tms.reattempt(ndr["awb"], PAYLOAD, key)
        second = tms.reattempt(ndr["awb"], PAYLOAD, key)
    assert first.status_code == second.status_code == 200
    assert (first.replayed, second.replayed) == (False, True)
    assert first.body["next_attempt"] == {"date": "2027-01-09", "slot": "morning"}
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1


def test_reused_key_with_new_payload_silently_replays_the_old_one(fake, transport, tenant_key):
    """Live sandbox behaviour. A system that reused a key for a changed slot would
    tell the customer 'evening' while the courier comes in the morning. RELAY
    therefore never changes a payload under an existing key: a changed slot is a
    new proposal, a new action row and a new key."""
    ndr = seed_ndr(fake, tenant_key)
    key = str(uuid.uuid4())
    with TmsClient("http://tms.test", tenant_key, transport=transport) as tms:
        tms.reattempt(ndr["awb"], PAYLOAD, key)
        replay = tms.reattempt(ndr["awb"], {**PAYLOAD, "slot": "evening"}, key)
        shipment = tms.get_shipment(ndr["awb"])
    assert replay.replayed and replay.body["next_attempt"]["slot"] == "morning"
    assert shipment["next_attempt"] == {"date": "2027-01-09", "slot": "morning"}


def test_new_key_double_books_on_the_tms(fake, transport, tenant_key):
    """Live sandbox accepted a second reattempt with a fresh key and added a second
    REATTEMPT_SCHEDULED entry. Retries must reuse the stored key."""
    ndr = seed_ndr(fake, tenant_key)
    with TmsClient("http://tms.test", tenant_key, transport=transport) as tms:
        tms.reattempt(ndr["awb"], PAYLOAD, str(uuid.uuid4()))
        tms.reattempt(ndr["awb"], PAYLOAD, str(uuid.uuid4()))
        timeline = tms.get_shipment(ndr["awb"])["timeline"]
    assert sum(e["event"] == "REATTEMPT_SCHEDULED" for e in timeline) == 2


def test_tms_errors_use_the_live_envelope(fake, transport, tenant_key):
    ndr = seed_ndr(fake, tenant_key)
    with TmsClient("http://tms.test", tenant_key, transport=transport) as tms:
        tms.opt_out(ndr["awb"], str(uuid.uuid4()))
        try:
            tms.reattempt(ndr["awb"], PAYLOAD, str(uuid.uuid4()))
        except TmsRejected as exc:
            assert (exc.status_code, exc.code) == (409, "OPTED_OUT")
        else:  # pragma: no cover
            raise AssertionError("reattempt after opt-out must be rejected")
        sunday = tms._client.post(f"/v1/shipments/{ndr['awb']}/reattempt", json={"date": "2027-01-10", "slot": "morning"})
    assert sunday.status_code in (409, 422) and "code" in sunday.json()["error"]


def test_pincode_lookup_returns_validity_instead_of_an_error(fake, transport, tenant_key):
    with TmsClient("http://tms.test", tenant_key, transport=transport) as tms:
        assert tms.check_pincode("12345") == {"pincode": "12345", "valid": False, "serviceable": False}
        assert tms.check_pincode("560001")["valid"] is True


def test_lost_response_recovers_through_the_live_timeline_format(client, fake, transport, tenant_key, sf, clock, engine):
    ndr = seed_ndr(fake, tenant_key, language="hi")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "kal subah")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    say(client, conv_id, "haan")

    with sf() as session:
        action = session.scalars(select(Action).where(Action.kind == "reattempt")).one()
        last_bot = session.scalars(
            select(Message.template).where(Message.conversation_id == conv_id, Message.actor == "bot")
            .order_by(Message.id.desc())
        ).first()
    assert action.status == "verified"
    assert action.evidence["source"] == "timeline_reconcile"
    assert action.evidence["entry"]["matched_by"] == "reference"
    assert action.evidence["entry"]["reference"] == reference_of(action.payload)
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1
    assert last_bot == "booked"


def test_lookup_retries_transient_failures_before_opening(client, fake, tenant_key, transport, monkeypatch, clock):
    delays = []
    monkeypatch.setattr("relay.integrations.tms.client.time.sleep", lambda s: (delays.append(s), clock.advance(seconds=s)))
    transport.add(FaultRule("GET", "/ndr", Fault.ERROR_500_BEFORE))
    transport.add(FaultRule("GET", "/ndr", Fault.RATE_LIMIT, retry_after=2))
    _, messages = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    assert len(messages) == 1
    assert delays == [0.25, 2]


def test_lookup_stops_after_three_failures(client, fake, tenant_key, transport, monkeypatch):
    monkeypatch.setattr("relay.integrations.tms.client.time.sleep", lambda _: None)
    transport.add(FaultRule("GET", "/ndr", Fault.ERROR_500_BEFORE, times=4))
    awb = seed_ndr(fake, tenant_key)["awb"]
    result = client.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": tenant_key})
    assert result.status_code == 503
    assert len(transport.injected) == 3


def test_synthetic_ndr_http_route_is_readable_by_engine(fake, clock, tenant_key, client):
    from starlette.testclient import TestClient

    from relay.simulators.faketms.server import create_app

    with TestClient(create_app(fake, clock=clock)) as tms:
        response = tms.post("/v1/sandbox/ndr", headers={"Authorization": f"Bearer {tenant_key}"},
                            json={"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "ta"})
    assert response.status_code == 201
    record = response.json()
    assert record["customer"]["preferred_language"] == "ta"
    _, messages = start(client, tenant_key, record["awb"])
    assert any("\u0b80" <= char <= "\u0bff" for char in messages[0])


def test_redirect_does_not_acknowledge_a_booking():
    redirect = httpx.MockTransport(lambda request: httpx.Response(307, headers={"Location": "/maintenance"}))
    with TmsClient("http://tms.test", "synthetic", transport=redirect) as tms:
        with pytest.raises(TmsAmbiguous):
            tms.reattempt("TEST", PAYLOAD, "test-operation")
