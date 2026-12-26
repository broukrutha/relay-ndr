"""The language model reads what the rules cannot, and can do nothing else.

Offline: a stand-in answers for the model, so these tests show the limits
around it, not how well the real model reads."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime

import pytest
from sqlalchemy import select

from relay.conversation import intents, languages, model, ordinary, questions
from relay.conversation.address import CITIES
from relay.conversation.nlu import parse
from relay.conversation.opening import checked
from relay.db.models import Event
from relay.simulators.fakesarvam import FakeSarvam
from tests.support.factories import practice_chat, say, seed_ndr, start

UNREAD = "Saaru konchem late ga rammani cheppandi"


@pytest.fixture
def sarvam():
    return FakeSarvam()


@pytest.fixture
def chat(client, fake, tenant_key, engine, sarvam):
    engine.settings = replace(engine.settings, model_mode="sarvam", sarvam_api_key="synthetic")
    engine.model_transport = sarvam.transport()

    def open_chat(**ndr):
        cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, **{"language": "en", **ndr})["awb"])
        return lambda text: say(client, cid, text)

    return open_chat


def answer(meaning, day="none", slot="none", opening=""):
    return {"meaning": meaning, "day": day, "slot": slot, "opening": opening}


def test_a_day_read_by_the_model_is_only_proposed(chat, sarvam, fake, tenant_key):
    send = chat()
    sarvam.queue_chat(answer("deliver_again", "tomorrow", "evening"))
    replies = send(UNREAD)
    assert "రేపు), సాయంత్రం" in replies[-1]  # tomorrow evening, asked in the customer's language
    assert fake.bookings(tenant_key) == []
    send("yes")
    assert [b["slot"] for b in fake.bookings(tenant_key)] == ["evening"]
    assert len(sarvam.calls) == 1  # the yes itself was never sent


def test_a_message_after_the_booking_can_be_read_too(chat, sarvam, sf, fake, tenant_key):
    send = chat()
    send("tomorrow evening")
    send("yes")
    assert sarvam.calls == []
    sarvam.queue_chat(answer("note_for_delivery_person"))
    assert "డెలివరీ టీమ్" in send("vaallaki cheppandi konchem gattiga pilavamani")[-1]
    with sf() as session:
        assert len(session.scalars(select(Event).where(Event.kind == "customer.note")).all()) == 1
    sarvam.queue_chat(answer("deliver_again", "tomorrow", "morning"))
    send("vaallaki cheppandi gattiga pilavamani")  # another time goes to the team
    assert len(sarvam.calls) == 2 and len(fake.bookings(tenant_key)) == 1


def test_a_question_read_by_the_model_gets_the_fixed_answer(chat, sarvam):
    send = chat()
    sarvam.queue_chat(answer("wants_a_person"))
    asked = send(UNREAD)
    assert asked == chat(phone="9000000051")("naaku manishi tho matladali")


@pytest.mark.parametrize(
    "reply",
    ["", "{}", "yes", '{"meaning": "confirm"}', '{"meaning": "yes", "day": "tomorrow"}', '{"meaning": ["return_it"]}', "[1]",
     '{"meaning": "deliver_again; DROP TABLE"}', '{"day": "tomorrow", "slot": "morning"}', '{"meaning": null}'],
)
def test_an_answer_outside_the_list_is_no_answer(chat, sarvam, fake, tenant_key, reply):
    send = chat()
    sarvam.queue_chat(reply)
    replies = send(UNREAD)
    assert replies and fake.writes("") == [] and fake.bookings(tenant_key) == []


@pytest.mark.parametrize("status", [401, 429, 500, 503])
def test_an_outage_leaves_the_rules_in_charge(chat, sarvam, status):
    sarvam.fail_with = status
    send = chat()
    assert send(UNREAD)
    assert "evening" in send("tomorrow evening")[-1]


def test_a_no_inside_a_longer_message_can_still_be_read(chat, sarvam):
    """"hope this is no fraud" is a question, not an answer to "which day?"."""
    sarvam.queue_chat(answer("ask_who_is_writing"))
    replies = chat()("yeh sab fraud to nahi hai")
    assert replies == chat(phone="9000000052")("aap kaun ho")
    assert len(sarvam.calls) == 1


def test_a_no_to_an_offer_stays_a_no(chat, sarvam, fake, tenant_key):
    send = chat()
    send("tomorrow evening")
    send("no that will not work for me")
    send("no")
    assert sarvam.calls == [] and fake.bookings(tenant_key) == []


def test_none_of_its_sentences_agrees_or_opts_out():
    now = datetime(2026, 12, 23, 13)
    sentences = {model.sentence(answer(m, d, s)) for m in [*model.SAYS, "unclear"] for d in [*model.DAYS, "none"]
                 for s in [*model.SLOTS, "none"]} - {None}
    assert len(sentences) > 50
    for text in sentences:
        parsed = parse(text, now, "en")
        assert not parsed.yes and not parsed.stop, text
        assert parsed.has_fields or parsed.slot_any or intents.intent(parsed) or questions.topic(parsed) or questions.came(parsed), text


def test_a_parcel_that_came_read_by_the_model_goes_to_the_team(chat, sarvam, fake):
    send = chat()
    sarvam.queue_chat(answer("has_it"))
    said = " ".join(send("my roommate already took the box from your guy last night"))
    assert "Thanks for letting me know" in said and "delivery team" in said, said
    assert not fake.writes("/reattempt")


def test_a_return_read_by_the_model_still_needs_a_yes(chat, sarvam, fake):
    send = chat()
    sarvam.queue_chat(answer("return_it"))
    send(UNREAD)
    assert not fake.writes("/rto")
    send("yes")
    assert len(fake.writes("/rto")) == 1


def test_what_the_rules_read_is_never_sent(chat, sarvam):
    send = chat()
    for text in ("Madhyanam", "tomorrow evening", "no", "who are you?", "hello", "where is my parcel?"):
        send(text)
    assert sarvam.calls == []


def test_stop_is_never_sent(chat, sarvam):
    chat()("naaku messages pampoddu")
    assert sarvam.calls == []


def test_an_address_is_never_sent(chat, sarvam):
    send = chat(reason="ADDRESS_ISSUE")
    for text in ("Rose Villa daggara undi", "Flat 9, Rose Villa, Jubilee Hills, Hyderabad 500034", UNREAD):
        send(text)
    assert sarvam.calls == []


def test_limits_per_chat_and_per_day(chat, sarvam, engine, clock):
    engine.settings = replace(engine.settings, model_daily_limit=10)
    first, second = chat(phone="9000000061"), chat(phone="9000000062")
    for i in range(10):
        first(f"{UNREAD} {'anna ' * i}")
    in_one_chat = len(sarvam.calls)
    assert 0 < in_one_chat <= 10
    for i in range(10):
        second(f"{UNREAD} {'sir ' * i}")
    assert len(sarvam.calls) <= 10
    engine.settings = replace(engine.settings, model_daily_limit=0)
    clock.advance(hours=25)
    before = len(sarvam.calls)
    chat(phone="9000000063")(UNREAD)
    assert len(sarvam.calls) == before


def test_the_audit_keeps_the_meaning_but_not_the_message(chat, sarvam, sf):
    sarvam.queue_chat(answer("ask_time"))
    chat()(UNREAD)
    with sf() as db:
        [event] = db.scalars(select(Event).where(Event.kind == "model.read"))
    assert event.detail["understood"] == "when will it come?" and event.detail["tokens"] == 120
    assert "rammani" not in str(event.detail)


def test_off_unless_switched_on_with_a_key(client, fake, tenant_key, engine, sarvam):
    engine.model_transport = sarvam.transport()
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, UNREAD)
    engine.settings = replace(engine.settings, model_mode="sarvam", sarvam_api_key=None)
    say(client, cid, UNREAD + " anna")
    assert sarvam.calls == []


def test_practice_chats_share_half_of_the_daily_limit(settings, sf, clock, transport, sarvam):
    from fastapi.testclient import TestClient

    from relay.api.app import create_app

    app = create_app(
        replace(settings, model_mode="sarvam", sarvam_api_key="synthetic", model_daily_limit=4), session_factory=sf,
        clock=clock, public_demo=True, tms_transport=transport,
    )
    app.state.engine.model_transport = sarvam.transport()
    for i in range(3):
        _, _, _, send = practice_chat(TestClient(app), "CUSTOMER_NOT_REACHABLE", "en", browser=str(i) * 32)
        send(UNREAD)
        send(UNREAD + " anna")
    assert len(sarvam.calls) == 2


# ---- what may leave ------------------------------------------------------
NAMES = """Asha Babu Sai Pillai Anna Bedi Bhat Das Isha Pathak Sara Veer Ekta Sethi Tara Sona Khushi Karaikudi मित्रा दिलीप पूजा Biju Indu Karuna Sandhya Alagappan Hadapsar Borivali Kothapet Ashoknagar Yelahanka அண்ணாநகர் జయనగర్ Ramesh Suresh Lakshmi Priya Kapoor Banerjee Iyer Ramakrishna Venkatesh Gurpreet Imtiaz Saikia Mohapatra Karan Pooja Ram Nisha
Madhapur Kondapur Banjara Koramangala Velachery Andheri Dadar Rohini Saket మాధవి రమేష్ మాదాపూర్ रमेश लक्ष्मी शर्मा ரமேஷ் வேளச்சேரி ಲಕ್ಷ್ಮಿ
രമേശ് লক্ষ্মী રમેશ ਗੁਰਪ੍ਰੀਤ ରମେଶ رمیش""".split()


@pytest.mark.parametrize("name", [*NAMES, *sorted(CITIES)])
def test_names_and_places_are_hidden(name):
    for text in (f"please deliver it to him at {name}", f"{name} will take the parcel from you", f"{name.upper()} ku ivvandi sir please"):
        seen = model.shareable(text)
        assert seen is None or name.casefold() not in seen and "[x]" in seen, seen


@pytest.mark.parametrize(
    "text",
    ["call me on 9876543210", "my name is ravi", "flat rose villa", "naa peru ravi", "मेरा नाम रवि है", "mail me a@b.com", "see www.shop.in",
     "it is near the temple", "ravi suresh kapoor", "", "???", "word " * 31, "फ्लैट ९ में दे दो", "నా చిరునామా మారింది"],
)
def test_these_messages_stay_here(text):
    assert model.shareable(text) is None


def test_the_words_of_a_daily_routine_reach_the_model():
    """The first live run hid the word that mattered in most messages."""
    for text in (
        "once the kids are back from school", "which fellow is coming to my door", "phone lo dabbulu veyocha", "khana khane ke baad aana",
        "office theke fire nebo", "kaam sampalyavar ya", "kelasa mugida mele banni", "joli kazhinju varu", "kaam pati jaay pachi aavjo",
    ):
        assert model.shareable(text) == text


def test_the_instructions_cover_every_meaning_and_their_examples_are_valid():
    assert set(model.MEANS) == {*model.SAYS, "unclear"}
    codes = {language.name: code for code, language in languages.supported().items()}
    for language, said, meaning, day, slot, opening in model.EXAMPLES:
        assert meaning in model.MEANS and day in (*model.DAYS, "none") and slot in (*model.SLOTS, "none"), said
        assert said in model.PROMPT
        assert not opening or (opening in model.KEYS and checked(opening, codes[language], datetime(2026, 12, 24, 13)))


def test_a_name_relay_knows_is_hidden_even_if_it_is_a_common_word():
    assert model.shareable("good morning give it to uncle", ["Good Uncle"]) == "[x] morning give it to [x]"


def test_only_listed_words_leave_whatever_the_customer_writes(chat, sarvam):
    whole, begins = ordinary.vocabulary()
    for i, text in enumerate(("Zorblax konchem late ga rammani cheppandi", "xqzt uncle ki de dena please bhaiya")):
        chat(phone=f"900000007{i}")(text)
    assert sarvam.calls
    for call in sarvam.calls:
        system, user = call.body["messages"]
        assert system["content"] == model.PROMPT
        shown = json.loads(user["content"])
        assert set(shown) == {"chat", "earlier", "language", "message"} and shown["chat"].startswith("The courier came and could not reach")
        said = " ".join([shown["message"], *shown["earlier"]])
        assert all(w in ("[x]", "?") or w in whole or any(w[:n] in begins for n in range(4, len(w) + 1)) for w in said.split())
        assert call.body["response_format"]["json_schema"]["schema"] == model.SCHEMA
        assert call.body["reasoning_effort"] is None  # sent as null: off, so the answer is quick


# ---- every answer it can give, in every open state of a chat ---------------
EVERY_ANSWER = sorted({
    text: answer(m, d, s) for m in [*model.SAYS, "unclear"] for d in [*model.DAYS, "none"] for s in [*model.SLOTS, "none"]
    if (text := model.sentence(answer(m, d, s)))
}.items())
OPEN_STATES = {
    "asked for a day": ("CUSTOMER_NOT_REACHABLE", ()),
    "offered a day": ("CUSTOMER_NOT_REACHABLE", ("tomorrow evening",)),
    "offered a return": ("CUSTOMER_NOT_REACHABLE", ("please return it",)),
    "offered online payment": ("COD_NOT_READY", ("i want to pay online",)),
    "asked whether to return": ("CUSTOMER_REFUSED", ()),
}


@pytest.mark.parametrize("state", OPEN_STATES)
def test_no_answer_of_the_model_changes_a_shipment(chat, sarvam, fake, engine, clock, state):
    engine.settings = replace(engine.settings, model_daily_limit=10_000)
    reason, before = OPEN_STATES[state]
    for i, (sentence, given) in enumerate(EVERY_ANSWER):
        clock.advance(seconds=15)  # the TMS allows 30 requests a minute
        send = chat(reason=reason, phone=f"90001{i:05}")
        for text in before:
            assert send(text)
        sarvam.queue_chat(given)
        assert send(UNREAD), sentence
        assert not sarvam.chat_replies, sentence  # it was asked
    assert len(EVERY_ANSWER) > 50 and fake.writes("") == []
