"""Groq answers first, Sarvam stands in, and Relay's own text carries every fact.

A stand-in plays both companies: these tests show what Relay sends and does
with an answer. docs/evidence.md says what the real models did."""

from __future__ import annotations

import time
from dataclasses import replace

import httpx
import pytest
from sqlalchemy import select

from relay.conversation import model
from relay.core.config import DEFAULT_GROQ_MODEL
from relay.db.models import Conversation, Event, Message
from relay.integrations import llm
from tests.support.factories import say, seed_ndr, start
from tests.support.models import Models, reading

UNREAD = "Saaru konchem late ga rammani cheppandi"  # no word list reads it
STORY = "we were painting the rooms all week and everything is upside down here"  # no kind sentence of Relay's own fits
KIND = "That sounds like a busy week."


@pytest.fixture
def models(engine):
    engine.settings = replace(engine.settings, model_mode="ai", groq_api_key="synthetic-groq", sarvam_api_key="synthetic-sarvam")
    engine.model_transport = Models()
    return engine.model_transport


@pytest.fixture
def chat(client, fake, tenant_key):
    def open_chat(**ndr):
        cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, **{"language": "en", **ndr})["awb"])
        return cid, lambda text: say(client, cid, text)

    return open_chat


def with_models(engine, **settings):
    engine.settings = replace(engine.settings, **settings)


# ---- what is sent ----------------------------------------------------------
def test_groq_is_asked_the_way_its_interface_wants_it(chat, models):
    chat()[1](UNREAD)
    [(who, body)] = models.calls
    assert who == "groq" and models.headers[0]["authorization"] == "Bearer synthetic-groq"
    assert body["model"] == DEFAULT_GROQ_MODEL and body["reasoning_effort"] == "low"
    rules = body["response_format"]["json_schema"]
    assert rules["strict"] is True and set(rules["schema"]["required"]) == set(rules["schema"]["properties"]) == {"meaning", "day", "slot", "opening"}
    assert rules["schema"]["additionalProperties"] is False and "title" not in rules["schema"]
    assert body["messages"][0] == {"role": "system", "content": model.PROMPT}  # the same every time, so Groq can keep it


def test_another_groq_model_is_asked_for_plain_json(chat, models, engine):
    with_models(engine, groq_model="llama-3.3-70b-versatile")
    models.queue["groq"].append('```json\n{"meaning": "deliver_again", "day": "tomorrow", "slot": "evening", "opening": ""}\n```')
    [reply] = chat()[1](UNREAD)
    assert "సాయంత్రం" in reply
    [(_, body)] = models.calls
    assert body["response_format"] == {"type": "json_object"} and "reasoning_effort" not in body and "JSON" in body["messages"][0]["content"]


def test_a_model_that_refuses_a_setting_is_asked_without_it(chat, models):
    models.queue["groq"] += [400, "<think>evening</think>" + '{"meaning": "deliver_again", "day": "tomorrow", "slot": "evening", "opening": ""}']
    assert "సాయంత్రం" in chat()[1](UNREAD)[0]
    assert models.asked == ["groq", "groq"] and "response_format" not in models.calls[1][1]


def test_the_model_sees_where_the_chat_stands(chat, models):
    _, send = chat()
    send("repu sayantram")
    send(UNREAD)
    shown = models.shown()
    assert shown["chat"].endswith("Relay offered tomorrow evening and waits for yes or no.")
    assert shown["earlier"] == ["repu sayantram"] and shown["language"] == "Telugu"
    send("yes")
    send("vaallaki cheppandi konchem gattiga pilavamani")
    shown = models.shown()
    assert "A new delivery is booked for tomorrow evening." in shown["chat"] and shown["earlier"][-1] == "yes"


def test_nothing_personal_is_sent(chat, models):
    _, send = chat()
    send("my name is ramesh kapoor and i live at 12 temple street")
    send("ramesh konchem late ga rammani cheppandi")
    send("zorblax konchem late ga rammani cheppandi")
    sent = str([body["messages"][1] for _, body in models.calls]).casefold()
    assert models.calls and not any(word in sent for word in ("ramesh", "kapoor", "temple", "12", "zorblax"))


# ---- who answers -----------------------------------------------------------
@pytest.mark.parametrize("fault", [401, 404, 429, 500, httpx.ReadTimeout("slow"), httpx.ConnectError("down"), "not json", "{}"])
def test_sarvam_stands_in_when_groq_does_not_answer(chat, models, fault):
    models.queue["groq"].append(fault)
    models.queue["sarvam"].append(reading("deliver_again", "tomorrow", "evening"))
    [reply] = chat()[1](UNREAD)
    if fault == "{}":  # an answer, though an empty one
        assert models.asked == ["groq"]
    else:
        assert models.asked == ["groq", "sarvam"] and "సాయంత్రం" in reply


