"""Cost per rescued shipment: an estimate from stored use, or the real figure when it is given."""

import pytest

from relay.ops.metrics import DELIVERED_SHARE, HANDOVER_INR, MESSAGE_INR, MODEL_INR
from tests.support.factories import say, seed_ndr, start


def figures(client, headers):
    return client.get("/api/ops/metrics", headers=headers).json()


def booked(client, fake, key):
    cid, first = start(client, key, seed_ndr(fake, key)["awb"])
    replies = say(client, cid, "tomorrow morning") + say(client, cid, "yes")
    return cid, len(first) + len(replies)


def test_no_booking_means_no_estimate(client, fake, tenant_key, ops_headers):
    start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    assert figures(client, ops_headers)["cost_estimate"]["per_rescue_inr"] is None


def test_an_open_booking_counts_for_its_likely_share(client, fake, tenant_key, ops_headers):
    _, sent = booked(client, fake, tenant_key)
    estimate = figures(client, ops_headers)["cost_estimate"]
    assert (estimate["messages"], estimate["handovers"], estimate["model_tokens"]) == (sent, 0, 0)
    assert estimate["per_rescue_inr"] == pytest.approx(sent * MESSAGE_INR / DELIVERED_SHARE, abs=0.01)


def test_cases_with_the_team_and_chats_without_a_booking_cost_too(client, fake, tenant_key, ops_headers, clock, sf):
    from relay.db.models import Conversation, Event

    cid, sent = booked(client, fake, tenant_key)
    other, first = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    sent += len(first) + len(say(client, other, "I want to talk to a person"))
    client.post(f"/api/ops/conversations/{other}/takeover", headers=ops_headers, json={"agent": "Asha"})
    with sf.begin() as db:
        tenant = db.get(Conversation, cid).tenant_id
        db.add(Event(tenant_id=tenant, conversation_id=cid, kind="model.read", actor="system", detail={"tokens": 1000}, created_at=clock.now()))
    estimate = figures(client, ops_headers)["cost_estimate"]
    assert (estimate["messages"], estimate["handovers"], estimate["model_tokens"]) == (sent, 1, 1000)
    spent = sent * MESSAGE_INR + HANDOVER_INR + 1000 * MODEL_INR
    assert estimate["per_rescue_inr"] == pytest.approx(spent / DELIVERED_SHARE, abs=0.01)


def test_a_reported_delivery_counts_in_full_and_a_return_not_at_all(client, fake, tenant_key, ops_headers, monkeypatch):
    from relay.integrations.tms.client import TmsClient

    cid, sent = booked(client, fake, tenant_key)
    for status, rescued in (("DELIVERED", 1), ("RTO_CONFIRMED", 0)):
        monkeypatch.setattr(TmsClient, "get_shipment", lambda self, awb, status=status: {"awb": awb, "status": status})
        client.post(f"/api/ops/conversations/{cid}/refresh", headers=ops_headers)
        estimate = figures(client, ops_headers)["cost_estimate"]
        assert estimate["per_rescue_inr"] == (pytest.approx(sent * MESSAGE_INR, abs=0.01) if rescued else None)


def test_a_booking_the_customer_cancelled_is_no_longer_waiting_for_delivery(client, fake, tenant_key, ops_headers):
    cid, _ = booked(client, fake, tenant_key)
    assert figures(client, ops_headers)["reattempts_pending_outcome"] == 1
    say(client, cid, "please cancel my order")
    say(client, cid, "yes")
    after = figures(client, ops_headers)
    assert after["reattempts_pending_outcome"] == 0 and after["cost_estimate"]["per_rescue_inr"] is None
