"""The order card: what is in the parcel, where it goes, who brings it, and in
which language the chat goes on."""

from __future__ import annotations

import pytest
from sqlalchemy import select, text

from relay.conversation import languages
from relay.core.capability import chat_key
from relay.db.models import Conversation, Event, Message, Ndr, Notice
from tests.support.factories import ADDRESS_LINE, PINCODE, practice_chat, say, seed_ndr, start

NAME, PHONE = "Suresh Babu", "9876501234"
ITEM = [{"sku": "T-1", "name": "Test Kurta", "qty": 2}]


@pytest.fixture
def case(client, fake, tenant_key, ops_headers, engine):
    class Case:
        def __init__(self, **ndr):
            self.awb = seed_ndr(fake, tenant_key, items=ITEM, **{"language": "en", **ndr})["awb"]
            self.cid, _ = start(client, tenant_key, self.awb)
            self.key = {"Authorization": "Bearer " + chat_key(engine.vault, self.cid)}

        def chat(self):
            return client.get("/api/chat/" + self.cid, headers=self.key).json()

        def desk(self):
            return client.get(f"/api/ops/conversations/{self.cid}", headers=ops_headers).json()

        def say(self, text):
            return say(client, self.cid, text)

        def courier(self, name=NAME, phone=PHONE, expect=200):
            url = f"/api/ops/conversations/{self.cid}/courier"
            result = client.post(url, headers=ops_headers, json={"agent": "Asha", "name": name, "phone": phone})
            assert result.status_code == expect, result.text
            return result.json()

        def language(self, code, expect=200):
            result = client.post(f"/api/chat/{self.cid}/language", headers=self.key, json={"language": code})
            assert result.status_code == expect, result.text
            return result.json()

        def book(self):
            self.say("tomorrow morning")
            self.say("yes")

    return Case


def test_the_customer_sees_the_order_but_not_the_street(case):
    chat = case().chat()
    [item] = chat["shipment"]["items"]
    assert (item["name"], item["qty"], item["drawing"], item["photo"]) == ("Test Kurta", 2, "kurta", None)
    assert chat["shipment"]["place"] == f"Testpur {PINCODE}"
    assert chat["shipment"]["attempt_no"] == 1 and chat["shipment"]["reason"] == "CUSTOMER_NOT_REACHABLE"
    assert chat["courier"] is None
    assert ADDRESS_LINE not in str(chat)


def test_a_corrected_address_shows_the_new_place(case):
    c = case(reason="ADDRESS_ISSUE")
    c.say("Flat 9, Rose Villa, Jubilee Hills, near the park, Hyderabad 500034")
    c.say("yes")
    shipment = c.chat()["shipment"]
    assert c.chat()["delivery"]["address_updated"] and shipment["place"] == "Hyderabad 500034"


@pytest.mark.parametrize(
    "text, city",
    [
        ("Flat 9, MG Road, near the park, Bengaluru - 560034", "Bengaluru"), ("12 Park Street, near temple, Pune 411014", "Pune"),
        ("ఫ్లాట్ 9, పార్క్ దగ్గర, హైదరాబాద్ 500034", "హైదరాబాద్"), ("Flat 9, MG Road, near the park, 560034", "Testpur"),
        ("Flat 9, Delhi Road, near Pune Bakery, 411014", "Testpur"),
    ],
)
def test_a_new_city_in_a_corrected_address_is_noticed(text, city):
    from relay.conversation.address import address_fields

    fields, _ = address_fields(text, {}, "Testpur")
    assert fields["city"] == city and (city == "Testpur" or city not in fields["line1"])


def test_the_brand_picture_is_used_once_the_brand_gives_one(case, client, ops_headers):
    c = case()
    settings = client.get("/api/ops/brands", headers=ops_headers).json()["items"][0]["settings"]
    url = "/api/ops/brands/Acme Test"
    bad = client.put(url, headers=ops_headers, json={**settings, "photos": "http://img.example.com/{sku}"})
    assert bad.status_code == 422 and "https" in bad.json()["detail"]
    client.put(url, headers=ops_headers, json={**settings, "photos": "https://img.example.com/{sku}.jpg"})
    assert c.chat()["shipment"]["items"][0]["photo"] == "https://img.example.com/T-1.jpg"
    assert c.desk()["items"][0]["photo"] == "https://img.example.com/T-1.jpg"


