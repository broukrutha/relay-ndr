"""Chats read from the first message to the last, as a customer lives them."""

from datetime import datetime

import pytest
from sqlalchemy import select

from relay.conversation.choices import choices
from relay.conversation.engine import last_said
from relay.core.clock import IST, ist_now
from relay.db.models import Action, Conversation, Event, Message
from tests.support.factories import seed_ndr

ONE_O_CLOCK = datetime(2026, 12, 23, 13, 1, tzinfo=IST)  # a Wednesday


@pytest.fixture
def chat(engine, fake, tenant_key, sf, clock):
    def open_chat(reason="CUSTOMER_NOT_REACHABLE", language="en"):
        clock.set(ONE_O_CLOCK)
        ndr = seed_ndr(fake, tenant_key, reason=reason, language=language, items=[{"sku": "T-1", "name": "Test Kurta", "qty": 1}])
        cid, _ = engine.start_conversation(tenant_key, ndr["awb"], channel="chat")
        with sf.begin() as session:
            session.get(Conversation, cid).language = language

        def say(*texts):
            for text in texts:
                replies = engine.handle_customer_message(cid, text)
            with sf() as session:
                conv = session.get(Conversation, cid)
                return conv, last_said(session, cid) if replies else None, " ".join(replies)

        say.id = cid
        say.taps = lambda: _taps(cid)
        return say

    def _taps(cid):
        with sf() as session:
            return [c["label"] for c in choices(session.get(Conversation, cid), last_said(session, cid), ist_now(clock))]

    return open_chat


@pytest.fixture
def kinds(sf):
    def of(cid):
        with sf() as session:
            return session.scalars(select(Event.kind).where(Event.conversation_id == cid).order_by(Event.id)).all()

    return of


# -- complaints -----------------------------------------------------------------
@pytest.mark.parametrize("first", ["your delivery boy was very rude", "delivery boy ne badtameezi ki", "he asked for extra money"])
def test_a_complaint_gets_an_apology_and_a_person(chat, first):
    conv, _, reply = chat()(first)
    assert (conv.state, conv.escalation_reason) == ("escalated", "complaint")
    assert "sorry" in reply or "maafi" in reply


def test_a_second_word_on_the_missed_attempt_does_not_end_the_chat(chat, fake, tenant_key, kinds):
    say = chat()
    assert "could not be reached" in say("nobody called me")[2]
    conv, _, reply = say("I was home the whole day")
    assert conv.state != "escalated" and reply.startswith("I'm sorry about that.") and reply.endswith("?")
    assert say("can u send him tmrw after 6", "yes")[1] == "booked"
    assert len(fake.bookings(tenant_key)) == 1 and kinds(say.id).count("attempt.disputed") == 1


def test_the_same_complaint_a_third_time_reaches_a_person(chat):
    conv, _, _ = chat()("nobody called me", "nobody came", "but nobody came!")
    assert (conv.state, conv.escalation_reason) == ("escalated", "asked_again")


# -- after Relay gave up ----------------------------------------------------------
GIVE_UP = ("qwe rty", "zxc vbn", "asd fgh")


def test_a_day_after_relay_gave_up_is_still_booked(chat, fake, tenant_key, kinds):
    say = chat()
    conv, _, _ = say(*GIVE_UP)
    assert (conv.state, conv.escalation_reason) == ("escalated", "not_understood")
    conv, asked, _ = say("tomorrow evening")
    assert asked == "propose" and conv.escalation_reason is None and "conversation.taken_back" in kinds(say.id)
    assert say("yes")[1] == "booked" and len(fake.bookings(tenant_key)) == 1


def test_relay_comes_back_for_something_it_can_do(chat):
    say = chat()
    say(*GIVE_UP)
    for text in ("yes", "ok", "what is this"):
        conv, asked, _ = say(text)
        assert conv.state == "escalated" and asked in ("with_team_day", "when")
        assert say.taps()[0].startswith("Wed")  # a tap on a day books it
    assert say("hello")[1] == "with_team"
    conv, asked, _ = say("I want my delivery")
    assert conv.state == "collecting" and conv.escalation_reason is None and asked == "when"


def test_a_chat_a_person_has_stays_with_that_person(chat, engine, sf):
    taken, answered, asked_for, complained = chat(), chat(), chat(), chat()
    taken(*GIVE_UP)
    engine.set_takeover(taken.id, "asha", True)
    answered(*GIVE_UP)
    with sf.begin() as session:
        session.add(Message(conversation_id=answered.id, actor="agent", text="One moment, I am checking.", created_at=engine.clock.now()))
    asked_for("let me talk to a person")
    complained("your delivery boy was very rude")
    for say in (taken, answered):
        assert say("tomorrow evening")[1] is None and say.taps() == []
    for say in (asked_for, complained):  # nobody has the chat yet, and Relay can book this
        assert say("tomorrow evening")[1] == "propose"
    with sf() as session:
        assert session.scalar(select(Action.id)) is None