def test_the_customer_is_answered_when_nobody_answers_relay(chat, models):
    models.queue["groq"].append(503)
    models.queue["sarvam"].append(503)
    assert chat()[1](UNREAD) and models.asked == ["groq", "sarvam"]


def test_a_refusal_rests_only_the_one_who_refused(chat, models, clock):
    models.queue["groq"].append(429)
    _, send = chat()
    send(UNREAD)
    send(UNREAD + " anna")
    assert models.asked == ["groq", "sarvam", "sarvam"]
    clock.advance(seconds=model.REST_S + 1)
    chat(phone="9000000055")[1](UNREAD)
    assert models.asked[-1] == "groq"


@pytest.mark.parametrize("header, seconds", [("7", 7), ("6.2", 7), ("900", model.REST_S), ("", model.REST_S), ("soon", model.REST_S)])
def test_groq_is_asked_again_as_soon_as_its_limit_is_over(chat, models, clock, header, seconds):
    """Its free plan answers a few messages a minute and says when the next one may come."""
    models.queue["groq"].append(httpx.Response(429, headers={"retry-after": header} if header else {}))
    chat()[1](UNREAD)
    clock.advance(seconds=seconds - 1)
    chat(phone="9000000055")[1](UNREAD)
    assert models.asked == ["groq", "sarvam", "sarvam"]
    clock.advance(seconds=2)
    chat(phone="9000000056")[1](UNREAD)
    assert models.asked[-1] == "groq"


@pytest.mark.parametrize("given, expected", [
    ({"llm_provider": "sarvam"}, ["sarvam"]), ({"sarvam_api_key": None}, ["groq"]), ({"groq_api_key": None}, ["sarvam"]),
    ({"model_mode": "sarvam"}, ["groq"]), ({"model_mode": "offline-rules"}, []), ({"groq_api_key": None, "sarvam_api_key": None}, []),
])
def test_the_settings_decide_who_is_asked(chat, models, engine, given, expected):
    with_models(engine, **given)
    assert chat()[1](UNREAD) and models.asked == expected