def test_naming_the_delivery_person_shows_them_and_tells_a_booked_customer(case, sf, caplog):
    c = case()
    c.book()
    assert c.courier(phone="+91 98765 01234")["told"] is True
    chat = c.chat()
    assert chat["courier"] == {"name": NAME, "phone": "+91" + PHONE, "example": False}
    assert chat["messages"][-1]["text"] == f"Your delivery person is {NAME}. You can call them from the top of this chat."
    assert chat["messages"][-1]["local_voice_only"] is True  # a name is never sent to a speech service
    assert c.courier()["told"] is False  # saved again: nothing new to say
    assert c.courier(name="Meena R.", phone="")["told"] is True
    assert c.chat()["messages"][-1]["text"].startswith("Your delivery person is Meena R.")
    assert c.chat()["courier"]["phone"] is None
    with sf() as session:
        stored = session.scalars(select(Ndr.courier_enc)).one()
        events = session.execute(select(Event.kind, Event.detail).where(Event.kind.like("courier.%"))).all()
        dump = str(session.execute(text("SELECT * FROM events")).all())
        said = " ".join(session.scalars(select(Message.text)))
    assert "Meena" not in stored
    assert [(kind, detail["agent"], detail["phone"]) for kind, detail in events] == [
        ("courier.named", "Asha", True), ("courier.named", "Asha", False)
    ]
    assert PHONE not in said + dump + caplog.text and NAME not in dump + caplog.text


def test_before_a_booking_the_person_is_shown_without_a_message(case):
    c = case()
    before = len(c.chat()["messages"])
    assert c.courier()["told"] is False
    chat = c.chat()
    assert chat["courier"]["name"] == NAME and len(chat["messages"]) == before


def test_asking_who_comes_does_not_lose_the_open_question(case, fake, tenant_key):
    c = case()
    c.say("tomorrow evening")
    c.courier()
    first, second = c.say("who will bring it?")
    assert NAME in first and PHONE not in first and "evening" in second
    c.say("yes")
    assert [b["slot"] for b in fake.bookings(tenant_key)] == ["evening"]


def test_taking_the_person_off_again(case):
    c = case()
    c.courier()
    c.courier(name="", phone="")
    assert c.chat()["courier"] is None
    assert "No delivery person has been named" in c.say("who is the delivery boy?")[0]


@pytest.mark.parametrize(
    "name, phone",
    [
        ("", PHONE), (NAME, "12345"), (NAME, "5876501234"), (NAME, "98765012345"), ("Call 98765", ""), ("www.example.com", ""),
        ("<b>Ravi</b>", ""), ("Ravi https://x", ""), ("Ravi, pay online", ""), (".", ""), ("Ravi\u202eevil", ""),
    ],
)
def test_names_and_numbers_that_cannot_be_right_are_refused(case, name, phone):
    c = case()
    c.courier(name, phone, expect=422)
    assert c.chat()["courier"] is None


@pytest.mark.parametrize("name", ["రవి కుమార్", "रवि कुमार", "ரவி குமார்", "M. K. O'Neil-Rao", "محمد علی"])
def test_a_name_may_be_in_any_script(case, name):
    c = case()
    c.courier(name)
    assert c.chat()["courier"]["name"] == name


def test_no_person_is_named_after_stop_or_on_a_return(case):
    stopped, returned = case(phone="9000000071"), case(phone="9000000072")
    stopped.say("STOP")
    stopped.courier(expect=409)
    returned.say("return it")
    returned.say("yes")
    returned.courier(expect=409)
    assert returned.desk()["desk"]["courier"] is False


def test_a_person_who_has_the_chat_tells_the_customer_themselves(case, client, ops_headers):
    c = case()
    c.book()
    client.post(f"/api/ops/conversations/{c.cid}/takeover", headers=ops_headers, json={"agent": "Asha"})
    before = len(c.chat()["messages"])
    assert c.courier()["told"] is False and len(c.chat()["messages"]) == before
    assert c.chat()["courier"]["name"] == NAME


