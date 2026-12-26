"""A booked delivery does not end the conversation: what customers write next."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from relay.conversation.intents import intent
from relay.conversation.nlu import parse
from relay.core.clock import ist_now
from relay.db.models import Action, Conversation, Event
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import expect_deferred, say, seed_ndr, start

YES = {"en": "yes", "hinglish": "haan", "hi": "हाँ", "ta": "ஆம்"}
DAY = {"en": "tomorrow evening", "hinglish": "kal shaam ko", "hi": "कल शाम को", "ta": "நாளைக்கு சாயந்திரம்"}


@pytest.fixture
def booked(client, fake, tenant_key, sf):
    """A chat whose delivery has just been booked; returns what follows."""

    def begin(language="en"):
        ndr = seed_ndr(fake, tenant_key, language=language)
        cid, _ = start(client, tenant_key, ndr["awb"])
        say(client, cid, DAY[language])
        say(client, cid, YES[language])

        def then(*texts):
            for text in texts:
                replies = say(client, cid, text)
            assert len(fake.bookings(tenant_key, ndr["awb"])) == 1  # never a second one
            with sf() as session:
                conv = session.get(Conversation, cid)
                writes = session.scalars(select(Action.kind).where(Action.conversation_id == cid)).all()
                return conv.state, conv.escalation_reason, writes, replies[-1]

        assert then("ok")[0] == "resolved"
        return then

    return begin


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("en", "Actually, can I talk to someone about this?"),
        ("en", "I need help"),
        ("en", "give me your number"),
        ("hinglish", "mujhe madad chahiye"),
        ("hinglish", "kisi se baat karni hai"),
        ("hi", "मदद चाहिए"),
        ("ta", "எனக்கு உதவி வேண்டும்"),
    ],
)
def test_a_person_is_one_message_away(booked, language, text):
    state, reason, writes, _ = booked(language)(text)
    assert (state, reason, writes) == ("escalated", "requested_agent", ["reattempt"])


@pytest.mark.parametrize(
    "text",
    [
        "can I change the time?",
        "make it Saturday morning", "wrong date", "no", "not tomorrow", "can you come at night instead?",
        "can you come earlier", "please come a bit late", "what if I am not there", "I'm out of station from tomorrow",
    ],
)
def test_another_time_goes_to_the_team_and_books_nothing_again(booked, text):
    state, reason, writes, said = booked()(text)
    assert (state, reason, writes) == ("escalated", "change_after_booking", ["reattempt"])
    assert "asked our delivery team" in said


@pytest.mark.parametrize("text", ["thanks", "ok thank you so much", "great 👍", "yes tomorrow evening", "tomorrow evening is fine", "when will it come?"])
def test_a_friendly_answer_needs_nobody(booked, text):
    state, reason, writes, said = booked()(text)
    assert (state, reason, writes) == ("resolved", None, ["reattempt"])
    assert "booked for" in said


def test_thanks_never_becomes_a_case(booked):
    assert booked()("thanks", "thank you", "ok", "thanks 🙏")[0] == "resolved"


def test_a_thank_you_is_answered_with_one(booked):
    state, reason, _, said = booked()("thanks a lot bro")
    assert (state, reason) == ("resolved", None)
    assert said.startswith("You're welcome.") and "booked for" in said


@pytest.mark.parametrize("text", ["leave it with security", "call me before coming", "my brother will take it", "ring the bell twice", "I don't have change"])
def test_a_note_for_the_delivery_person_is_kept_with_the_order(booked, sf, text):
    state, reason, writes, said = booked()(text)
    assert (state, reason, writes) == ("resolved", None, ["reattempt"])
    assert said == "Noted. Our delivery team can see this with your order."
    with sf() as session:
        notes = session.scalars(select(Event.detail).where(Event.kind == "customer.note")).all()
    assert len(notes) == 1 and set(notes[0]) == {"message"}  # points at the message, holds none of its words


@pytest.mark.parametrize("text", ["is it fragile", "will I get a bill", "does the box have a warranty card?"])
def test_a_question_nobody_answered_is_not_passed_over(booked, text):
    chat = booked()
    state, reason, writes, said = chat(text)
    assert (state, reason, writes) == ("resolved", None, ["reattempt"])
    assert said.startswith("I can't answer that here, but our delivery team can.") and "booked for" in said


def test_a_question_the_booking_does_not_answer_reaches_the_team(booked):
    assert booked()("is it fragile", "what about the warranty")[:2] == ("escalated", "wrote_again")
    assert booked()("who will bring it?", "what is the name of the rider?")[:2] == ("escalated", "asked_again")


def test_a_refund_is_never_promised_after_a_booking(booked):
    state, _, writes, said = booked()("I want a refund")
    assert state == "resolved" and writes == ["reattempt"] and "can't offer refunds" in said


def test_a_person_is_still_due_when_the_tms_confirms_later(make_app, settings, fake, transport, tenant_key, sf, clock, new_engine):
    """The customer asks for a person while the booking is still unconfirmed."""
    client = TestClient(make_app(settings, eval_write_deadline_s=0))
    ndr = seed_ndr(fake, tenant_key)
    cid, _ = start(client, tenant_key, ndr["awb"])
    say(client, cid, "tomorrow evening")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_500))
    expect_deferred(client, cid, "yes")
    transport.add(FaultRule("GET", ndr["awb"], Fault.ERROR_500_BEFORE, times=1_000))  # nor can it be looked up yet
    assert "still confirming" in client.app.state.engine.handle_customer_message(cid, "when is it?")[-1]
    assert "passed this to our delivery team" in client.app.state.engine.handle_customer_message(cid, "let me talk to someone")[-1]
    transport.rules.clear()
    worker = new_engine()
    for _ in range(4):
        clock.advance(seconds=30)
        worker.runner.run_due()
    with sf() as session:
        conv = session.get(Conversation, cid)
        assert (conv.state, conv.escalation_reason) == ("escalated", "requested_agent")
        assert session.scalar(select(Action.status).where(Action.conversation_id == cid)) == "verified"
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1


HELP = {
    "as": "মোক সহায় লাগে", "bn": "আমার সাহায্য দরকার", "gu": "મને મદદ જોઈએ છે", "kn": "ನನಗೆ ಸಹಾಯ ಬೇಕು", "ml": "എനിക്ക് സഹായം വേണം",
    "mr": "मला मदत हवी आहे", "or": "ମୋତେ ସାହାଯ୍ୟ ଦରକାର", "pa": "ਮੈਨੂੰ ਮਦਦ ਚਾਹੀਦੀ ਹੈ", "te": "నాకు సహాయం కావాలి", "ur": "مجھے مدد چاہیے",
}  # fmt: skip
THANKS = {
    "as": "ধন্যবাদ", "bn": "ধন্যবাদ", "gu": "આભાર", "kn": "ಧನ್ಯವಾದಗಳು", "ml": "നന്ദി", "mr": "धन्यवाद", "or": "ଧନ୍ୟବାଦ", "pa": "ਧੰਨਵਾਦ",
    "te": "ధన్యవాదాలు", "ur": "شکریہ",
}  # fmt: skip


@pytest.mark.parametrize("code", HELP)
def test_help_and_thanks_in_every_language(clock, code):
    now = ist_now(clock)
    assert intent(parse(HELP[code], now, code)) == "handoff"
    thanks = parse(THANKS[code], now, code)
    assert intent(thanks) is None and thanks.message.has("thanks") and not thanks.no


@pytest.mark.parametrize("text", ["thanks for your help", "I need help to change my address", "help me pay online", "yes please help"])
def test_help_with_something_relay_can_do_is_not_handed_over(clock, text):
    assert intent(parse(text, ist_now(clock), "en")) != "handoff"
