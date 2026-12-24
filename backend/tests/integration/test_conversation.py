"""Conversation policy scenarios from acceptance.csv that belong to the
re-attempt slice (en/hinglish/hi/ta variants where wording matters)."""

from __future__ import annotations

from datetime import datetime

import pytest
from sqlalchemy import select

from relay.core.clock import IST
from relay.db.models import Action, Conversation
from tests.support.factories import say, seed_ndr, start


def _actions(sf, kind="reattempt"):
    with sf() as session:
        return session.scalars(select(Action).where(Action.kind == kind)).all()


@pytest.mark.parametrize(
    ("language", "date_only", "expect_ask_slot"),
    [
        ("en", "tomorrow", "Which slot works"),
        ("hi", "kal", "Kaunsa slot"),
        ("hi", "कल", "कौन-सा समय"),
        ("ta", "நாளை", "எந்த நேரம்"),
    ],
)
def test_date_only_asks_for_slot_without_writing(client, fake, tenant_key, sf, language, date_only, expect_ask_slot):
    ndr = seed_ndr(fake, tenant_key, language=language)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [reply] = say(client, conv_id, date_only)
    assert expect_ask_slot in reply
    assert _actions(sf) == [] and fake.bookings(tenant_key) == []


@pytest.mark.parametrize("text", ["evening", "shaam ko", "शाम", "மாலை"])
def test_slot_only_asks_for_date(client, fake, tenant_key, sf, text):
    ndr = seed_ndr(fake, tenant_key)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [reply] = say(client, conv_id, text)
    assert "Mon, 11 Jan" in reply or "सोमवार, 11 जनवरी" in reply or "திங்கள், 11 ஜனவரி" in reply
    assert _actions(sf) == []


@pytest.mark.parametrize(
    ("text", "expect"),
    [
        ("sunday evening", "Sunday"),
        ("ravivar shaam", "Sunday ko delivery nahi"),
        ("रविवार शाम", "रविवार को डिलीवरी नहीं"),
        ("ஞாயிறு மாலை", "ஞாயிற்றுக்கிழமை டெலிவரி இல்லை"),
    ],
)
def test_sunday_is_refused_with_eligible_options(client, fake, tenant_key, sf, text, expect):
    ndr = seed_ndr(fake, tenant_key)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [reply] = say(client, conv_id, text)
    assert expect in reply and "11" in reply
    assert _actions(sf) == []


@pytest.mark.parametrize("text", ["in 4 days, morning", "4 din baad subah", "next week morning"])
def test_beyond_three_days_is_refused(client, fake, tenant_key, sf, text):
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [reply] = say(client, conv_id, text)
    assert "up to" in reply or "sirf" in reply
    assert _actions(sf) == []


def test_today_plus_three_eligible_day_is_accepted_after_confirmation(client, fake, tenant_key, sf):
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [proposal] = say(client, conv_id, "monday 11 jan, afternoon")  # Friday + 3 = Monday
    assert "Mon, 11 Jan, afternoon" in proposal
    assert _actions(sf) == []
    say(client, conv_id, "yes")
    [booking] = fake.bookings(tenant_key)
    assert (booking["date"], booking["slot"]) == ("2027-01-11", "afternoon")


def test_change_of_slot_needs_a_fresh_confirmation(client, fake, tenant_key, sf):
    ndr = seed_ndr(fake, tenant_key, language="hi")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [first] = say(client, conv_id, "kal shaam")
    assert "shaam" in first
    [second] = say(client, conv_id, "nahi, shaam nahi subah")
    assert "subah" in second and "HAAN" in second
    assert _actions(sf) == []
    say(client, conv_id, "haan")
    [action] = _actions(sf)
    assert action.payload["slot"] == "morning" and action.proposal_version == 2
    assert fake.bookings(tenant_key)[0]["slot"] == "morning"


def test_yes_with_a_changed_field_is_not_a_confirmation(client, fake, tenant_key, sf):
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "tomorrow evening")
    [reply] = say(client, conv_id, "yes but make it morning")
    assert "morning" in reply and "confirm" in reply.lower()
    assert _actions(sf) == []


