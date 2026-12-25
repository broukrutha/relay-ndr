"""Relay offers what can still be booked, a yes accepts it, and it does not go
round in circles."""

from __future__ import annotations

from datetime import datetime

import pytest

from relay.conversation import languages
from relay.conversation.choices import choices, yes_no
from relay.conversation.engine import last_said
from relay.conversation.templates import format_date, slot_label
from relay.core.clock import IST, ist_now
from relay.db.models import Conversation
from tests.support.factories import seed_ndr

ONE_O_CLOCK = datetime(2026, 12, 23, 13, 1, tzinfo=IST)  # a Wednesday; only the evening is left


@pytest.fixture
def chat(engine, fake, tenant_key, sf, clock):
    def open_chat(language="en", at=ONE_O_CLOCK, reason="CUSTOMER_NOT_REACHABLE"):
        clock.set(at)
        ndr = seed_ndr(fake, tenant_key, reason=reason, language=language, items=[{"sku": "T-1", "name": "Test Kurta", "qty": 1}])
        cid, _ = engine.start_conversation(tenant_key, ndr["awb"], channel="chat")
        with sf.begin() as session:
            session.get(Conversation, cid).language = language

        def say(text):
            replies = engine.handle_customer_message(cid, text)
            with sf() as session:
                conv = session.get(Conversation, cid)
                asked = last_said(session, cid)
                taps = [c["label"] for c in choices(conv, asked, ist_now(clock))]
                return conv, (asked if replies else None), " ".join(replies), taps

        return say

    return open_chat


def test_the_only_slot_left_is_offered_and_a_yes_books_it(chat, fake, tenant_key):
    say = chat()
    _, _, reply, taps = say("Wed, 23 Dec (today)")
    assert reply == "On Wed, 23 Dec (today) only evening is still open. Shall we deliver then?"
    assert taps == ["Yes", "No"]
    conv, asked, _, _ = say("Yes")
    assert asked == "booked" and conv.proposal_slot == "evening"
    [booking] = fake.bookings(tenant_key)
    assert (booking["date"], booking["slot"]) == ("2026-12-23", "evening")


def test_short_and_telugu_words_for_afternoon_are_understood_and_never_loop(chat, fake, tenant_key):
    """The chat that went round in circles: Aftrnn, Madhyanam, Yes, Madhyanam."""
    say = chat()
    say("Wed, 23 Dec (today)")
    _, _, reply, _ = say("Aftrnn")
    assert reply == "Today's afternoon delivery is closed. Shall we deliver on Wed, 23 Dec (today), evening?"
    conv, asked, reply, _ = say("Madhyanam")  # they insist on the afternoon: the next one, in Telugu
    assert conv.language == "te" and asked == "instead"
    assert (conv.proposal_date.isoformat(), conv.proposal_slot) == ("2026-12-24", "afternoon")
    conv, asked, _, _ = say("Yes")
    assert asked == "booked"
    [booking] = fake.bookings(tenant_key)
    assert (booking["date"], booking["slot"]) == ("2026-12-24", "afternoon")


@pytest.mark.parametrize("language", languages.supported())
def test_in_every_language_a_closed_slot_leads_to_a_booking(chat, fake, tenant_key, language):
    say = chat(language)
    today = format_date(ONE_O_CLOCK.date(), language, ONE_O_CLOCK.date())
    conv, asked, reply, _ = say(f"{today} {slot_label('afternoon', language)}")
    assert asked == "instead" and conv.proposal_slot == "evening" and slot_label("evening", language) in reply
    conv, asked, _, _ = say(yes_no(language)[0])
    assert asked == "booked" and conv.language == language
    assert [b["slot"] for b in fake.bookings(tenant_key)] == ["evening"]


def test_the_afternoon_that_is_closed_today_is_open_tomorrow(chat):
    say = chat()
    say("this afternoon")
    conv, asked, _, _ = say("then tomorrow")
    assert asked == "propose"
    assert (conv.proposal_date.isoformat(), conv.proposal_slot) == ("2026-12-24", "afternoon")


def test_two_open_slots_are_both_offered(chat):
    say = chat(at=datetime(2026, 12, 23, 9, 30, tzinfo=IST))
    _, asked, reply, taps = say("today")
    assert asked == "ask_slot" and "afternoon or evening?" in reply and "morning" not in reply
    assert taps == ["Afternoon", "Evening"]


def test_a_chosen_slot_is_offered_only_on_days_it_is_open(chat):
    _, asked, reply, taps = chat()("afternoon")
    assert asked == "ask_date" and "today" not in reply
    assert taps == ["Thu, 24 Dec (tomorrow)", "Fri, 25 Dec", "Sat, 26 Dec"]