# -- the address -------------------------------------------------------------------
def test_an_office_address_that_was_only_an_idea(chat, fake, tenant_key):
    say = chat()
    assert say("Can you deliver to my office instead")[0].workflow == "address"
    assert say("its in Baner")[1] in ("address", "house")
    conv, asked, _ = say("tomorrow afternoon at home then")
    assert (conv.workflow, asked) == ("reattempt", "propose")
    assert say("yes")[1] == "booked" and fake.bookings(tenant_key)[0]["slot"] == "afternoon"


def test_a_wrong_address_is_corrected_before_a_day_is_booked(chat):
    conv, asked, _ = chat("ADDRESS_ISSUE")("tomorrow evening")
    assert (conv.workflow, asked) == ("address", "address")


@pytest.mark.parametrize(
    ("language", "moment"), [("en", "one minute"), ("hinglish", "ek minute ruko"), ("hi", "एक मिनट रुकिए"), ("ta", "ஒரு நிமிஷம்"), ("te", "ఒక్క నిమిషం")]
)
def test_a_customer_who_asks_for_a_moment_keeps_their_chat(chat, fake, tenant_key, language, moment):
    say = chat(language=language)
    for _ in range(4):
        conv, _, reply = say(moment)
        assert conv.state != "escalated" and reply
    say("tomorrow evening", "yes")
    assert len(fake.bookings(tenant_key)) == 1


def test_the_address_question_does_not_repeat_for_ever(chat):
    say = chat("ADDRESS_ISSUE")
    for text in ("wrong address", "one minute", "ok wait"):
        assert say(text)[0].state == "collecting"
    conv, _, _ = say("sure")
    assert (conv.state, conv.escalation_reason) == ("escalated", "not_understood")


def test_each_piece_of_an_address_gives_the_customer_more_time(chat):
    say = chat("ADDRESS_ISSUE")
    say("wrong address", "one minute", "flat 402, green residency", "one minute", "ok wait", "near city mall")
    conv, asked, reply = say("411014")
    assert asked == "confirm_address" and "wrong" not in reply and "minute" not in reply
    assert "flat 402, green residency, city mall" in reply


# -- a change that cannot be undone needs a yes ----------------------------------------
@pytest.mark.parametrize(
    ("reason", "ask", "again", "question"),
    [
        ("CUSTOMER_REFUSED", "I don't want it", "return it", "confirm_rto"),
        ("CUSTOMER_REFUSED", "wrong order", "send it back", "confirm_rto"),
        ("COD_NOT_READY", "I will pay online", "send link", "confirm_prepaid"),
    ],
)
def test_saying_it_twice_is_not_a_yes(chat, sf, reason, ask, again, question):
    say = chat(reason)
    say(ask)
    conv, asked, reply = say(again)
    assert asked == question and "Reply YES to confirm" in reply and say.taps() == ["Yes", "No"]
    with sf() as session:
        assert session.scalar(select(Action.id).where(Action.conversation_id == say.id)) is None
    assert say("yes")[0].state == "resolved"


def test_paying_the_courier_by_card_is_not_paying_online(chat):
    _, asked, reply = chat("COD_NOT_READY")("can i pay by card to the delivery boy")
    assert reply.startswith("I can't answer that here") and asked != "confirm_prepaid"


# -- after a finished return, payment or address case -------------------------------------
def test_a_finished_return_still_answers(chat):
    say = chat("CUSTOMER_REFUSED")
    done = say("return it", "yes")[2]
    assert say("yes")[2] == done and say("ok")[2] == done
    assert say("thank you")[1] == "welcome"
    conv, _, reply = say("when will i get my money back")  # no question mark
    assert (conv.state, conv.escalation_reason) == ("escalated", "wrote_again") and reply


def test_a_question_mark_alone_repeats_the_question(chat):
    conv, asked, reply = chat()("?")
    assert conv.state == "opened" and asked in ("ask_both", "when") and "can't answer" not in reply


# -- the reason they missed it, and what they are unhappy about -------------------------------
def test_an_excuse_is_accepted_as_often_as_it_is_given(chat):
    say = chat()
    replies = []
    for text in ("I was in a meeting", "my phone was on silent", "I was not home"):
        conv, asked, reply = say(text)
        assert reply.startswith("No problem.") and "day" in reply and conv.state == "opened"
        replies.append(reply)
    assert all(one != other for one, other in zip(replies, replies[1:], strict=False))  # never word for word the same


def test_an_unhappy_customer_hears_sorry_and_soon_a_person(chat):
    say = chat()
    assert say("this is the third time you are failing")[2].startswith("I'm sorry about that.")
    assert say("so many days late")[2].startswith("I'm sorry about that.")
    assert say("every time the same")[0].state == "escalated"


def test_a_remark_does_not_lose_the_open_question(chat, fake, tenant_key):
    say = chat()
    say("tomorrow evening")
    assert "Thu, 24 Dec (tomorrow), evening" in say("I was in a meeting")[2]
    assert say("yes")[1] == "booked" and len(fake.bookings(tenant_key)) == 1