def test_no_to_proposal_books_nothing_and_no_rto(client, fake, tenant_key, sf):
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "tomorrow morning")
    [reply] = say(client, conv_id, "no")
    assert "nothing has been booked" in reply
    assert _actions(sf) == [] and fake.bookings(tenant_key) == []
    assert fake.writes("/rto") == []


def test_ist_midnight_rollover_revalidates_before_commit(client, fake, tenant_key, sf, clock):
    clock.set(datetime(2027, 1, 8, 14, 30, tzinfo=IST))  # Friday afternoon
    ndr = seed_ndr(fake, tenant_key, language="hi")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [proposal] = say(client, conv_id, "aaj shaam")
    assert "Fri, 8 Jan (aaj)" in proposal
    clock.set(datetime(2027, 1, 9, 0, 2, tzinfo=IST))  # customer answers after IST midnight
    [reply] = say(client, conv_id, "haan")
    assert "nikal chuki" in reply
    assert _actions(sf) == [] and fake.bookings(tenant_key) == []


def test_today_is_not_offered_once_its_slots_are_over(client, fake, tenant_key, sf, clock):
    clock.set(datetime(2027, 1, 8, 21, 10, tzinfo=IST))  # Friday 21:10
    ndr = seed_ndr(fake, tenant_key, language="hi")
    conv_id, [opener] = start(client, tenant_key, ndr["awb"])
    assert "aaj" not in opener.lower().split("(")[-1] and "Sat, 9 Jan (kal)" in opener
    [reply] = say(client, conv_id, "aaj shaam")
    assert reply.startswith("Aaj ke delivery slot khatam")
    assert "Fri, 8 Jan" not in reply
    assert _actions(sf) == []


def test_slot_that_already_started_today_is_refused_and_day_kept(client, fake, tenant_key, sf, clock):
    # REF is Friday 10:30: morning has started, afternoon and evening are still open
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [reply] = say(client, conv_id, "today morning")
    assert reply == "Today's morning slot is no longer available. Today you can still choose: afternoon, evening. Or pick another day."
    [proposal] = say(client, conv_id, "evening")
    assert "Fri, 8 Jan (today), evening" in proposal
    assert _actions(sf) == []


def test_slot_starting_while_customer_thinks_is_revalidated(client, fake, tenant_key, sf, clock):
    clock.set(datetime(2027, 1, 8, 10, 50, tzinfo=IST))
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [proposal] = say(client, conv_id, "today afternoon")
    assert "Fri, 8 Jan (today), afternoon" in proposal
    clock.set(datetime(2027, 1, 8, 11, 20, tzinfo=IST))  # less than an hour before 12:00
    [reply] = say(client, conv_id, "yes")
    assert reply == "Today's afternoon delivery is closed. Shall we deliver on Fri, 8 Jan (today), evening?"
    assert _actions(sf) == [] and fake.bookings(tenant_key) == []


def test_kal_just_after_midnight_is_clarified(client, fake, tenant_key, sf, clock):
    clock.set(datetime(2027, 1, 8, 0, 20, tzinfo=IST))  # Friday 00:20: kal = Fri or Sat?
    ndr = seed_ndr(fake, tenant_key, language="hi")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [reply] = say(client, conv_id, "kal subah")
    assert reply == "Confirm kar dijiye: aapka matlab Fri, 8 Jan (aaj) hai ya Sat, 9 Jan (kal)?"
    assert _actions(sf) == []


def test_kal_after_midnight_never_offers_sunday(client, fake, tenant_key, sf, clock):
    # Regression: at Saturday 00:20 the clarification used to offer Sunday.
    clock.set(datetime(2027, 1, 9, 0, 20, tzinfo=IST))
    ndr = seed_ndr(fake, tenant_key, language="hi")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [reply] = say(client, conv_id, "kal subah")
    assert "Sun" not in reply
    assert "Sat, 9 Jan (aaj), subah" in reply and "HAAN" in reply  # only bookable reading, still needs a yes
    assert _actions(sf) == []


