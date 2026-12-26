"""Write-back reliability: the TMS can apply a write and lose the response.

Each test asserts the real effect in the fake TMS (bookings made), not only
our own bookkeeping.
"""

from __future__ import annotations

import threading
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from relay.db.models import Action, Conversation, Message
from relay.integrations.tms.client import TmsClient
from relay.simulators.faketms.transport import Fault, FaultRule, SimulatedCrash
from tests.support.factories import expect_deferred, say, seed_ndr, start


def _action(sf, kind="reattempt") -> Action:
    with sf() as session:
        return session.scalars(select(Action).where(Action.kind == kind)).one()


def _bot_templates(sf, conv_id) -> list[str]:
    with sf() as session:
        return list(session.scalars(
            select(Message.template).where(Message.conversation_id == conv_id, Message.actor == "bot").order_by(Message.id)
        ))


def test_commit_then_500_and_process_restart_recovers_once(make_app, settings, fake, transport, tenant_key, sf, clock, new_engine):
    from fastapi.testclient import TestClient

    # Deadline 0: the request returns after the first (ambiguous) attempt, as if the process then died.
    client = TestClient(make_app(settings, eval_write_deadline_s=0))
    ndr = seed_ndr(fake, tenant_key, language="hi")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "kal shaam")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_500))

    expect_deferred(client, conv_id, "haan")
    # The customer chat still records a pending notice while the API defers.
    with sf() as db:
        replies = db.scalars(select(Message.text).where(Message.conversation_id == conv_id, Message.template == "pending")).all()
    assert replies == ["Dhanyavaad. Booking courier system se confirm ki ja rahi hai. Confirm hote hi yahin bataenge."]
    assert _action(sf).status == "uncertain"  # never claimed as success

    restarted = new_engine()
    clock.advance(seconds=5)
    assert restarted.runner.run_due() >= 1

    action = _action(sf)
    assert action.status == "verified" and action.evidence["source"] == "timeline_reconcile"
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1
    assert len({r.idempotency_key for r in fake.writes("/reattempt")}) == 1
    assert _bot_templates(sf, conv_id)[-1] == "booked"  # customer told only after evidence


def test_worker_crash_after_tms_commit_before_local_ack(engine, client, fake, transport, tenant_key, sf, clock, new_engine):
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "monday morning")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_CRASH))

    with pytest.raises(SimulatedCrash):
        engine.handle_customer_message(conv_id, "yes")

    crashed = _action(sf)
    assert crashed.status == "in_flight" and crashed.lease_owner is not None
    assert len(fake.bookings(tenant_key)) == 1  # the TMS did apply it

    restarted = new_engine()
    assert restarted.runner.run_due() == 0  # lease still held: no premature retry
    clock.advance(seconds=31)
    assert restarted.runner.run_due() == 1

    action = _action(sf)
    assert action.status == "verified"
    assert len(fake.bookings(tenant_key)) == 1
    assert len(fake.writes("/reattempt")) == 1
    with sf() as session:
        assert session.get(Conversation, conv_id).state == "resolved"


def test_rate_limit_respects_retry_after_and_books_once(client, fake, transport, tenant_key, sf, clock):
    ndr = seed_ndr(fake, tenant_key, language="ta")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "நாளை மாலை")
    transport.add(FaultRule("POST", "/reattempt", Fault.RATE_LIMIT, retry_after=3))
    confirmed_at = clock.now()

    replies = say(client, conv_id, "ஆம்")
    assert replies and "பதிவு செய்யப்பட்டுள்ளது" in replies[0]
    [post] = fake.writes("/reattempt")
    assert post.at - confirmed_at >= timedelta(seconds=3)
    assert len(fake.bookings(tenant_key)) == 1
    assert Fault.RATE_LIMIT in transport.injected


def test_two_concurrent_confirmations_create_one_booking(client, engine, fake, tenant_key, sf):
    ndr = seed_ndr(fake, tenant_key, language="hi")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "kal dopahar")

    barrier = threading.Barrier(2)
    results: list[list[str]] = []
    errors: list[BaseException] = []

    def confirm():
        try:
            barrier.wait()
            results.append(engine.handle_customer_message(conv_id, "haan"))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=confirm) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    with sf() as session:
        assert len(session.scalars(select(Action).where(Action.kind == "reattempt")).all()) == 1
    assert len(fake.bookings(tenant_key)) == 1
    assert sum("book ho gayi" in " ".join(r) for r in results) == 1


