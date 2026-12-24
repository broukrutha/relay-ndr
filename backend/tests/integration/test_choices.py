"""Tapping through a whole booking works in every language, at any hour."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from relay.api.app import create_app
from relay.conversation import languages
from relay.core.clock import IST, FrozenClock
from tests.support.factories import practice_chat

HOURS = {
    "morning": datetime(2027, 1, 7, 8, 0, tzinfo=IST),
    "after midnight": datetime(2027, 1, 8, 0, 30, tzinfo=IST),
    "evening, before a sunday": datetime(2027, 1, 9, 21, 0, tzinfo=IST),
}


@pytest.fixture
def practice(settings, sf, fake, transport):
    def build(at, language, reason="CUSTOMER_NOT_REACHABLE"):
        clock = fake.clock = FrozenClock(at)
        app = create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport)
        client = TestClient(app)
        _, desk, read, send = practice_chat(client, reason, language)
        if language == "hi":  # Relay opens in Hinglish and follows the customer's script
            send("नमस्ते")

        def resolved():
            return client.get("/api/preview/metrics", headers=desk).json()["resolved"]

        return read, send, lambda pick: send(read()["choices"][pick]["text"]), resolved

    return build


@pytest.mark.parametrize("hour", HOURS)
@pytest.mark.parametrize("language", languages.supported())
def test_three_taps_book_a_delivery(practice, language, hour):
    read, send, tap, resolved = practice(HOURS[hour], language)
    assert read()["choices"]
    tap(-1)  # the last open day
    tap(-1)  # the last open slot
    done = tap(0)  # yes
    assert done["language"] == language  # tapping never changes the chat's language
    assert done["choices"] == []
    assert resolved() == 1


@pytest.mark.parametrize("language", languages.supported())
def test_tapping_no_books_nothing_and_offers_the_days_again(practice, language):
    read, send, tap, resolved = practice(HOURS["morning"], language)
    tap(0)
    tap(0)
    again = tap(1)
    assert len(again["choices"]) > 2 and again["language"] == language
    assert resolved() == 0


def test_a_question_nobody_answered_after_the_booking_can_go_to_the_team(practice):
    _, send, tap, _ = practice(HOURS["morning"], "en")
    send("tomorrow evening")
    assert send("yes")["choices"] == []
    assert len(send("does the box have a warranty card?")["choices"]) == 1
    asked = tap(0)
    assert asked["waiting_for_team"] and asked["choices"] == []


def test_no_answers_to_tap_when_relay_is_not_asking(practice):
    read, send, _, _ = practice(HOURS["morning"], "en", "ADDRESS_ISSUE")
    assert read()["choices"] == []  # an address has to be written
    read, send, _, _ = practice(HOURS["morning"], "en")
    send("I want to talk to a person")
    assert read()["choices"] == []