def test_a_slow_groq_is_left_for_sarvam_in_time(settings, monkeypatch):
    class Slow(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(200):
                time.sleep(0.02)
                yield b" "

    monkeypatch.setattr(model, "FIRST_S", 0.2)
    ready = Models()
    ready.queue["sarvam"].append(reading("ask_time"))
    transport = httpx.MockTransport(lambda r: httpx.Response(200, stream=Slow()) if r.url.host == "api.groq.com" else ready.handle(r))
    both = replace(settings, model_mode="ai", groq_api_key="synthetic", sarvam_api_key="synthetic")
    began = time.perf_counter()
    heard = model.read(both, model.Asked(UNREAD), transport=transport)
    assert heard.says == "when will it come?" and time.perf_counter() - began < 1
    assert heard.tried == (("groq", "no answer in time"), ("sarvam", None))


def test_the_record_names_who_was_asked_and_no_words(chat, models, sf):
    models.queue["groq"].append(429)
    models.queue["sarvam"].append(reading("unclear", opening=KIND))
    chat()[1](STORY)
    with sf() as db:
        [event] = db.scalars(select(Event).where(Event.kind == "model.read"))
    assert event.detail["tried"] == [["groq", "HTTP 429"], ["sarvam", None]] and event.detail["problem"] is None
    assert "busy" not in str(event.detail) and "painting" not in str(event.detail) and event.detail["offered"] is True


# ---- how the reply reads ---------------------------------------------------
def test_a_kind_sentence_opens_the_reply_and_relay_says_the_rest(chat, models, sf):
    models.queue["groq"].append(reading("unclear", opening=KIND))
    cid, send = chat()
    [reply] = send(STORY)
    assert reply.startswith(KIND + " ") and "day" in reply and "catch that" not in reply and "No problem" not in reply
    with sf() as db:
        said = db.scalars(select(Message).where(Message.conversation_id == cid, Message.actor == "bot").order_by(Message.id.desc())).first()
        assert said.text == reply and said.template in ("when", "ask_both")


@pytest.mark.parametrize("opening", ["Your parcel comes tomorrow for free.", "I have cancelled the order.", "Please share your OTP.", "క్షమించండి, మీకు ఇబ్బంది కలిగింది.", "x" * 400])
def test_an_opening_that_says_too_much_is_left_out(chat, models, opening):
    models.queue["groq"].append(reading("unclear", opening=opening))
    [reply] = chat()[1](STORY)
    assert opening not in reply and "day" in reply


def test_a_proposal_after_a_story_still_needs_a_yes(chat, models, fake, tenant_key):
    models.queue["groq"].append(reading("deliver_again", "tomorrow", "evening", KIND))
    _, send = chat()
    [reply] = send("we were painting the rooms all week so it is a mess here, come tomorrow evening")
    assert reply.startswith(KIND) and "tomorrow), evening" in reply and "YES" in reply and fake.bookings(tenant_key) == []
    assert send("yes")[-1].startswith("Done.") and len(fake.bookings(tenant_key)) == 1


@pytest.mark.parametrize("text", ["my kids school function is there", "my cousin came from village by train"])
def test_never_the_bare_question_after_what_they_told(chat, models, text):
    """The model read a wish for the delivery and offered no opening."""
    models.queue["groq"].append(reading("deliver_again"))
    [reply] = chat()[1](text)
    assert reply.startswith("Thanks for letting me know. ") and len(models.asked) == 1


def test_the_same_opening_is_not_shown_twice_in_a_row(chat, models):
    models.queue["groq"] += [reading("unclear", opening=KIND), reading("unclear", opening=KIND)]
    _, send = chat()
    assert send(STORY)[0].startswith(KIND)
    assert KIND not in send("and now the painter is also not coming so it is a big mess here")[0]


def test_another_kind_sentence_does_not_hide_the_same_question(chat, models):
    other = "That sounds like a lot at once."
    models.queue["groq"] += [reading("unclear", opening=KIND), reading("unclear", opening=other)]
    _, send = chat()
    first, second = send(STORY)[0], send("and now the painter is also not coming so it is a big mess here")[0]
    assert first.removeprefix(KIND) != second.removeprefix(other)


@pytest.mark.parametrize("text", ["tomorrow evening", "yes", "where is my parcel?", "Hii", "When delivey", "fast", "cancel my order", "STOP", "no"])
def test_a_plain_message_is_answered_at_once_without_a_model(chat, models, text):
    chat()[1](text)
    assert models.calls == []


def test_a_kind_sentence_is_worth_two_seconds_and_no_more(chat, models):
    """The rules have read it. If Groq is busy, the customer does not wait for Sarvam too."""
    models.queue["groq"].append(503)
    [reply] = chat()[1](STORY + ", come tomorrow")
    assert models.asked == ["groq"] and "Which slot" in reply


@pytest.mark.parametrize("text", ["this is the worst service and nobody comes", "your people are useless, i am fed up of waiting for this"])
def test_an_angry_customer_is_never_left_without_an_answer(chat, models, text):
    models.queue["groq"].append(reading("unclear", opening="You're right, that must be frustrating."))
    assert chat()[1](text)


def test_with_the_team_the_reply_reacts_and_does_not_repeat(chat, models, sf):
    cid, send = chat(reason="CUSTOMER_REFUSED")
    send("the box was damaged")
    models.queue["groq"] += [reading("unclear", opening="That must be upsetting."), reading("unclear", opening="I understand your worry.")]
    first, second = send("we planned the whole party around this one thing you know")[-1], send("all of us were waiting for it since many days")[-1]
    assert first.startswith("That must be upsetting. ") and second.startswith("I understand your worry. ") and first != second
    with sf() as db:
        assert db.get(Conversation, cid).state == "escalated"


def test_health_names_both_and_shows_no_key(client, engine, chat, models):
    client.app.state.settings = engine.settings
    models.queue["groq"].append(429)
    chat()[1](UNREAD)
    body = client.get("/healthz")
    seen = body.json()["model_24h"]
    assert seen["first"] == "groq" and seen["answered"] == 1 and seen["resting"] is False
    assert seen["providers"]["groq"] == {"model": DEFAULT_GROQ_MODEL, "answered": 0, "problems": {"HTTP 429": 1}, "resting": True}
    assert seen["providers"]["sarvam"]["answered"] == 1 and "synthetic" not in body.text


def test_every_company_in_the_settings_has_a_client(settings):
    both = replace(settings, model_mode="ai", groq_api_key="x", sarvam_api_key="x")
    assert set(both.language_models) == set(llm.ASK)
