"""Orders inside the company's own app: what its server is told, what a customer
can change on the order page, and what stays with the chat or the team."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from relay.api.app import create_app
from relay.conversation import languages
from relay.conversation.phrases import phrase
from relay.core.place import digipin
from relay.db.models import BrandSetting, Event, Message
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import ADDRESS_LINE, CUSTOMER_PHONE, say, seed_ndr, start

KEY = {"Authorization": "Bearer app-test-key"}
DEMO = {"Authorization": "Bearer demo_" + "a" * 32}
EVENING = {"change": "reattempt", "date": "2027-01-09", "slot": "evening"}
ADDRESS = {"line1": "Flat 12B, MG Road", "landmark": "near the lake", "city": "Hyderabad", "pincode": "500034"}


@pytest.fixture
def host(settings, sf, clock, transport):
    settings = replace(settings, app_key="app-test-key", public_url="https://relay.example.com")
    return TestClient(create_app(settings, session_factory=sf, clock=clock, tms_transport=transport))


@pytest.fixture
def order(host, client, fake, tenant_key, sf):
    class Order:
        def __init__(self, language="en", **ndr):
            self.awb = seed_ndr(fake, tenant_key, language=language, **ndr)["awb"]
            self.cid, _ = start(client, tenant_key, self.awb)

        def see(self):
            result = host.get("/api/app/orders/" + self.awb, headers=KEY)
            assert result.status_code == 200, result.text
            return result.json()

        def change(self, expect=200, **body):
            result = host.post(f"/api/app/orders/{self.awb}/changes", headers=KEY, json=body)
            assert result.status_code == expect, result.text
            return result.json()

        def say(self, text):
            return say(client, self.cid, text)

        def said(self):
            with sf() as db:
                return list(db.scalars(select(Message.text).where(Message.conversation_id == self.cid).order_by(Message.id)))

    return Order


def test_the_app_shows_the_order_and_what_can_be_changed(order):
    seen = order().see()
    assert seen["delivery"]["state"] == "missed" and not seen["with_team"]
    assert seen["changes"] == ["reattempt", "address", "prepaid", "rto"]
    assert seen["days"][0] == {"date": "2027-01-08", "slots": ["afternoon", "evening"]}  # 10:30 IST: no morning today
    assert "2027-01-10" not in [day["date"] for day in seen["days"]]  # Sunday
    assert seen["chat"].startswith("https://relay.example.com/chat#cnv_") and seen["unread"] == 1
    assert ADDRESS_LINE not in str(seen) and CUSTOMER_PHONE not in str(seen)


def test_a_time_chosen_in_the_app_is_booked_once_and_confirmed_in_the_chat(order, fake, tenant_key, sf):
    one = order("ta")
    seen = one.change(**EVENING)
    assert seen["delivery"] == {"state": "booked", "date": "2027-01-09", "slot": "evening", "address_updated": False, "payment_link": False}
    assert seen["days"] == [] and "reattempt" not in seen["changes"]
    assert "rto" not in seen["changes"]  # a parcel that is coming is not also sent back
    assert one.change(409, **EVENING, language="en")["detail"] == phrase("moved_on", "en")
    [write] = fake.writes("/reattempt")
    assert (write.payload["date"], write.payload["slot"]) == ("2027-01-09", "evening")
    assert "மாலை" in one.said()[-1]  # the outcome, in the customer's language
    with sf() as db:
        [asked] = db.scalars(select(Event).where(Event.conversation_id == one.cid, Event.kind == "action.requested")).all()
    assert asked.actor == "customer" and asked.detail["via"] == "app"
    assert "booked" not in " ".join(one.said()[:-1]).lower()


def test_two_quick_taps_book_once(order, fake):
    one = order()
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: _status(one), range(4)))
    assert results.count(200) == 1 and set(results) <= {200, 409}
    assert len(fake.writes("/reattempt")) == 1


def _status(one):
    try:
        one.change(**EVENING)
        return 200
    except AssertionError:
        return 409


def test_a_lost_reply_is_never_booked_twice(order, fake, transport):
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT, times=1))
    one = order()
    one.change(**EVENING)
    assert one.see()["delivery"]["state"] == "booked"
    assert len({write.idempotency_key for write in fake.writes("/reattempt")}) == 1


def test_the_other_changes(order, fake):
    fixed = order(reason="ADDRESS_ISSUE")
    seen = fixed.change(change="address", address=ADDRESS)
    assert seen["delivery"]["address_updated"] and seen["shipment"]["place"] == "Hyderabad 500034"
    assert "reattempt" in seen["changes"] and fixed.change(**EVENING)["delivery"]["state"] == "booked"

    paid = order(reason="COD_NOT_READY").change(change="prepaid")
    assert paid["delivery"]["payment_link"] and "prepaid" not in paid["changes"]

    back = order(reason="CUSTOMER_REFUSED").change(change="rto")
    assert back["delivery"]["state"] == "returning" and back["changes"] == []
    assert fake.writes("/rto")[0].payload["reason"] == "Customer chose this in the app"


@pytest.mark.parametrize(
    ("body", "status", "says"),
    [
        ({"change": "reattempt", "date": "2027-01-10", "slot": "morning"}, 422, "slot_gone"),  # Sunday
        ({"change": "reattempt", "date": "2027-01-08", "slot": "morning"}, 422, "slot_gone"),  # already over
        ({"change": "reattempt", "date": "2027-01-20", "slot": "morning"}, 422, "slot_gone"),
        ({"change": "reattempt"}, 422, "slot_gone"),
        ({"change": "address", "address": {**ADDRESS, "city": " "}}, 422, "fill_in"),
    ],
)
def test_a_refusal_is_explained_in_the_language_of_the_app(order, fake, body, status, says):
    for language in languages.supported():
        answer = order().change(status, **body, language=language)
        assert answer["detail"] == phrase(says, language)
    assert not fake.writes("/reattempt") and not fake.writes("/address")


def test_a_pin_code_the_courier_does_not_serve(order, fake):
    answer = order().change(422, change="address", address={**ADDRESS, "pincode": "000000"}, language="hi")
    assert "पिन" in answer["detail"]
    assert not fake.writes("/address")


def test_the_exact_place_goes_with_the_landmark(order, fake):
    """The device's own position, sent by the address form. Anything else in that field is left out."""
    parcel = order(reason="ADDRESS_ISSUE")
    parcel.change(change="address", address={**ADDRESS, "place": "📍 17.412600, 78.448100"})
    [write] = fake.writes("/address")
    assert write.payload == {**ADDRESS, "landmark": f"near the lake, DIGIPIN {digipin(17.4126, 78.4481)}"}
    order(reason="ADDRESS_ISSUE").change(change="address", address={**ADDRESS, "place": "<b>somewhere</b>"})
    assert fake.writes("/address")[-1].payload == ADDRESS


