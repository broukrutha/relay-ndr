"""A shared position in the chat: kept, read back, written to the TMS once. Invented places."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from relay.conversation.engine import last_said
from relay.conversation.languages import supported
from relay.core.place import digipin
from relay.db.models import Conversation, Event, Message
from tests.support.factories import seed_ndr

PIN = "📍 12.971600, 77.594600"
CODE = digipin(12.9716, 77.5946)


@pytest.fixture
def chat(engine, fake, tenant_key, sf):
    def open_chat(reason="ADDRESS_ISSUE", language="en"):
        ndr = seed_ndr(fake, tenant_key, reason=reason, language=language)
        cid, _ = engine.start_conversation(tenant_key, ndr["awb"], channel="chat")
        with sf.begin() as session:
            session.get(Conversation, cid).language = language

        def say(text):
            replies = engine.handle_customer_message(cid, text)
            with sf() as session:
                return last_said(session, cid), " ".join(replies)

        say.id, say.awb = cid, ndr["awb"]
        return say

    return open_chat


def test_the_place_goes_to_the_courier_behind_the_landmark(chat, fake, tenant_key, sf):
    say = chat()
    said, reply = say(PIN)
    assert said == "address" and reply.startswith("Got your exact location.")
    assert say("Flat 7, Rose Apartments, 560034")[0] == "landmark"
    said, reply = say("behind the bank")
    assert said == "confirm_address" and f"behind the bank, DIGIPIN {CODE}" in reply
    assert say("yes")[0] == "done_address"
    [write] = fake.writes("/address")
    sent = write.payload
    assert sent["landmark"] == f"behind the bank, DIGIPIN {CODE}" and set(sent) == {"line1", "landmark", "city", "pincode"}
    with sf() as session:
        kinds = session.scalars(select(Event.kind).where(Event.conversation_id == say.id)).all()
        assert kinds.count("address.place_shared") == 1
        assert not any(CODE in str(e.detail) or "12.97" in str(e.detail) for e in session.scalars(select(Event)))


def test_all_in_one_message_and_a_new_place_before_the_yes(chat, fake, tenant_key):
    say = chat()
    assert CODE in say(f"Flat 7, Rose Apartments, near the bank, 560034, {PIN}")[1]
    said, reply = say("DIGIPIN 4T3-96F-42L7")
    assert said == "confirm_address" and "4T396F42L7" in reply and CODE not in reply
    say("yes")
    assert [write.payload["landmark"] for write in fake.writes("/address")] == ["the bank, DIGIPIN 4T396F42L7"]


@pytest.mark.parametrize("reason", ["CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED"])
def test_the_address_the_order_has_is_kept_when_it_was_not_the_problem(chat, reason):
    """The courier could not find the door: one landmark is all Relay asks for."""
    say = chat(reason)
    said, reply = say(PIN)
    assert said == "landmark" and reply.startswith("Got your exact location.")
    said, reply = say("opposite the school")
    assert said == "confirm_address" and f"opposite the school, DIGIPIN {CODE}" in reply


def test_a_short_map_link_is_not_an_address(chat):
    said, reply = chat()("https://maps.app.goo.gl/AbC123xyz")
    assert said == "address" and reply.startswith("I can't open map links.")


@pytest.mark.parametrize("language", supported())
def test_in_every_language(chat, language):
    said, reply = chat(language=language)(PIN)
    assert said == "address" and "12.97" not in reply and CODE not in reply


def test_a_place_after_stop_changes_nothing(chat, sf):
    say = chat()
    say("STOP")
    assert say(PIN)[1] == ""


def test_relay_takes_it_even_while_the_team_has_the_case(chat):
    """As with a typed address (see test_after_booking): the customer does not wait for a person."""
    say = chat()
    say("I want to talk to a person")
    assert say(PIN)[1].startswith("Got your exact location.")


def test_a_person_who_took_over_gets_it_and_relay_stays_quiet(chat, engine, sf):
    say = chat()
    engine.set_takeover(say.id, "Asha", True)
    assert say(PIN)[1] == ""
    with sf() as session:
        assert session.scalars(select(Message.text).where(Message.conversation_id == say.id, Message.actor == "customer")).all() == [PIN]