def test_a_practice_chat_shows_an_example_person_without_a_number(settings, sf, clock, transport):
    from fastapi.testclient import TestClient

    from relay.api.app import create_app

    client = TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport))
    cid, desk, read, send = practice_chat(client, "CUSTOMER_NOT_REACHABLE", "en")
    assert read()["courier"] == {"name": "Ravi Kumar", "phone": None, "example": True}
    assert "call them" not in send("who will deliver it?")["messages"][-2]["text"]
    made = client.post(f"/api/preview/conversations/{cid}/courier", headers=desk, json={"name": NAME, "phone": PHONE})
    assert made.status_code == 200 and read()["courier"]["example"] is False
    other = {"Authorization": "Bearer demo_" + "b" * 32}
    assert client.post(f"/api/preview/conversations/{cid}/courier", headers=other, json={"name": NAME}).status_code == 404


@pytest.mark.parametrize("code", [c for c in languages.supported() if c != "en"])
def test_choosing_a_language_repeats_the_open_question_in_it(case, code, fake, tenant_key):
    from relay.conversation.choices import yes_no

    c = case()
    c.say("tomorrow evening")
    chat = c.language(code)["chat"]
    assert chat["language"] == code and [x["text"] for x in chat["choices"]][:2] == list(yes_no(code))
    assert chat["messages"][-1]["text"] != chat["messages"][-2]["text"]
    c.say(yes_no(code)[0])
    assert [b["slot"] for b in fake.bookings(tenant_key)] == ["evening"]


def test_choosing_a_language_says_nothing_when_relay_has_nothing_to_ask(case, client, ops_headers, sf):
    c = case()
    assert len(c.language("en")["chat"]["messages"]) == 1  # the language it already has
    c.language("xx", expect=422)
    client.post(f"/api/ops/conversations/{c.cid}/takeover", headers=ops_headers, json={"agent": "Asha"})
    chat = c.language("te")["chat"]
    assert chat["language"] == "te" and len(chat["messages"]) == 1
    c.say("STOP")
    before = len(c.chat()["messages"])
    after = c.language("hi")["chat"]
    assert after["language"] == "te" and len(after["messages"]) == before


def test_a_booked_customer_reads_the_booking_in_the_chosen_language(case):
    c = case()
    c.book()
    assert "శనివారం" in c.language("te")["chat"]["messages"][-1]["text"]


def test_languages_cannot_be_flipped_without_end(case):
    c = case()
    for i in range(10):
        c.language(["te", "en"][i % 2])
    c.language("te", expect=429)


def test_the_language_link_opens_only_its_own_chat(case, client):
    mine, other = case(phone="9000000081"), case(phone="9000000082")
    assert client.post(f"/api/chat/{other.cid}/language", headers=mine.key, json={"language": "te"}).status_code == 403


def test_the_notification_names_the_person_but_not_the_number(case, engine, sf):
    c = case()
    c.book()
    c.courier()
    with sf.begin() as session:
        conv = session.get(Conversation, c.cid)
        message = session.scalars(select(Message).where(Message.conversation_id == c.cid).order_by(Message.id.desc())).first()
        notice = Notice(kind="message", message_id=message.id, conversation_id=c.cid)
        _, body, _ = engine.alerts._words(session, notice, conv)
        session.expunge_all()
    assert NAME in body and PHONE not in body


@pytest.mark.parametrize("text", ["delivery boy number?", "delivery wale ka number do", "delivery boy number ivvandi", "driver's number please"])
def test_asking_for_the_number_shows_it_once_there_is_one(case, sf, text):
    unknown = case(phone="9000000091")
    unknown.say(text)
    with sf() as session:
        assert session.get(Conversation, unknown.cid).state == "escalated"
    named = case(phone="9000000092")
    named.courier()
    assert NAME in named.say(text)[0] and PHONE not in " ".join(m["text"] for m in named.chat()["messages"])


def test_a_complaint_about_the_person_still_goes_to_the_team(case, sf):
    c = case()
    c.courier()
    c.say("the delivery boy was rude, i want to talk to your manager")
    with sf() as session:
        assert session.get(Conversation, c.cid).state == "escalated"