def test_language_switch_follows_the_customer(client, fake, tenant_key):
    ndr = seed_ndr(fake, tenant_key, language="hi")
    conv_id, opener = start(client, tenant_key, ndr["awb"])
    assert "Namaste" in opener[0]
    [reply] = say(client, conv_id, "कल सुबह")
    assert "कृपया पुष्टि करें" in reply and "शनिवार, 9 जनवरी (कल), सुबह" in reply
    [reply] = say(client, conv_id, "change to evening please")
    assert reply.startswith("Please confirm") and "evening" in reply


def test_stop_while_confirmation_pending_suppresses_and_opts_out(client, fake, tenant_key, sf):
    ndr = seed_ndr(fake, tenant_key, language="hi")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "kal subah")
    assert say(client, conv_id, "STOP") == []  # strict brief: silence
    assert fake.opt_outs(tenant_key) == [ndr["awb"]]
    assert fake.bookings(tenant_key) == []
    assert say(client, conv_id, "haan") == []  # later messages never answered, never booked
    assert fake.bookings(tenant_key) == []
    assert len(fake.writes("/opt-out")) == 1
    with sf() as session:
        assert session.get(Conversation, conv_id).state == "opted_out"


def test_human_takeover_silences_the_bot_and_persists(client, fake, tenant_key, sf, ops_headers):
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "tomorrow morning")
    r = client.post(f"/api/ops/conversations/{conv_id}/takeover", json={"agent": "desk-7"}, headers=ops_headers)
    assert r.status_code == 200
    assert say(client, conv_id, "yes") == []
    assert _actions(sf) == []
    detail = client.get(f"/api/ops/conversations/{conv_id}", headers=ops_headers).json()
    assert detail["human_takeover"] is True
    assert "conversation.takeover" in [e["kind"] for e in detail["timeline"]]


def test_post_booking_change_goes_to_the_desk_not_a_second_booking(client, fake, tenant_key, sf):
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "tomorrow morning")
    say(client, conv_id, "yes")
    [reply] = say(client, conv_id, "actually make it evening")
    assert "asked our delivery team" in reply
    assert len(fake.bookings(tenant_key)) == 1
    with sf() as session:
        assert session.get(Conversation, conv_id).state == "escalated"


def test_three_unclear_replies_hand_off(client, fake, tenant_key, sf):
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "what?")
    say(client, conv_id, "hmm")
    [reply] = say(client, conv_id, "???")
    assert "passed this to our delivery team" in reply


def test_unknown_reasons_go_to_the_desk(client, fake, tenant_key, sf):
    ndr = seed_ndr(fake, tenant_key, reason="UNKNOWN_REASON", language="en")
    conv_id, opener = start(client, tenant_key, ndr["awb"])
    assert "delivery team will help" in opener[0]
    [reply] = say(client, conv_id, "tomorrow morning")
    assert reply == "Our delivery team has your message and will reply here."
    assert fake.bookings(tenant_key) == []


def test_dont_cancel_my_order_asks_for_a_day_and_returns_nothing(client, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    [reply] = say(client, cid, "please don't cancel my order")
    assert "day" in reply and "slot" in reply and "Sorry" not in reply
    say(client, cid, "tomorrow")
    [reply] = say(client, cid, "don't cancel it")
    assert "Which slot" in reply  # the day is kept
    assert fake.writes("/rto") == [] and fake.writes("/reattempt") == []


def test_any_time_gets_the_earliest_open_slot_and_still_needs_a_yes(client, fake, tenant_key, clock):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    [reply] = say(client, cid, "any time is fine")
    assert "Which day" in reply
    clock.set(datetime(2027, 1, 8, 12, 30, tzinfo=IST))  # the morning and afternoon slots have started
    [reply] = say(client, cid, "today")
    assert "Fri, 8 Jan (today), evening" in reply and "YES" in reply
    assert fake.writes("/reattempt") == []
    say(client, cid, "yes")
    [write] = fake.writes("/reattempt")
    assert (write.payload["date"], write.payload["slot"]) == ("2027-01-08", "evening")


@pytest.mark.parametrize(
    "text",
    ["book it for yesterday night", "book it for yesterday", "yes, at night", "ok after 9 pm", "haan 8 baje", "हाँ रात को", "சரி, இரவு"],
)
def test_a_yes_to_another_time_does_not_confirm_the_proposal(client, fake, tenant_key, sf, text):
    """Found by the conversation fuzzer: "book it for yesterday night" booked the open Monday proposal."""
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "monday evening")
    [reply] = say(client, cid, text)
    say(client, cid, "ok")  # answers the new question, not the old proposal
    assert fake.writes("/reattempt") == [] and _actions(sf) == []
    assert reply