def test_database_refuses_a_second_live_write_for_the_same_ndr(client, fake, tenant_key, sf):
    ndr = seed_ndr(fake, tenant_key)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "kal subah")
    say(client, conv_id, "haan")
    original = _action(sf)
    with pytest.raises(IntegrityError), sf.begin() as session:
        session.add(Action(
            tenant_id=original.tenant_id, conversation_id=original.conversation_id, ndr_pk=original.ndr_pk,
            awb=original.awb, kind="reattempt", proposal_version=original.proposal_version + 1,
            idempotency_key=uuid.uuid4(), payload=original.payload, status="pending", attempt_count=0,
            created_at=original.created_at, updated_at=original.created_at,
        ))


def test_tms_double_books_without_idempotency_key(fake, transport, tenant_key):
    """Control experiment: shows why every write must carry a stable key."""
    ndr = seed_ndr(fake, tenant_key)
    payload = {"date": "2027-01-09", "slot": "morning", "note": "control"}
    with TmsClient("http://tms.test", tenant_key, transport=transport) as tms:
        for _ in range(2):
            tms._client.post(f"/v1/shipments/{ndr['awb']}/reattempt", json=payload)
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 2


def test_unconfirmed_write_escalates_after_max_attempts(make_app, settings, fake, transport, tenant_key, sf):
    from fastapi.testclient import TestClient

    client = TestClient(make_app(settings, action_max_attempts=3))
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "tomorrow afternoon")
    transport.add(FaultRule("POST", "/reattempt", Fault.ERROR_500_BEFORE, times=10))

    replies = say(client, conv_id, "yes")
    assert replies == ["I've passed this to our delivery team. They will reply to you here."]
    action = _action(sf)
    assert action.escalated and action.status == "uncertain" and action.attempt_count == 3
    assert fake.bookings(tenant_key) == []
    with sf() as session:
        conv = session.get(Conversation, conv_id)
        assert (conv.state, conv.escalation_reason) == ("escalated", "write_unconfirmed")


def test_interleaved_confirmation_does_not_leak_another_turns_reply(client, engine, fake, tenant_key, monkeypatch):
    conv, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    say(client, conv, "kal dopahar")
    original = engine.runner.run_until_settled
    other_replies = []

    def interleave(*args, **kwargs):
        other_replies.extend(engine.handle_customer_message(conv, "haan"))
        return original(*args, **kwargs)

    monkeypatch.setattr(engine.runner, "run_until_settled", interleave)
    replies = engine.handle_customer_message(conv, "haan")
    assert len(other_replies) == len(replies) == 1
    assert "book ho gayi" in replies[0]
    assert replies != other_replies
    assert len(fake.bookings(tenant_key)) == 1


def test_worker_claims_actions_without_a_conversation_and_practice_ones(engine, fake, tenant_key, sf, clock):
    """No action is left behind: not one without a conversation, and not one of a
    practice shipment, which is a real shipment of the TMS sandbox."""
    ndr = seed_ndr(fake, tenant_key)
    conv_id, _ = engine.start_conversation(tenant_key, ndr["awb"], channel="chat")
    with sf.begin() as session:
        conv = session.get(Conversation, conv_id)
        orphan = Action(
            tenant_id=conv.tenant_id, conversation_id=None, ndr_pk=conv.ndr_pk, awb=ndr["awb"], kind="opt_out",
            proposal_version=0, idempotency_key=uuid.uuid4(), payload={}, status="pending", attempt_count=0,
            next_attempt_at=clock.now(), created_at=clock.now(), updated_at=clock.now(),
        )
        session.add(orphan)
        session.flush()
        orphan_id = orphan.id
        conv.channel = "demo"
        practice = Action(
            tenant_id=conv.tenant_id, conversation_id=conv_id, ndr_pk=conv.ndr_pk, awb=ndr["awb"], kind="reattempt",
            proposal_version=1, idempotency_key=uuid.uuid4(), payload={"date": "2027-01-09", "slot": "morning"},
            status="pending", attempt_count=0, next_attempt_at=clock.now(), created_at=clock.now(),
            updated_at=clock.now(),
        )
        session.add(practice)
        session.flush()
        practice_id = practice.id
    assert {engine.runner.run_once(), engine.runner.run_once()} == {orphan_id, practice_id}