def test_nothing_is_changed_by_an_unknown_request(host, order, fake):
    one = order()
    for body in ({}, {"change": "refund"}, {"change": "opt_out"}):
        assert host.post(f"/api/app/orders/{one.awb}/changes", headers=KEY, json=body).status_code == 422
    assert one.see()["delivery"]["state"] == "missed"


def test_a_case_with_the_team_is_changed_only_with_the_team(order, fake, client, ops_headers):
    """A customer who reported something must not lose the person looking at it."""
    one = order()
    one.say("the delivery boy asked me for extra money")
    seen = one.see()
    assert seen["with_team"] and seen["changes"] == [] and seen["days"] == []
    one.change(409, **EVENING)
    other = order()
    client.post(f"/api/ops/conversations/{other.cid}/takeover", headers=ops_headers, json={"agent": "Asha"})
    assert other.see()["with_team"]
    other.change(409, **EVENING)
    client.post(f"/api/ops/conversations/{other.cid}/done", headers=ops_headers, json={"agent": "Asha"})
    assert other.see()["changes"] == []  # settled by a person, who may have changed it in the TMS
    assert fake.writes("/reattempt") == []


def test_stop_closes_the_chat_but_not_the_order_page(order, fake):
    one = order()
    one.say("STOP")
    seen = one.see()
    assert seen["opted_out"] and seen["chat"] is None and seen["changes"] == [] and seen["unread"] == 0
    before = one.said()
    one.change(409, **EVENING)
    assert one.said() == before and not fake.writes("/reattempt")