@pytest.mark.parametrize(
    "text",
    ["yes, tomorrow morning", "haan kal subah", "tomorrow is fine", "हाँ, कल सुबह", "ஆம், நாளை காலை", "yes, tomorrow morning is fine"],
)
def test_a_yes_that_repeats_the_proposal_confirms_it(client, fake, tenant_key, text):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "tomorrow morning")
    say(client, cid, text)
    [write] = fake.writes("/reattempt")
    assert (write.payload["date"], write.payload["slot"]) == ("2027-01-09", "morning")


def test_the_same_message_twice_is_not_a_confirmation(client, fake, tenant_key):
    """A double tap or a network resend must not confirm a proposal the customer has not seen."""
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    [first] = say(client, cid, "ok tomorrow morning")
    [second] = say(client, cid, "Ok, tomorrow morning")
    assert "Please confirm" in first and "Should I book" in second  # asked again, in other words
    assert all("Sat, 9 Jan (tomorrow), morning" in asked for asked in (first, second))
    assert fake.writes("/reattempt") == []


def test_a_yes_before_any_proposal_asks_for_the_day(client, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    [reply] = say(client, cid, "yes please")
    assert "day" in reply and "slot" in reply and "Sorry" not in reply
    say(client, cid, "monday")
    [reply] = say(client, cid, "ok")
    assert "Which slot" in reply


def test_a_night_request_does_not_fall_back_to_an_earlier_slot(client, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "morning")
    [reply] = say(client, cid, "tomorrow night")
    assert "only in the morning, afternoon or evening" in reply
    [reply] = say(client, cid, "evening then")
    assert "Sat, 9 Jan (tomorrow), evening" in reply


@pytest.mark.parametrize(
    "preferred,language",
    [("en", "en"), ("hi", "hinglish"), ("hinglish", "hinglish"), ("ta-IN", "ta"), ("TA", "ta"), ("fr", "en"), (None, "en"), ("", "en"),
     ("bn-IN", "bn"), ("te", "te"), ("or", "or"), ("od-IN", "or"), ("ur", "ur"), ("ne", "en")],
)
def test_opening_language_follows_the_tms_preference(preferred, language):
    from relay.conversation.engine import opening_language

    assert opening_language(preferred) == language


def test_an_unsupported_language_gets_a_notice_and_goes_to_a_person(client, fake, tenant_key, sf):
    from relay.conversation.templates import unsupported_notice

    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "tomorrow morning")  # a proposal is open
    assert say(client, cid, "हुन्छ, भोलि बिहान पठाउनुहोस्") == [unsupported_notice("ne")]  # Nepali: yes, send it tomorrow morning
    assert say(client, cid, "हुन्छ") == [unsupported_notice("ne")]
    assert fake.writes("/reattempt") == []
    with sf() as db:
        conv = db.get(Conversation, cid)
        assert (conv.state, conv.escalation_reason) == ("escalated", "unsupported_language_ne")
        assert conv.proposal_date is None  # never confirmed in a language we cannot read


def test_stop_in_telugu_opts_out_even_mid_conversation(client, fake, tenant_key, sf):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "tomorrow morning")
    assert say(client, cid, "దయచేసి మెసేజ్ చేయవద్దు") == []
    with sf() as db:
        assert db.get(Conversation, cid).opted_out
    assert fake.opt_outs(tenant_key)


