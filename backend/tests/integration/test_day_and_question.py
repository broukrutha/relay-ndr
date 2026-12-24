"""A message can name a day and ask something: both are taken up."""

from __future__ import annotations

from datetime import datetime

import pytest

from relay.conversation.engine import last_said
from relay.conversation.nlu import parse
from relay.core.clock import IST
from relay.db.models import Conversation
from tests.support.factories import seed_ndr


@pytest.fixture
def chat(engine, fake, tenant_key, sf):
    def open_chat(language="en"):
        ndr = seed_ndr(fake, tenant_key, language=language, items=[{"sku": "T-1", "name": "Test Kurta", "qty": 1}])
        cid, _ = engine.start_conversation(tenant_key, ndr["awb"], channel="chat")
        with sf.begin() as session:
            session.get(Conversation, cid).language = language

        def say(text):
            replies = engine.handle_customer_message(cid, text)
            with sf() as session:
                return session.get(Conversation, cid), last_said(session, cid), " ".join(replies)

        return say

    return open_chat


@pytest.mark.parametrize(
    "language, text, answer",
    [
        ("en", "tomorrow evening, how much do i have to pay?", "₹799"),
        ("en", "tomorrow evening is fine, what is in the parcel?", "Test Kurta"),
        ("hinglish", "kal shaam ko aana, kitna dena hai?", "₹799"),
        ("te", "repu sayantram ravandi, entha kattali?", "₹799"),
        ("ta", "நாளை மாலை வாங்க, எவ்வளவு பணம்?", "₹799"),
    ],
)
def test_the_question_is_answered_and_the_time_still_needs_a_yes(chat, fake, tenant_key, language, text, answer):
    say = chat(language)
    conv, asked, reply = say(text)
    assert conv.state == "awaiting_confirmation" and conv.proposal_slot == "evening"
    assert answer in reply and reply.count(answer) == 1
    assert fake.bookings(tenant_key) == []
    say({"en": "yes", "hinglish": "haan", "te": "avunu", "ta": "ஆமாம்"}[language])
    assert [b["slot"] for b in fake.bookings(tenant_key)] == ["evening"]


def test_who_will_bring_it_tomorrow(chat):
    conv, asked, reply = chat()("who will bring it tomorrow")
    assert "delivery person" in reply.lower()
    assert conv.draft["date"] and asked == "ask_slot"


def test_the_same_answer_is_not_repeated(chat):
    say = chat()
    assert "₹799" in say("tomorrow evening, how much is it?")[2]
    conv, _, reply = say("sorry tomorrow morning, how much is it?")
    assert "₹799" not in reply and conv.proposal_slot == "morning" and conv.state == "awaiting_confirmation"


def test_a_yes_with_a_question_books_nothing_twice(chat, fake, tenant_key):
    say = chat()
    say("tomorrow evening, how much is it?")
    say("yes")
    say("yes")
    assert len(fake.bookings(tenant_key)) == 1


@pytest.mark.parametrize("text, key", [("leave it with security", "when"), ("tomorrow evening, leave it with security", "propose")])
def test_a_note_is_answered_and_the_open_question_stays(chat, text, key):
    conv, asked, said = chat()(text)
    assert asked == key and said.startswith("Noted. Our delivery team can see this with your order.")


def test_a_yes_with_a_note_books_and_a_note_alone_does_not(chat, fake, tenant_key):
    say = chat()
    say("tomorrow evening")
    say("my brother will take it is that fine")
    assert fake.bookings(tenant_key) == []
    say("yes, and leave it with security")
    assert len(fake.bookings(tenant_key)) == 1


def test_a_day_ruled_out_is_not_offered_again(chat):
    say = chat()
    offered = say("not tomorrow")[2]
    assert "tomorrow" not in offered
    assert "tomorrow" not in say("afternoon")[2]  # nor when only the day is missing
    conv, _, said = say("ok tomorrow then")  # they may still change their mind
    assert conv.state == "awaiting_confirmation" and "tomorrow" in said


def test_away_every_day_relay_can_book(chat):
    conv, asked, _ = chat()("I am away from today")
    assert asked == "too_far" and conv.state == "collecting"


@pytest.mark.parametrize(("text", "slot"), [("tomorrow 11", "morning"), ("kal 5", "evening"), ("saturday 2", "afternoon"), ("friday 25", None), ("friday", None)])
def test_a_bare_number_after_a_day_is_the_hour(clock, text, slot):
    assert parse(text, datetime(2026, 12, 23, 7, 30, tzinfo=IST), "en").slot == slot
