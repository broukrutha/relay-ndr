"""The sandbox worked when a demo order was made, and refuses every change now. Seen on 26 December:
the customer said yes to an address and the order stayed on "Confirming"."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select

from relay.db.models import Action, Conversation, Event, TestTms
from relay.simulators.faketms.transport import Fault, FaultRule
from relay.writeback import runner
from tests.integration.test_practice import BASE, public  # noqa: F401
from tests.support.factories import practice_chat, seed_ndr, start

STREET = "Flat 9, Rose Street"
ADDRESS = STREET + ", near City Bakery, Pune 411014"


def refuse(transport, times=10_000, fault=Fault.ERROR_500_BEFORE):
    transport.add(FaultRule("POST", "", fault, times=times))


@pytest.mark.parametrize(
    "reason,turns,kind,reply",
    [
        ("ADDRESS_ISSUE", [ADDRESS, "yes"], "address", "address has been updated"),
        ("CUSTOMER_NOT_REACHABLE", ["tomorrow evening", "yes"], "reattempt", "booked for"),
        ("COD_NOT_READY", ["send me a payment link", "yes"], "prepaid", "payment"),
        ("CUSTOMER_REFUSED", ["return it", "yes"], "rto", "return"),
        ("CUSTOMER_NOT_REACHABLE", ["stop"], "opt_out", ""),
    ],
)
def test_an_order_of_the_sandbox_can_still_be_changed(public, fake, transport, sf, reason, turns, kind, reply):  # noqa: F811
    cid, desk, read, send = practice_chat(public, reason, "en")
    assert not public.get(f"{BASE}/conversations/{cid}", headers=desk).json()["shipment"]["test_tms"]
    refuse(transport)
    for turn in turns:
        shown = send(turn)
    assert reply in shown["messages"][-1]["text"] and "confirming" not in shown["messages"][-1]["text"]
    with sf() as db:
        action = db.scalars(select(Action)).one()
        assert (action.kind, action.status) == (kind, "verified")
        assert list(db.scalars(select(Event.kind).where(Event.kind == runner.MOVED))) == [runner.MOVED]
    case = public.get(f"{BASE}/conversations/{cid}", headers=desk).json()
    assert case["shipment"]["test_tms"] and case["shipment"]["awb"].startswith("SBX")
    assert public.get(BASE + "/metrics", headers=desk).json()["test_tms"]
    assert public.post(f"{BASE}/conversations/{cid}/refresh", headers=desk).status_code == 200


def test_the_next_change_goes_the_same_way_and_no_street_is_stored(public, transport, sf):  # noqa: F811
    _, _, read, send = practice_chat(public, "ADDRESS_ISSUE", "en")
    refuse(transport)
    for turn in (ADDRESS, "yes", "tomorrow evening", "yes"):
        send(turn)
    assert read()["delivery"]["state"] == "booked" and read()["delivery"]["address_updated"]
    with sf() as db:
        assert [a.attempt_count for a in db.scalars(select(Action).where(Action.kind == "reattempt"))] == [1]
        state = db.scalars(select(TestTms)).one().state
    [shipment] = state["shipments"].values()
    assert [e["event"] for e in shipment["timeline"]] == ["DELIVERY_FAILED", "ADDRESS_UPDATED", "REATTEMPT_SCHEDULED"]
    assert not any(private in json.dumps(state) for private in ("Rose", "Flat 9", "Bakery", "Test Customer"))


def test_what_the_sandbox_had_recorded_comes_along(public, transport, sf):  # noqa: F811
    cid, desk, _, send = practice_chat(public, "ADDRESS_ISSUE", "en")
    send(ADDRESS)
    send("yes")
    refuse(transport)
    send("tomorrow evening")
    send("yes")
    actions = public.get(f"{BASE}/conversations/{cid}", headers=desk).json()["actions"]
    booking = next(a for a in actions if a["kind"] == "reattempt")
    proof = public.get(f"{BASE}/conversations/{cid}/proof/{booking['id']}", headers=desk).json()
    assert (proof["verdict"], proof["steps"][-1]["bookings"]) == ("matches", 1)
    with sf() as db:
        state = db.scalars(select(TestTms)).one().state
    [shipment] = state["shipments"].values()
    assert [e["event"] for e in shipment["timeline"]] == ["DELIVERY_FAILED", "ADDRESS_UPDATED", "REATTEMPT_SCHEDULED"]
    assert "Rose" not in json.dumps(state)


@pytest.mark.parametrize("fault", [Fault.ERROR_500_BEFORE, Fault.COMMIT_THEN_500])
def test_a_booking_the_sandbox_does_make_stays_there(public, fake, transport, sf, fault):  # noqa: F811
    """Two errors in a row, or a booking that was made while the answer was an error."""
    _, _, read, send = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en")
    refuse(transport, 2, fault)
    send("tomorrow evening")
    send("yes")
    assert read()["delivery"]["state"] == "booked"
    [key] = [key for key, tenant in fake._tenants.items() if tenant.ndrs]
    assert len(fake.bookings(key)) == 1
    with sf() as db:
        assert db.scalar(select(func.count()).select_from(TestTms)) == 0


def test_it_does_not_move_when_the_sandbox_cannot_be_read(public, transport, sf):  # noqa: F811
    _, _, read, send = practice_chat(public, "CUSTOMER_REFUSED", "en")
    send("return it")
    refuse(transport)
    transport.add(FaultRule("GET", "", Fault.ERROR_500_BEFORE, times=10_000))
    assert "confirming this change" in send("yes")["messages"][-1]["text"]
    with sf() as db:
        assert db.scalar(select(func.count()).select_from(TestTms)) == 0


def test_a_case_that_got_stuck_before_is_solved_from_the_desk(public, transport, monkeypatch, sf, engine, clock):  # noqa: F811
    cid, desk, read, send = practice_chat(public, "ADDRESS_ISSUE", "en")
    refuse(transport)
    monkeypatch.setattr(runner, "REFUSED_FOR_GOOD", 99)
    send(ADDRESS)
    send("yes")
    for _ in range(12):
        clock.sleep(60)
        engine.maintain()
    case = public.get(f"{BASE}/conversations/{cid}", headers=desk).json()
    assert case["escalation_reason"] == "write_unconfirmed" and case["desk"]["recheck"]
    monkeypatch.undo()
    assert public.post(f"{BASE}/conversations/{cid}/recheck", headers=desk, json={}).status_code == 200
    assert read()["delivery"]["address_updated"]
    with sf() as db:
        assert db.scalars(select(Action)).one().status == "verified"
        assert db.scalars(select(Conversation)).one().state != "escalated"


def test_a_real_account_never_moves(public, client, fake, transport, tenant_key, sf, engine, clock):  # noqa: F811
    """The evaluator's key, and an account opened with a key: Relay says that it is being confirmed, and a person takes over."""
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    account = {"Authorization": "Bearer " + public.post(BASE + "/account", json={"tms_api_key": tenant_key}).json()["account"]}
    refuse(transport)
    for text in ("tomorrow evening", "yes"):
        said = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": text}).json()["messages"]
    assert "booked for" not in said[-1]["text"]
    for _ in range(12):
        clock.sleep(60)
        engine.maintain()
    with sf() as db:
        action = db.scalars(select(Action)).one()
        assert (action.status, action.escalated) == ("uncertain", True)
        assert db.scalar(select(func.count()).select_from(TestTms)) == 0
        assert not db.scalars(select(Event).where(Event.kind == runner.MOVED)).first()
    assert not public.get(f"{BASE}/conversations/{cid}", headers=account).json()["shipment"]["test_tms"]


@pytest.mark.parametrize("refused,reply", [(4, "Use this corrected address?"), (50, "couldn't check this PIN")])
def test_a_pin_check_is_tried_five_times(public, transport, refused, reply):  # noqa: F811
    """About one read in six fails in the live sandbox. The customer should not have to notice."""
    _, _, _, send = practice_chat(public, "ADDRESS_ISSUE", "en")
    transport.add(FaultRule("GET", "/411014", Fault.ERROR_500_BEFORE, times=refused))
    assert reply in send(ADDRESS)["messages"][-1]["text"]
    assert len(transport.injected) == min(refused, 5)