@pytest.mark.parametrize("language", languages.supported())
def test_a_question_before_the_yes_is_answered_and_the_yes_still_counts(chat, fake, tenant_key, language):
    questions = {
        "en": "how much do I have to pay?", "hinglish": "kitna paisa dena hai?", "hi": "कितने पैसे देने हैं?",
        "ta": "எவ்வளவு பணம் கொடுக்கணும்?", "te": "ఎంత డబ్బు ఇవ్వాలి?", "kn": "ಎಷ್ಟು ಹಣ ಕೊಡಬೇಕು?", "ml": "എത്ര രൂപ കൊടുക്കണം?",
        "mr": "किती पैसे द्यायचे?", "gu": "કેટલા પૈસા આપવાના છે?", "bn": "কত টাকা দিতে হবে?", "as": "কিমান টকা দিব লাগিব?",
        "or": "କେତେ ଟଙ୍କା ଦେବାକୁ ହେବ?", "pa": "ਕਿੰਨੇ ਪੈਸੇ ਦੇਣੇ ਹਨ?", "ur": "کتنے پیسے دینے ہیں؟",
    }
    say = chat(language)
    tomorrow = format_date(datetime(2026, 12, 24).date(), language, ONE_O_CLOCK.date())
    say(f"{tomorrow} {slot_label('evening', language)}")
    conv, asked, reply, _ = say(questions[language])
    assert "₹799" in reply and asked == "reconfirm" and conv.state == "awaiting_confirmation"
    _, asked, _, _ = say(yes_no(language)[0])
    assert asked == "booked"
    assert [b["slot"] for b in fake.bookings(tenant_key)] == ["evening"]


@pytest.mark.parametrize("language", languages.supported())
def test_a_customer_who_is_not_understood_can_tap_to_reach_the_team(chat, language):
    say = chat(language)
    _, _, _, taps = say("zxqv")
    conv, asked, _, _ = say(taps[-1])
    assert asked == "handoff" and conv.escalation_reason == "requested_agent"


def test_the_same_question_twice_goes_to_a_person(chat):
    say = chat()
    assert "with the courier" in say("where is my order?")[2]
    conv, asked, _, _ = say("where is my order")
    assert asked == "handoff" and conv.escalation_reason == "asked_again"


NOBODY_CAME = {
    "en": "I was at home, nobody came", "hinglish": "main ghar pe tha, koi nahi aaya", "hi": "मैं घर पर था, कोई नहीं आया",
    "ta": "நான் வீட்டில்தான் இருந்தேன், யாரும் வரவில்லை", "te": "నేను ఇంట్లోనే ఉన్నాను, ఎవరూ రాలేదు", "kn": "ನಾನು ಮನೆಯಲ್ಲೇ ಇದ್ದೆ, ಯಾರೂ ಬರಲಿಲ್ಲ",
    "ml": "ഞാൻ വീട്ടിൽ ഉണ്ടായിരുന്നു, ആരും വന്നില്ല", "mr": "मी घरीच होतो, कोणीही आले नाही", "gu": "હું ઘરે જ હતો, કોઈ આવ્યું નથી",
    "bn": "আমি বাড়িতেই ছিলাম, কেউ আসেনি", "as": "মই ঘৰতে আছিলো, কোনো অহা নাই", "or": "ମୁଁ ଘରେ ଥିଲି, କେହି ଆସିନାହାନ୍ତି",
    "pa": "ਮੈਂ ਘਰ ਹੀ ਸੀ, ਕੋਈ ਨਹੀਂ ਆਇਆ", "ur": "میں گھر پر ہی تھا، کوئی نہیں آیا",
}


@pytest.mark.parametrize("language", languages.supported())
def test_a_customer_who_says_nobody_came_is_heard_and_counted(chat, sf, language):
    from sqlalchemy import select, true

    from relay.db.models import Event
    from relay.ops import metrics

    say = chat(language)
    _, _, reply, _ = say(NOBODY_CAME[language])
    assert language != "en" or "noted that you could not be reached" in reply
    say(NOBODY_CAME[language])
    with sf() as session:  # said twice, noted once
        assert session.scalars(select(Event.kind).where(Event.kind == metrics.DISPUTED)).all() == [metrics.DISPUTED]
        assert metrics.totals(session, true())["disputed"] == 1


@pytest.mark.parametrize("text", ["why was my order cancelled?", "order cancel kyun hua", "enduku cancel ayyindi"])
def test_asking_about_a_cancellation_cancels_nothing(chat, text):
    conv, asked, _, _ = chat()(text)
    assert asked != "confirm_rto" and conv.workflow == "reattempt"


@pytest.mark.parametrize("text", ["I didn't get my order yet", "parcel not received", "mujhe parcel abhi tak nahi mila"])
def test_a_parcel_that_has_not_arrived_is_no_return(chat, text):
    conv, asked, _, _ = chat()(text)
    assert asked == "when" and conv.workflow == "reattempt"


@pytest.mark.parametrize("text", ["परत पाठवा", "parat pathva", "પાછું મોકલો"])
def test_send_it_back_is_not_send_it_again(chat, text):
    assert chat("mr" if "પ" not in text else "gu")(text)[1] == "confirm_rto"
