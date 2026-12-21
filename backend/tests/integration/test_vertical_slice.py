"""The first vertical slice, end to end through the evaluator API:

NDR lookup -> Hinglish conversation -> date and slot extraction -> explicit
confirmation -> TMS write -> TMS commits but the response is lost -> safe
recovery -> exactly one booking -> verified shipment timeline.
"""

from __future__ import annotations

from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import say, seed_ndr, start


def _kinds(timeline):
    return [e["kind"] for e in timeline]


def _is_subsequence(expected, actual):
    it = iter(actual)
    return all(kind in it for kind in expected)


def test_hinglish_lost_response_recovers_with_exactly_one_booking(client, fake, transport, tenant_key, ops_headers):
    ndr = seed_ndr(fake, tenant_key, language="hi")

    conv_id, opener = start(client, tenant_key, ndr["awb"])
    assert len(opener) == 1
    assert "Dobara delivery kab karein" in opener[0]  # opens in Hinglish for a 'hi' customer
    assert ndr["awb"][-4:] in opener[0]

    proposal = say(client, conv_id, "kal subah aa jao bhaiya")
    assert len(proposal) == 1
    assert "Sat, 9 Jan (kal), subah" in proposal[0]  # absolute date, IST
    assert fake.bookings(tenant_key) == []  # nothing is written before the customer confirms

    # The TMS applies the write, then the response is lost on the way back.
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    confirmation = say(client, conv_id, "haan ji")

    assert confirmation == ["Ho gaya! Aapki dobara delivery Sat, 9 Jan (kal), subah ke liye book ho gayi hai."]
    bookings = fake.bookings(tenant_key, ndr["awb"])
    assert len(bookings) == 1
    assert (bookings[0]["date"], bookings[0]["slot"]) == ("2027-01-09", "morning")
    assert Fault.COMMIT_THEN_TIMEOUT in transport.injected
    assert len(fake.writes("/reattempt")) == 1  # the timeline proved the write; no resend was needed

    detail = client.get(f"/api/ops/conversations/{conv_id}", headers=ops_headers).json()
    assert detail["state"] == "resolved"
    [action] = [a for a in detail["actions"] if a["kind"] == "reattempt"]
    assert action["status"] == "verified"
    assert action["evidence"]["source"] == "timeline_reconcile"
    assert action["payload"]["date"] == "2027-01-09" and action["payload"]["slot"] == "morning"
    assert _is_subsequence(
        [
            "ndr.ingested",
            "conversation.started",
            "proposal.created",
            "proposal.confirmed",
            "action.requested",
            "action.attempt",
            "action.outcome_unknown",
            "action.reconcile_started",
            "action.reconciled_found",
            "action.settled",
            "conversation.resolved",
        ],
        _kinds(detail["timeline"]),
    ), _kinds(detail["timeline"])


def test_lagging_timeline_resends_with_the_same_key_and_payload(client, fake, transport, tenant_key, ops_headers):
    """If the TMS read model has not caught up, we resend. The resend reuses
    the saved key and payload, so the TMS replays instead of booking again."""
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "tomorrow evening please")

    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_500))
    fake.timeline_lag_reads = 1
    replies = say(client, conv_id, "yes")

    assert replies == ["Done. Your re-delivery is booked for Sat, 9 Jan (tomorrow), evening."]
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1
    posts = fake.writes("/reattempt")
    assert len(posts) == 2
    assert posts[0].idempotency_key == posts[1].idempotency_key is not None
    assert posts[0].payload == posts[1].payload
    assert posts[1].status == 200  # replayed response (live returns 200 for reattempt)

    detail = client.get(f"/api/ops/conversations/{conv_id}", headers=ops_headers).json()
    [action] = detail["actions"]
    assert action["status"] == "verified"
    assert action["evidence"]["replayed"] is True
    assert action["attempts"] == 2
