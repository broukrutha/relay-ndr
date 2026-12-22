"""Tapping through a whole booking works in every language, at any hour."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from relay.api.app import create_app
from relay.conversation import languages
from relay.core.clock import IST, FrozenClock

HOURS = {
    "morning": datetime(2027, 1, 7, 8, 0, tzinfo=IST),
    "after midnight": datetime(2027, 1, 8, 0, 30, tzinfo=IST),
    "evening, before a sunday": datetime(2027, 1, 9, 21, 0, tzinfo=IST),
}


@pytest.fixture
def practice(settings, sf):
    def build(at, language, reason="CUSTOMER_NOT_REACHABLE"):
        clock = FrozenClock(at)
        client = TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True))
        client.headers["authorization"] = "Bearer demo_" + "a" * 32
        made = client.post("/api/preview/demo", json={"reason": reason, "language": language}).json()
        chat = "/api/preview/chat/" + made["conversation_id"]
        if language == "hi":  # Relay opens in Hinglish and follows the customer's script
            client.post(chat, json={"text": "नमस्ते"})

        def tap(pick):
            offered = client.get(chat).json()["choices"]
            return client.post(chat, json={"text": offered[pick]["text"]}).json()

        return client, chat, tap

    return build


@pytest.mark.parametrize("hour", HOURS)
@pytest.mark.parametrize("language", languages.supported())
def test_three_taps_book_a_delivery(practice, language, hour):
    client, chat, tap = practice(HOURS[hour], language)
    assert client.get(chat).json()["choices"]
    tap(-1)  # the last open day
    tap(-1)  # the last open slot
    done = tap(0)  # yes
    assert done["language"] == language  # tapping never changes the chat's language
    assert done["choices"] == []
    assert client.get("/api/preview/metrics").json()["resolved"] == 1


@pytest.mark.parametrize("language", languages.supported())
def test_tapping_no_books_nothing_and_offers_the_days_again(practice, language):
    client, chat, tap = practice(HOURS["morning"], language)
    tap(0)
    tap(0)
    again = tap(1)
    assert len(again["choices"]) > 2 and again["language"] == language
    assert client.get("/api/preview/metrics").json()["resolved"] == 0


def test_no_answers_to_tap_when_relay_is_not_asking(practice):
    client, chat, _ = practice(HOURS["morning"], "en", "ADDRESS_ISSUE")
    assert client.get(chat).json()["choices"] == []  # an address has to be written
    client, chat, _ = practice(HOURS["morning"], "en")
    client.post(chat, json={"text": "I want to talk to a person"})
    assert client.get(chat).json()["choices"] == []