def test_thanks_in_another_language_after_a_booking(client, fake, tenant_key, sf):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "tomorrow morning")
    say(client, cid, "yes")
    [reply] = say(client, cid, "धन्यवाद छ")  # Nepali
    assert reply == "You're welcome."
    with sf() as db:
        assert db.get(Conversation, cid).state == "resolved"


def test_the_reply_follows_the_customer_into_a_new_language(client, fake, tenant_key, sf):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    [ask] = say(client, cid, "రేపు రండి")  # Telugu: come tomorrow
    assert "ఉదయం" in ask
    [proposal] = say(client, cid, "শনিবার সকালে")  # Bengali: Saturday morning
    assert "শনিবার, 9 জানুয়ারি" in proposal
    [booked] = say(client, cid, "yes")  # a word every language uses does not switch it
    assert "শনিবার, 9 জানুয়ারি" in booked
    [write] = fake.writes("/reattempt")
    assert (write.payload["date"], write.payload["slot"]) == ("2027-01-09", "morning")


def test_roman_letters_keep_the_language_of_the_conversation(client, fake, tenant_key):
    """Most people type their language in Roman letters; the reply stays in its script."""
    cid, opener = start(client, tenant_key, seed_ndr(fake, tenant_key, language="te")["awb"])
    assert "నమస్కారం" in opener[0]
    [proposal] = say(client, cid, "repu udayam pampandi")
    assert "శనివారం, 9 జనవరి" in proposal and "ఉదయం" in proposal


def test_chit_chat_during_address_collection_never_enters_the_address(client, fake, tenant_key):
    """Found by the conversation fuzzer: payment and timing talk sent while
    Relay asked for the address was echoed back as part of it."""
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE", language="en")["awb"])
    say(client, cid, "12 tareekh ko subah bhejna, ghar pe cash nahi, online pay kar dunga, link bhej do")
    say(client, cid, "send me the OTP for the payment")
    [confirm] = say(client, cid, "Flat 12B, Test Lane 4, near Green Park Metro, 560034")
    assert "Flat 12B, Test Lane 4" in confirm
    for junk in ("tareekh", "cash", "OTP", "link bhej"):
        assert junk not in confirm
    say(client, cid, "yes")
    [write] = fake.writes("/address")
    assert write.payload["line1"] == "Flat 12B, Test Lane 4"


@pytest.mark.parametrize(
    "language,aside",
    [
        ("en", "yes, where can I get good biryani near me"),
        ("hinglish", "haan, yahan achhi biryani kahan milegi"),
        ("mr", "अरे हो, माझ्या जवळपास चांगली बिर्याणी कुठे मिळेल"),
        ("ta", "ஆமா, இங்க நல்ல பிரியாணி எங்க கிடைக்கும்"),
    ],
)
def test_a_yes_before_an_unrelated_question_books_nothing(client, fake, tenant_key, language, aside):
    """Found by the conversation fuzzer: "oh yes, ..." and a question about
    something else confirmed the open proposal."""
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language=language)["awb"])
    say(client, cid, "tomorrow evening")
    assert say(client, cid, aside)
    assert not fake.writes("/reattempt")


def test_ruling_out_the_proposed_day_asks_for_another(client, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "saturday morning")
    assert say(client, cid, "not saturday, but evening is better")
    say(client, cid, "yes")  # nothing is on the table any more
    assert not fake.writes("/reattempt")
    [proposal] = say(client, cid, "monday")
    assert "Mon, 11 Jan, evening" in proposal


def test_any_day_except_the_proposed_one_is_not_a_yes(client, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "saturday morning")
    say(client, cid, "any day except saturday is fine")
    assert not fake.writes("/reattempt")


def test_a_ruled_out_slot_is_not_offered_later(client, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "any time except the morning")
    [proposal] = say(client, cid, "tomorrow")
    assert "afternoon" in proposal and "morning" not in proposal


def test_yes_at_night_does_not_confirm_a_return(client, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "please cancel and return the order")
    say(client, cid, "yes, at night")
    assert not fake.writes("/rto")