@pytest.mark.parametrize("text", ["the box was damaged", "I want a replacement", "it was already open so i refused"])
def test_damage_is_for_a_person_and_returns_nothing(chat, sf, text):
    say = chat("CUSTOMER_REFUSED")
    conv, _, reply = say(text)
    assert (conv.state, conv.escalation_reason) == ("escalated", "complaint") and reply.startswith("I'm sorry about that.")
    with sf() as session:
        assert session.scalar(select(Action.id).where(Action.conversation_id == say.id)) is None


def test_the_payment_and_return_questions_do_not_repeat_for_ever(chat):
    for reason in ("CUSTOMER_REFUSED", "COD_NOT_READY"):
        assert chat(reason)("hmm the colour", "blue maybe", "not that sure of it")[0].state == "escalated"


def test_what_is_wrong_with_the_address_is_answered(chat):
    conv, asked, reply = chat("ADDRESS_ISSUE")("what is wrong with my address")
    assert reply.startswith("There was a problem with the address.") and conv.workflow == "address"


def test_there_is_no_landmark_is_not_a_landmark(chat):
    say = chat("ADDRESS_ISSUE")
    say("there is no landmark", "B-14 Sunrise Towers, Kharadi, 411014")
    assert "no landmark" not in say("opposite the petrol pump")[2]


@pytest.mark.parametrize("reason", ["CUSTOMER_REFUSED", "COD_NOT_READY"])
def test_a_problem_after_a_finished_case_reaches_a_person(chat, reason):
    say = chat(reason)
    say("return it" if reason == "CUSTOMER_REFUSED" else "send the payment link", "yes")
    assert say("ok")[0].state == "resolved"
    conv, _, _ = say("link has not come to me")
    assert (conv.state, conv.escalation_reason) == ("escalated", "wrote_again")


# -- the customer's language ----------------------------------------------------------------
@pytest.mark.parametrize(
    ("language", "texts", "script"),
    [
        ("gu", ("hu bahar hato", "kale savare", "haa", "aabhar"), "\u0a80"),
        ("pa", ("main ghar nahi si", "kal shaam", "haan ji", "kinne paise ne"), "\u0a00"),
        ("or", ("mu gharare nathili", "kali sandhyare", "han", "dhanyabad"), "\u0b00"),
        ("bn", ("ami bari chilam na", "kal bikele", "ha", "dhonnobad"), "\u0980"),
        ("te", ("phone silent lo undi", "repu", "evening", "haan"), "\u0c00"),
    ],
)
def test_short_words_shared_with_hindi_keep_the_chat_in_its_language(chat, language, texts, script):
    say = chat(language=language)
    for text in texts:
        conv, _, reply = say(text)
        assert conv.language == language, text
        assert any(ord(script) <= ord(c) < ord(script) + 128 for c in reply), text
    assert conv.state == "resolved"


def test_a_whole_sentence_still_changes_the_language(chat):
    assert chat(language="gu")("mujhe kal subah chahiye")[0].language == "hinglish"
    assert chat(language="te")("please deliver it tomorrow evening")[0].language == "en"
    assert chat(language="ta")("kal aana")[0].language == "hinglish"


# -- "any day" ----------------------------------------------------------------------------------
def test_any_day_offers_the_first_open_one_and_books_only_on_a_yes(chat, fake, tenant_key):
    say = chat()
    conv, _, reply = say("any day in the evening")
    assert conv.state == "awaiting_confirmation" and "Wed, 23 Dec (today), evening" in reply
    assert not fake.bookings(tenant_key)
    assert say("yes")[1] == "booked" and len(fake.bookings(tenant_key)) == 1


def test_any_day_leaves_out_the_days_that_were_ruled_out(chat):
    say = chat()
    say("not today")
    assert "Thu, 24 Dec (tomorrow)" in say("any other day is fine")[2]


def test_an_hour_they_leave_home_is_not_the_hour_they_want(chat):
    say = chat()
    conv, _, reply = say("I leave for work at 9")
    assert reply.startswith("No problem.") and "slot" not in (conv.draft or {})
    assert "evening" in say("after 6 tomorrow")[2]


# -- addresses --------------------------------------------------------------------
def test_a_time_given_too_early_does_not_ask_for_the_whole_address_again(chat, fake, tenant_key):
    fake.unserviceable_pincodes.add("110001")
    say = chat("ADDRESS_ISSUE")
    assert say("Flat 7, Rose Apartments, opposite City Hospital, 110001")[1] == "pin"
    assert say("I'll be home tomorrow evening")[1] == "pin"
    _, said, reply = say("110092")
    assert said == "confirm_address" and "opposite City Hospital" in reply
    assert say("tomorrow evening")[1] == "confirm_address"
    assert say("yes")[1] == "propose"  # and the time they named is offered


def test_a_marathi_address_is_answered_in_marathi(chat):
    conv, _, _ = chat("ADDRESS_ISSUE")("फ्लॅट 7, रोझ अपार्टमेंट, सिटी हॉस्पिटल समोर, 110001")
    assert conv.language == "mr"
