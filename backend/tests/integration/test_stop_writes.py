"""STOP while a write is in progress.

A write whose outcome is unknown when the customer says STOP may be looked
up, but never resent: a resend could apply it for the first time after STOP.
A write that was never sent is cancelled, including one in another
conversation of the same contact. Synthetic data only.
"""

from __future__ import annotations

import httpx
from sqlalchemy import select

from relay.db.models import Action, Conversation, Event, Message
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import expect_deferred, say, seed_ndr, start


def _events(sf, **where):
    with sf() as db:
        query = select(Event.kind)
        for column, value in where.items():
            query = query.where(getattr(Event, column) == value)
        return list(db.scalars(query.order_by(Event.id)))


def _reattempt(sf, conversation_id):
    with sf() as db:
        return db.scalars(
            select(Action).where(Action.kind == "reattempt", Action.conversation_id == conversation_id)
        ).one()


def _flaky_reads_after_write(monkeypatch, transport, fake, key, awb, *, applied: bool):
    """First re-attempt POST fails (applied or not); shipment reads then fail
    until `reads_ok` is set, so the outcome stays unknown."""
    original, state = transport.handle_request, {"posted": False, "reads_ok": False, "posts": 0}

    def handler(request):
        path = request.url.path
        if request.method == "POST" and path.endswith("/reattempt"):
            state["posts"] += 1
        if request.method == "POST" and path.endswith("/reattempt") and not state["posted"]:
            state["posted"] = True
            if applied:
                original(request)  # the TMS applies it; the response is lost
            return httpx.Response(500, json={"error": {"code": "INTERNAL"}}, request=request)
        if request.method == "GET" and path.endswith(f"/shipments/{awb}") and state["posted"] and not state["reads_ok"]:
            return httpx.Response(500, json={"error": {"code": "INTERNAL"}}, request=request)
        return original(request)

    monkeypatch.setattr(transport, "handle_request", handler)
    return state


def _drain(engine, clock, rounds=30):
    for _ in range(rounds):
        clock.advance(minutes=5)
        engine.runner.run_due()


def test_unknown_write_is_not_resent_after_stop(client, engine, fake, transport, tenant_key, sf, clock, monkeypatch):
    ndr = seed_ndr(fake, tenant_key, language="en")
    cid, _ = start(client, tenant_key, ndr["awb"])
    say(client, cid, "tomorrow morning")
    state = _flaky_reads_after_write(monkeypatch, transport, fake, tenant_key, ndr["awb"], applied=False)
    expect_deferred(client, cid, "yes")
    assert _reattempt(sf, cid).status == "uncertain"

    say(client, cid, "STOP")
    state["reads_ok"] = True
    _drain(engine, clock)

    action = _reattempt(sf, cid)
    assert state["posts"] == 1 and fake.bookings(tenant_key) == []  # never resent
    assert action.status == "uncertain" and action.escalated
    assert "action.not_resent_after_stop" in _events(sf, action_id=action.id)
    assert ndr["awb"] in fake.opt_outs(tenant_key)
    with sf() as db:
        last = db.scalars(select(Message).where(Message.conversation_id == cid).order_by(Message.id)).all()[-1]
        assert last.actor == "customer"  # nothing sent after STOP


def test_unknown_write_found_after_stop_is_recorded_but_not_announced(
    client, engine, fake, transport, tenant_key, sf, clock, monkeypatch
):
    ndr = seed_ndr(fake, tenant_key, language="en")
    cid, _ = start(client, tenant_key, ndr["awb"])
    say(client, cid, "tomorrow morning")
    state = _flaky_reads_after_write(monkeypatch, transport, fake, tenant_key, ndr["awb"], applied=True)
    expect_deferred(client, cid, "yes")
    say(client, cid, "STOP")
    state["reads_ok"] = True
    _drain(engine, clock)

    action = _reattempt(sf, cid)
    assert action.status == "verified" and state["posts"] == 1
    assert len(fake.bookings(tenant_key)) == 1
    with sf() as db:
        bot_after = db.scalars(
            select(Message).where(Message.conversation_id == cid, Message.template == "booked")
        ).all()
        assert bot_after == []


def test_stop_in_one_conversation_cancels_unsent_writes_of_the_same_contact(
    engine, fake, transport, tenant_key, sf, clock
):
    first = seed_ndr(fake, tenant_key, language="en")
    second = seed_ndr(fake, tenant_key, language="en")  # same synthetic phone: same contact
    cid_a, _ = engine.start_conversation(tenant_key, first["awb"], channel="chat")
    cid_b, _ = engine.start_conversation(tenant_key, second["awb"], channel="chat")
    engine.handle_customer_message(cid_b, "tomorrow morning")
    transport.add(FaultRule("POST", "/reattempt", Fault.NOT_SENT, times=1_000))
    engine.handle_customer_message(cid_b, "yes")
    assert _reattempt(sf, cid_b).status == "pending"

    engine.handle_customer_message(cid_a, "STOP")
    transport.rules.clear()
    _drain(engine, clock)

    action = _reattempt(sf, cid_b)
    assert action.status == "cancelled" and fake.bookings(tenant_key) == []
    assert "action.cancelled" in _events(sf, action_id=action.id)
    with sf() as db:
        assert db.get(Conversation, cid_b).opted_out


def test_return_already_in_place_is_not_written_again(client, fake, tenant_key, sf):
    ndr = seed_ndr(fake, tenant_key, reason="CUSTOMER_REFUSED", language="en")
    cid, _ = start(client, tenant_key, ndr["awb"])
    say(client, cid, "I did not order this")
    fake._tenants[tenant_key].shipments[ndr["awb"]]["status"] = "RTO_CONFIRMED"
    say(client, cid, "Yes")
    assert fake.writes("/rto") == []
    with sf() as db:
        action = db.scalars(select(Action).where(Action.kind == "rto")).one()
        assert action.status == "verified" and action.evidence["source"] == "shipment_status"
        assert db.get(Conversation, cid).state == "resolved"


def test_stop_after_a_crash_never_gets_a_late_booking_confirmation(client, engine, fake, transport, tenant_key, sf, clock):
    """Found by the conversation fuzzer: the worker crashed after the TMS
    committed; the next turn was STOP, and settling the old write first sent
    "Done, booked" in reply to the STOP."""
    import pytest

    from relay.simulators.faketms.transport import SimulatedCrash

    ndr = seed_ndr(fake, tenant_key, language="en")
    cid, _ = start(client, tenant_key, ndr["awb"])
    say(client, cid, "tomorrow morning")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_CRASH))
    with pytest.raises(SimulatedCrash):
        engine.handle_customer_message(cid, "yes")
    clock.advance(minutes=20)  # lease and synchronous deadline have passed

    assert engine.handle_customer_message(cid, "STOP") == []
    with sf() as db:
        conv = db.get(Conversation, cid)
        booked = db.scalars(select(Message).where(Message.conversation_id == cid, Message.template == "booked")).all()
        action = _reattempt(sf, cid)
    assert conv.opted_out and booked == []
    assert action.status == "verified" and len(fake.bookings(tenant_key)) == 1  # recorded, not announced
