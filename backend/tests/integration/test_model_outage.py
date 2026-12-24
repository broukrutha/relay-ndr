"""The language model may be slow or down. The chat may not be.

A stand-in transport plays the provider, and does things while Relay waits."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import replace

import httpx
import pytest
from sqlalchemy import select, text

from relay.conversation import model
from relay.db.models import Conversation, Event, Message
from tests.support.factories import say, seed_ndr, start

UNREAD = "Saaru konchem late ga rammani cheppandi"
EVENING = {"meaning": "deliver_again", "day": "tomorrow", "slot": "evening", "opening": ""}


def completion(answer: object) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}], "usage": {"prompt_tokens": 100}})


class Provider(httpx.MockTransport):
    """Answers with `answer`, or the next of `faults`, after running `meanwhile`."""

    def __init__(self, answer=EVENING):
        super().__init__(self.handle)
        self.answer, self.faults, self.asked, self.meanwhile = answer, [], 0, lambda: None

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.asked += 1
        self.meanwhile()
        fault = self.faults.pop(0) if self.faults else None
        if isinstance(fault, Exception):
            raise fault
        return httpx.Response(fault, json={}) if fault else completion(self.answer)


@pytest.fixture
def provider(engine):
    engine.settings = replace(engine.settings, model_mode="sarvam", sarvam_api_key="synthetic")
    engine.model_transport = Provider()
    return engine.model_transport


@pytest.fixture
def chat(client, fake, tenant_key):
    def open_chat(phone="9000000050"):
        return start(client, tenant_key, seed_ndr(fake, tenant_key, language="en", phone=phone)["awb"])[0]

    return open_chat


def test_nothing_is_locked_while_the_model_thinks(client, chat, provider, sf):
    cid, seen = chat(), []

    def look():
        with sf.begin() as db:
            db.execute(text("SET LOCAL lock_timeout = '300ms'"))
            db.scalars(select(Conversation).where(Conversation.id == cid).with_for_update()).one()
            seen.append(db.scalar(text("SELECT count(*) FROM pg_stat_activity WHERE state = 'idle in transaction' AND datname = current_database()")))

    provider.meanwhile = look
    assert "సాయంత్రం" in say(client, cid, UNREAD)[-1]  # evening
    assert seen == [0]


def test_stop_sent_while_the_model_thinks_counts_at_once(client, chat, provider, fake, sf):
    cid = chat()
    provider.meanwhile = lambda: say(client, cid, "STOP")
    assert say(client, cid, UNREAD) == []
    assert len(fake.writes("opt-out")) == 1
    with sf() as db:
        said = db.scalars(select(Message).where(Message.conversation_id == cid).order_by(Message.id)).all()
    assert [m.actor for m in said].count("customer") == 2 and said[-1].text == UNREAD  # kept, and not answered


def test_a_person_who_takes_over_while_the_model_thinks_is_not_talked_over(client, chat, provider, engine, sf):
    cid = chat()

    def take_over():
        with sf.begin() as db:
            db.get(Conversation, cid).human_takeover = True

    provider.meanwhile = take_over
    assert say(client, cid, UNREAD) == []


def test_a_yes_sent_while_the_model_thinks_books_what_was_on_the_screen(client, chat, provider, fake, tenant_key):
    cid = chat()
    say(client, cid, "tomorrow morning")
    provider.meanwhile = lambda: say(client, cid, "yes")
    say(client, cid, UNREAD)
    assert [b["slot"] for b in fake.bookings(tenant_key)] == ["morning"]


def test_the_same_message_sent_twice_is_answered_once(client, engine, chat, provider, sf):
    cid = chat()
    provider.meanwhile = lambda: provider.asked == 1 and engine.handle_customer_message(cid, UNREAD, ref="r1")
    engine.handle_customer_message(cid, UNREAD, ref="r1")
    with sf() as db:
        assert len(db.scalars(select(Message).where(Message.conversation_id == cid, Message.actor == "customer")).all()) == 1


@pytest.mark.parametrize("fault", [500, 503, httpx.ConnectError("reset")])
def test_a_quick_failure_is_tried_once_more(client, chat, provider, fault):
    provider.faults = [fault]
    assert "సాయంత్రం" in say(client, chat(), UNREAD)[-1]
    assert provider.asked == 2


@pytest.mark.parametrize("fault", [429, 401, 400])
def test_a_refusal_is_not_repeated(client, chat, provider, fault):
    provider.faults = [fault] * 5
    assert say(client, chat(), UNREAD)
    assert provider.asked == 1


@pytest.mark.parametrize("fault, times", [(429, 1), (401, 1), (404, 1), (400, model.FAILURES)])
def test_an_outage_costs_a_few_messages_time_and_not_every_one(client, chat, provider, clock, sf, fault, times):
    """A refusal is believed at once, any other failure after the third."""
    provider.faults = [fault] * 50
    for i in range(6):  # six customers
        assert say(client, chat(phone=f"90000001{i:02}"), UNREAD)  # each still gets an answer
    assert provider.asked == times
    clock.advance(seconds=model.REST_S + 1)
    provider.faults = []
    before = provider.asked
    for i in range(6, 9):
        say(client, chat(phone=f"90000001{i:02}"), UNREAD)
    assert provider.asked == before + 3  # back in use
    with sf() as db:
        problems = [e.detail["problem"] for e in db.scalars(select(Event).where(Event.kind == "model.read").order_by(Event.id))]
    assert problems == [f"HTTP {fault}"] * times + [None] * 3


def test_an_answer_that_trickles_in_is_cut_off(settings, monkeypatch):
    class Slow(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(200):
                time.sleep(0.02)
                yield b" "

    monkeypatch.setattr(model, "TIMEOUT_S", 0.3)
    sarvam = replace(settings, model_mode="sarvam", sarvam_api_key="synthetic")
    began = time.perf_counter()
    reading = model.read(sarvam, model.Asked("konchem late ga rammani"), transport=httpx.MockTransport(lambda _: httpx.Response(200, stream=Slow())))
    assert reading.says is None and reading.problem and time.perf_counter() - began < 1


def test_many_messages_at_once_cannot_pass_the_limits(engine, chat, provider):
    engine.settings = replace(engine.settings, model_daily_limit=5)
    chats = [chat(phone=f"90000002{i:02}") for i in range(4)]
    provider.meanwhile = lambda: time.sleep(0.05)
    crowd = [threading.Thread(target=engine.handle_customer_message, args=(chats[i % 4], f"{UNREAD} {'sir ' * i}")) for i in range(12)]
    for one in crowd:
        one.start()
    for one in crowd:
        one.join()
    assert provider.asked == 5


def test_health_says_whether_the_model_answers(client, engine, chat, provider):
    client.app.state.settings = engine.settings
    say(client, chat(), UNREAD)
    provider.faults = [503, 503]
    say(client, chat(phone="9000000099"), UNREAD)
    seen = client.get("/healthz").json()["model_24h"]
    assert (seen["asked"], seen["answered"], seen["resting"], seen["first"]) == (2, 1, False, "sarvam")
    assert seen["providers"] == {"sarvam": {"model": "sarvam-105b", "answered": 1, "problems": {"HTTP 503": 2}, "resting": False}}