def test_the_brands_rules_hold_in_the_app_too(order, fake, sf, clock):
    with sf.begin() as db:
        now = clock.now()
        db.add(BrandSetting(brand="Strict", display_name="Strict", actions_enabled=["reattempt"], languages=["en"], tone="friendly", reminder_minutes=30,
                            voice_enabled=False, created_at=now, updated_at=now))
    try:
        assert order(brand="Strict").see()["changes"] == ["reattempt"]
        order(brand="Strict").change(409, change="rto")
        assert order("hi", brand="Strict").see()["changes"] == []
        assert not fake.writes("/rto")
    finally:
        with sf.begin() as db:
            db.query(BrandSetting).filter(BrandSetting.brand == "Strict").delete()


def test_an_open_question_in_the_chat_does_not_book_a_second_time(order, fake):
    one = order()
    one.say("tomorrow morning")  # Relay now waits for a yes
    one.change(**EVENING)
    one.say("yes")
    assert [w.payload["slot"] for w in fake.writes("/reattempt")] == ["evening"]


def test_only_the_companys_server_may_ask(host, client, order):
    one = order()
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "app-test-key"}, DEMO):
        assert host.get("/api/app/orders/" + one.awb, headers=headers).status_code == 401
        assert host.post(f"/api/app/orders/{one.awb}/changes", headers=headers, json=EVENING).status_code == 401
    assert client.get("/api/app/orders/" + one.awb, headers=KEY).status_code == 503  # no key set on this server
    assert host.get("/api/app/orders/NOPE", headers=KEY).status_code == 404


def test_the_demo_account_has_this_browsers_orders_and_labelled_examples(settings, sf, clock, transport, fake):
    demo = TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport))
    empty = demo.get("/api/preview/orders", headers=DEMO).json()
    assert empty["orders"] == [] and all(x["sample"] and x["changes"] == [] and x["chat"] is None for x in empty["samples"])
    assert {x["delivery"]["state"] for x in empty["samples"]} == {"moving", "delivered"}
    demo.post("/api/preview/demo", headers=DEMO, json={"reason": "CUSTOMER_NOT_REACHABLE", "language": "te"})
    [mine] = demo.get("/api/preview/orders", headers=DEMO).json()["orders"]
    changed = demo.post(f"/api/preview/orders/{mine['awb']}/changes", headers=DEMO, json=EVENING).json()
    assert changed["delivery"]["state"] == "booked" and len(fake.writes("/reattempt")) == 1
    other = {"Authorization": "Bearer demo_" + "b" * 32}
    assert demo.get("/api/preview/orders", headers=other).json()["orders"] == []
    assert demo.get(f"/api/preview/orders/{mine['awb']}", headers=other).status_code == 404
    assert demo.get("/api/preview/orders", headers=KEY).status_code == 401


def test_the_order_list_answers_when_something_changes(settings, sf, clock, transport):
    demo = TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport))
    demo.post("/api/preview/demo", headers=DEMO, json={"reason": "CUSTOMER_NOT_REACHABLE", "language": "en"})
    first = demo.get("/api/preview/orders", headers=DEMO).json()
    assert demo.get("/api/preview/orders", headers=DEMO, params={"since": first["version"]}).status_code == 204
    demo.post(f"/api/preview/orders/{first['orders'][0]['awb']}/changes", headers=DEMO, json=EVENING)
    news = demo.get("/api/preview/orders", headers=DEMO, params={"since": first["version"]}).json()
    assert news["orders"][0]["delivery"]["state"] == "booked" and "samples" not in news
