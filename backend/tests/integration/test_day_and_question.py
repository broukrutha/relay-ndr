"""A message can name a day and ask something: both are taken up."""

from __future__ import annotations

import pytest

from relay.conversation.engine import last_said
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
