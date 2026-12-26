"""A visitor can watch what Relay does when the TMS makes a booking and its reply gets lost."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from relay.db.models import Action, Event, TestTms
from tests.integration.test_practice import BASE, public  # noqa: F401
from tests.support.factories import practice_chat

CASES = [
    ("CUSTOMER_NOT_REACHABLE", ["tomorrow evening", "yes"], "reattempt"),
    ("ADDRESS_ISSUE", ["Flat 9, Rose Street, near City Bakery, Pune 411014", "yes"], "address"),
    ("COD_NOT_READY", ["send me a payment link", "yes"], "prepaid"),
    ("CUSTOMER_REFUSED", ["return it", "yes"], "rto"),
]


@pytest.mark.parametrize("reason,turns,kind", CASES)
def test_a_change_with_a_lost_reply_is_made_once(public, sf, reason, turns, kind):  # noqa: F811
    cid, desk, read, send = practice_chat(public, reason, "en", lose_reply=True)
    for turn in turns:
        send(turn)
    with sf() as db:
        action = db.scalars(select(Action)).one()
        events = list(db.scalars(select(Event.kind).where(Event.action_id == action.id).order_by(Event.id)))
        [shipment] = [x for x in db.scalars(select(TestTms)).one().state["shipments"].values() if x["awb"] == action.awb]
    assert (action.kind, action.status) == (kind, "verified")
    changes = [e["event"] for e in shipment["timeline"] if e["event"] not in ("CREATED", "DELIVERY_FAILED")]
    assert len(changes) == 1, changes  # also where Relay has to send the same key again to find out
    assert "action.outcome_unknown" in events
    case = public.get(f"{BASE}/conversations/{cid}", headers=desk).json()
    assert case["shipment"]["test_tms"] and case["shipment"]["awb"].startswith("RLT")


def test_the_proof_shows_the_lost_reply_and_one_booking(public):  # noqa: F811
    cid, desk, read, send = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en", lose_reply=True)
    send("tomorrow evening")
    assert send("yes")["delivery"]["state"] == "booked"
    [action] = public.get(f"{BASE}/conversations/{cid}", headers=desk).json()["actions"]
    proof = public.get(f"{BASE}/conversations/{cid}/proof/{action['id']}", headers=desk).json()
    sent, now = proof["steps"][-2:]
    assert (sent["times"], sent["unclear"], now["bookings"], proof["verdict"]) == (1, True, 1, "matches")
    assert "No clear reply came back" in proof["report"]


def test_only_the_first_change_loses_its_reply(public, sf):  # noqa: F811
    cid, _, _, send = practice_chat(public, "ADDRESS_ISSUE", "en", lose_reply=True)
    for turn in ("Flat 9, Rose Street, near City Bakery, Pune 411014", "yes"):
        send(turn)
    for turn in ("tomorrow evening", "yes"):
        send(turn)
    with sf() as db:
        lost = db.scalars(select(Action.kind).join(Event, Event.action_id == Action.id).where(Event.kind == "action.outcome_unknown")).all()
        assert set(lost) == {"address"}
        assert {a.status for a in db.scalars(select(Action))} == {"verified"}


def test_another_shipment_of_the_same_visitor_gets_its_reply(public, sf):  # noqa: F811
    practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en", lose_reply=True)
    _, _, read, send = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en")
    send("tomorrow evening")
    send("yes")
    assert read()["delivery"]["state"] == "booked"
    with sf() as db:
        assert "action.outcome_unknown" not in set(db.scalars(select(Event.kind)))


def test_an_account_of_the_real_tms_never_loses_a_reply_on_purpose(public, fake, tenant_key, sf):  # noqa: F811
    account = {"Authorization": "Bearer " + public.post(BASE + "/account", json={"tms_api_key": tenant_key}).json()["account"]}
    made = public.post(BASE + "/demo", headers=account, json={"reason": "CUSTOMER_REFUSED", "language": "en", "lose_reply": True}).json()
    assert not made["case"]["shipment"]["awb"].startswith("RLT") and not made["case"]["shipment"]["test_tms"]
    with sf() as db:
        assert db.scalars(select(TestTms)).first() is None


def test_the_street_is_stored_encrypted_and_shown_again(public, sf):  # noqa: F811
    cid, desk, _, send = practice_chat(public, "ADDRESS_ISSUE", "en", lose_reply=True)
    for turn in ("Flat 9, Rose Street, near City Bakery, Pune 411014", "yes"):
        send(turn)
    with sf() as db:
        stored = db.scalars(select(TestTms)).one().state
    assert "Rose" not in str(stored) and "Bakery" not in str(stored) and "sealed" in str(stored)
    [action] = [a for a in public.get(f"{BASE}/conversations/{cid}", headers=desk).json()["actions"] if a["kind"] == "address"]
    assert action["status"] == "verified"
