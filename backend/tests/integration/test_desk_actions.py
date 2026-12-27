"""An operator can finish a case on the desk, safely.

Every write goes through the same outbox as a customer's "yes": one stored
idempotency key, the shipment read before the first send, and success only when
the TMS confirms it.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from relay.db.models import Action, Conversation, Event, Message
from tests.support.factories import say, seed_ndr, start

ADDRESS = {"line1": "Flat 12B, MG Road", "landmark": "near the lake", "city": "Hyderabad", "pincode": "500034"}
ASK = {"en": "I want to talk to a person", "ta": "எனக்கு ஒரு நபரிடம் பேச வேண்டும்"}


@pytest.fixture
def desk(client, ops_headers):
    class Desk:
        def post(self, cid, path, body=None, expect=200):
            result = client.post(f"/api/ops/conversations/{cid}/{path}", headers=ops_headers, json=body or {})
            assert result.status_code == expect, result.text
            return result.json()

        def solve(self, cid, action, expect=200, **fields):
            return self.post(cid, "resolve", {"action": action, "customer_agreed": True, **fields}, expect)

        def get(self, cid):
            return client.get(f"/api/ops/conversations/{cid}", headers=ops_headers).json()

        def queue(self, **query):
            return client.get("/api/ops/conversations", headers=ops_headers, params=query).json()

    return Desk()


def waiting(client, fake, key, language="en", **ndr):
    """A case that needs a person."""
    awb = seed_ndr(fake, key, language=language, **ndr)["awb"]
    cid, _ = start(client, key, awb)
    say(client, cid, ASK[language])
    return cid, awb


def bot(sf, cid):
    with sf() as db:
        return list(
            db.scalars(
                select(Message.text).where(Message.conversation_id == cid, Message.actor == "bot").order_by(Message.id)
            )
        )


def test_an_operator_books_a_new_attempt_and_the_customer_is_told(client, fake, tenant_key, sf, desk):
    cid, awb = waiting(client, fake, tenant_key, "ta")
    assert desk.get(cid)["state"] == "escalated"
    offered = desk.get(cid)["desk"]["dates"]
    assert offered[0] == {"date": "2027-01-08", "slots": ["afternoon", "evening"]}  # 10:30 IST: no morning today
    assert "2027-01-10" not in [d["date"] for d in offered]  # Sunday

    result = desk.solve(cid, "reattempt", date="2027-01-09", slot="evening")

    assert result["status"] in ("acknowledged", "verified")
    assert fake.bookings(tenant_key) == [
        {"awb": awb, "date": "2027-01-09", "slot": "evening", "created_at": fake.bookings(tenant_key)[0]["created_at"]}
    ]
    case = desk.get(cid)
    assert (case["state"], case["human_takeover"], case["escalation_reason"]) == ("resolved", False, None)
    assert "மாலை" in bot(sf, cid)[-1]  # the outcome, once, in the customer's language
    with sf() as db:
        [asked] = db.scalars(select(Event).where(Event.conversation_id == cid, Event.kind == "action.requested")).all()
    assert asked.actor == "agent" and asked.detail["customer_agreed"] is True
    # Relay has the chat again and still knows the booking.
    assert "மாலை" in " ".join(say(client, cid, "எப்போது வரும்?") + bot(sf, cid)[-1:])


def test_the_operator_must_say_that_the_customer_agreed(client, fake, tenant_key, desk):
    cid, _ = waiting(client, fake, tenant_key)
    for body in ({}, {"customer_agreed": False}):
        desk.post(cid, "resolve", {"action": "rto", **body}, expect=422)
    assert fake.writes("/rto") == []


@pytest.mark.parametrize(
    "fields",
    [
        {"date": "2027-01-10", "slot": "morning"},  # Sunday
        {"date": "2027-01-08", "slot": "morning"},  # already started
        {"date": "2027-01-20", "slot": "morning"},  # too far
        {"date": "2027-01-09", "slot": "night"},
        {"date": "2027-01-09"},
        {},
    ],
)
def test_a_day_the_courier_cannot_serve_is_refused_before_the_tms(client, fake, tenant_key, desk, fields):
    cid, _ = waiting(client, fake, tenant_key)
    desk.solve(cid, "reattempt", expect=422, **fields)
    assert fake.writes("/reattempt") == []
    assert desk.get(cid)["state"] == "escalated"


@pytest.mark.parametrize(
    "action,path,fields",
    [("rto", "/rto", {}), ("prepaid", "/payment-mode", {}), ("address", "/address", {"address": ADDRESS})],
)
def test_the_other_changes(client, fake, tenant_key, sf, desk, action, path, fields):
    cid, _ = waiting(client, fake, tenant_key)
    before = len(bot(sf, cid))
    desk.solve(cid, action, **fields)
    [write] = fake.writes(path)
    assert desk.get(cid)["state"] == "resolved"
    assert len(bot(sf, cid)) == before + 1
    if action == "address":
        assert write.payload["pincode"] == ADDRESS["pincode"]
        with sf() as db:  # sealed at rest, and never in the audit trail
            stored = db.scalars(select(Action).where(Action.kind == "address")).one()
            assert ADDRESS["line1"] not in str(stored.payload)
            assert ADDRESS["line1"] not in str([e.detail for e in db.scalars(select(Event))])


@pytest.mark.parametrize("bad", [{"pincode": "50003"}, {"line1": " "}, {"pincode": "999999"}])
def test_an_address_the_courier_cannot_serve_is_refused(client, fake, tenant_key, desk, bad):
    cid, _ = waiting(client, fake, tenant_key)
    fake.unserviceable_pincodes.add("999999")
    desk.solve(cid, "address", expect=422, address={**ADDRESS, **bad})
    assert fake.writes("/address") == []


@pytest.mark.parametrize(("bad", "says"), [
    ({"line1": "h"}, "house number"), ({"landmark": "fd"}, "landmark"), ({"city": "df"}, "city"), ({"line1": "...."}, "house number"),
])
def test_an_address_nobody_can_find_is_refused_with_the_field_that_is_wrong(client, fake, tenant_key, desk, bad, says):
    cid, _ = waiting(client, fake, tenant_key)
    assert says in desk.solve(cid, "address", expect=422, address={**ADDRESS, **bad})["detail"]
    assert fake.writes("/address") == []


@pytest.mark.parametrize("good", [{"line1": "12"}, {"line1": "B-12"}, {"line1": "फ्लैट ४, गांधी रोड"}, {"landmark": "KFC"}, {"city": "Goa"}, {"city": "मऊ"}])
def test_a_short_address_that_can_be_found_is_accepted(client, fake, tenant_key, desk, good):
    cid, _ = waiting(client, fake, tenant_key)
    desk.solve(cid, "address", address={**ADDRESS, **good})
    assert len(fake.writes("/address")) == 1


def test_the_desk_learns_whether_the_courier_serves_a_pin_code(client, fake, tenant_key, desk):
    """While the operator types, before anything is sent."""
    cid, _ = waiting(client, fake, tenant_key)
    fake.unserviceable_pincodes.add("509203")

    assert desk.post(cid, "pincode", {"pincode": "500034"}) == {"delivers": True}
    assert desk.post(cid, "pincode", {"pincode": "509203"}) == {"delivers": False}
    for wrong in ("5003", "012345"):
        desk.post(cid, "pincode", {"pincode": wrong}, expect=422)
    assert fake.writes("/address") == []


def test_a_pin_code_waits_a_moment_for_a_full_minute_of_requests(client, fake, tenant_key, desk, monkeypatch):
    from relay.integrations.tms.client import TmsClient, TmsRateLimited
    from relay.ops import resolve

    cid, _ = waiting(client, fake, tenant_key)
    waited, answers = [], [TmsRateLimited(2.0), None]
    check = TmsClient.check_pincode

    def busy(self, pin):
        if answers and (limit := answers.pop(0)):
            raise limit
        return check(self, pin)

    monkeypatch.setattr(TmsClient, "check_pincode", busy)
    monkeypatch.setattr(resolve.time, "sleep", waited.append)
    assert desk.post(cid, "pincode", {"pincode": "500034"}) == {"delivers": True}
    assert waited == [2.0]
    answers[:] = [TmsRateLimited(31.2)]
    assert "32 seconds" in desk.post(cid, "pincode", {"pincode": "500034"}, expect=409)["detail"]
    assert waited == [2.0]


def test_two_operators_pressing_book_make_one_booking(client, fake, tenant_key, ops_headers):
    cid, _ = waiting(client, fake, tenant_key)

    def press(slot):
        body = {"action": "reattempt", "customer_agreed": True, "date": "2027-01-09", "slot": slot}
        return client.post(f"/api/ops/conversations/{cid}/resolve", headers=ops_headers, json=body).status_code

    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(press, ["morning", "evening"] * 2))
    assert codes == [200, 409, 409, 409]
    assert len(fake.bookings(tenant_key)) == 1


def test_a_booked_delivery_is_not_booked_twice(client, fake, tenant_key, desk):
    """The TMS would send the courier twice, so the desk is told to change it there."""
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow evening")
    say(client, cid, "yes")
    say(client, cid, "make it monday morning")
    case = desk.get(cid)
    assert case["escalation_reason"] == "change_after_booking"
    assert "reattempt" not in case["desk"]["actions"]
    assert "already booked" in desk.solve(cid, "reattempt", 409, date="2027-01-11", slot="morning")["detail"]
    assert len(fake.bookings(tenant_key)) == 1


def test_nothing_is_changed_after_stop(client, fake, tenant_key, desk):
    cid, _ = waiting(client, fake, tenant_key)
    say(client, cid, "STOP")
    assert desk.get(cid)["desk"]["actions"] == []
    desk.solve(cid, "reattempt", 409, date="2027-01-09", slot="evening")
    desk.post(cid, "done", expect=200)
    assert desk.get(cid)["opted_out"] is True
    assert fake.writes("/reattempt") == []
    assert say(client, cid, "hello") == []


def test_a_shipment_that_changed_elsewhere_stays_with_the_operator(client, fake, tenant_key, sf, desk):
    cid, awb = waiting(client, fake, tenant_key)
    fake._tenants[tenant_key].shipments[awb]["status"] = "RTO_CONFIRMED"
    before = bot(sf, cid)
    assert desk.solve(cid, "reattempt", date="2027-01-09", slot="evening")["status"] == "failed"
    case = desk.get(cid)
    assert (case["state"], case["escalation_reason"]) == ("escalated", "shipment_state_changed")
    assert bot(sf, cid) == before  # the operator decides what the customer hears
    assert fake.bookings(tenant_key) == []


def test_hand_back_lets_relay_finish_the_case(client, fake, tenant_key, desk):
    """It used to leave the case escalated, and Relay never answered again."""
    cid, _ = waiting(client, fake, tenant_key)
    desk.post(cid, "takeover")
    assert say(client, cid, "hello?") == []
    desk.post(cid, "release")
    assert desk.get(cid)["escalation_reason"] is None
    assert say(client, cid, "tomorrow evening")
    say(client, cid, "yes")
    assert [(b["date"], b["slot"]) for b in fake.bookings(tenant_key)] == [("2027-01-09", "evening")]


def test_hand_back_never_confirms_an_old_proposal(client, fake, tenant_key, desk):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow evening")
    say(client, cid, ASK["en"])
    desk.post(cid, "release")
    say(client, cid, "yes")
    assert fake.bookings(tenant_key) == []


def test_hand_back_keeps_a_booking(client, fake, tenant_key, desk):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow evening")
    say(client, cid, "yes")
    say(client, cid, "make it monday morning")
    desk.post(cid, "release")
    assert desk.get(cid)["state"] == "resolved"
    assert "evening" in " ".join(say(client, cid, "ok"))


def test_a_silent_customer_comes_back_to_the_team_after_hand_back(client, fake, tenant_key, clock, engine, sf, desk):
    cid, _ = waiting(client, fake, tenant_key)
    desk.post(cid, "release")
    for _ in range(3):
        clock.advance(hours=13)
        engine.followups()
    assert desk.get(cid)["escalation_reason"] == "no_reply"
    assert desk.get(cid)["reminders"] == 1


def test_done_clears_the_case_and_a_new_request_brings_it_back(client, fake, tenant_key, desk):
    cid, _ = waiting(client, fake, tenant_key)
    desk.post(cid, "takeover")
    desk.post(cid, "done")
    assert (desk.get(cid)["state"], desk.queue(view="needs")["items"]) == ("closed", [])
    assert say(client, cid, "thanks") == ["You're welcome."]
    assert desk.queue(view="needs")["items"] == []
    assert say(client, cid, "please deliver tomorrow evening")  # not silence
    [case] = desk.queue(view="needs")["items"]
    assert case["escalation_reason"] == "wrote_again"


def test_check_again_settles_a_write_the_tms_never_confirmed(client, fake, tenant_key, sf, desk):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow evening")
    say(client, cid, "yes")
    with sf.begin() as db:  # as left by a TMS outage: result unknown, handed to the desk
        action = db.scalars(select(Action).where(Action.kind == "reattempt")).one()
        action.status, action.escalated, action.settled_at = "uncertain", True, None
        conv = db.get(Conversation, cid)
        conv.state, conv.escalation_reason = "escalated", "write_unconfirmed"
    assert desk.get(cid)["desk"]["recheck"] is True
    desk.post(cid, "done", expect=409)  # an unknown result is never waved through
    desk.post(cid, "recheck")
    assert desk.get(cid)["state"] == "resolved"
    assert len(fake.bookings(tenant_key)) == 1
    desk.post(cid, "recheck", expect=409)


def test_the_queue_puts_people_first(client, fake, tenant_key, clock, desk):
    first, _ = waiting(client, fake, tenant_key)
    clock.advance(minutes=5)
    second, awb = waiting(client, fake, tenant_key, brand="Blue Kart")
    clock.advance(minutes=5)
    start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    queue = desk.queue(view="needs")
    assert [c["conversation_id"] for c in queue["items"]] == [first, second]  # longest wait first
    assert queue["counts"] == {"needs": 2, "active": 1, "done": 0, "all": 3, "waiting": 2}
    assert len(desk.queue(view="active")["items"]) == 1
    assert len(desk.queue()["items"]) == 3
    for text in (awb[-5:], awb.lower(), "blue k"):
        assert [c["conversation_id"] for c in desk.queue(q=text)["items"]] == [second]
    assert desk.queue(q="%")["items"] == desk.queue(q="_x_")["items"] == []


def test_ready_replies_are_in_the_customers_language(client, fake, tenant_key, desk):
    cid, _ = waiting(client, fake, tenant_key, "ta")
    replies = desk.get(cid)["desk"]["replies"]
    assert {"day", "address", "return", "payment"} == set(replies)
    assert all(any("஀" <= c <= "௿" for c in text) for text in replies.values())


@pytest.mark.parametrize("action", ["address", "prepaid"])
def test_changed_order_without_booking_stays_active_until_followup(desk, client, fake, tenant_key, clock, engine, action):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    desk.solve(cid, action, **({"address": ADDRESS} if action == "address" else {}))
    case = desk.get(cid)
    assert case["waiting_for_slot"] and case["desk"]["view"] == "active"
    assert desk.queue(view="active")["counts"]["active"] == 1
    clock.advance(minutes=31)
    assert engine.followups() == 1
    assert desk.get(cid)["reminders"] == 1
    clock.advance(minutes=61)
    assert engine.followups() == 1
    case = desk.get(cid)
    assert case["desk"]["view"] == "needs" and case["reminders"] == 1
    assert not fake.bookings(tenant_key)


def test_rejected_or_replayed_first_reply_does_not_take_over(desk, client, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    body = {"agent": "Asha", "ref": "test-first-reply", "take_over": True}
    desk.post(cid, "reply", dict(body, text="I will refund you tomorrow"), expect=422)
    assert not desk.get(cid)["human_takeover"]
    assert say(client, cid, "tomorrow morning")
    body["text"] = "I can help you with delivery."
    desk.post(cid, "reply", body)
    assert desk.get(cid)["human_takeover"]
    desk.post(cid, "release")
    desk.post(cid, "reply", body)
    case = desk.get(cid)
    assert not case["human_takeover"]
    assert sum(m["actor"] == "agent" for m in case["messages"]) == 1
