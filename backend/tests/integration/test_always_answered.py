"""A customer who writes gets an answer: after the reminder, after Relay gave up,
while the team has the case, and after it is finished. Only STOP, and a person
who has the chat, keep Relay quiet."""

from datetime import datetime

import pytest
from sqlalchemy import select

from relay.conversation.languages import supported
from relay.conversation.templates import render
from relay.core.clock import IST, ist_now
from relay.db.models import Conversation, Message, Ndr
from relay.ops import resolve
from relay.ops.chat import chat_view
from tests.support.factories import seed_ndr

ONE_O_CLOCK = datetime(2026, 12, 23, 13, 1, tzinfo=IST)  # a Wednesday
ADDRESS = "Flat 12, Rose Apartments, MG Road, near the park, Bengaluru 560001"


@pytest.fixture
def chat(engine, fake, tenant_key, sf, clock):
    class Chat:
        def __init__(self, language="en", **ndr):
            clock.set(ONE_O_CLOCK)
            item = seed_ndr(fake, tenant_key, **{"language": language, "reason": "CUSTOMER_NOT_REACHABLE", **ndr})
            self.id, _ = engine.start_conversation(tenant_key, item["awb"], channel="chat")

        def say(self, *texts) -> str:
            for text in texts:
                replies = engine.handle_customer_message(self.id, text)
            return " ".join(replies)

        def nobody_answers(self):
            for _ in range(2):
                clock.advance(hours=4)
                engine.followups()

        @property
        def now(self) -> Conversation:
            with sf() as session:
                return session.get(Conversation, self.id)

    return Chat


SITUATIONS = {
    "no reply": lambda c, e: c.nobody_answers(),
    "not understood": lambda c, e: c.say("qwe rty", "zxc vbn", "asd fgh"),
    "asked for a person": lambda c, e: c.say("let me talk to a person"),
    "complaint": lambda c, e: c.say("your delivery boy was very rude"),
    "sent away": lambda c, e: c.say("this is a useless idiotic service, fuck off"),
    "booked": lambda c, e: c.say("tomorrow evening", "yes"),
    "change after booking": lambda c, e: c.say("tomorrow evening", "yes", "actually make it saturday"),
    "address corrected": lambda c, e: c.say("wrong address", ADDRESS, "yes"),
    "address corrected twice": lambda c, e: c.say("wrong address", ADDRESS, "yes", "wrong address"),
    "prepaid": lambda c, e: c.say("i will pay online", "yes"),
    "returned": lambda c, e: c.say("cancel the order, return it", "yes"),
    "other language": lambda c, e: c.say("हुन्छ, भोलि बिहान पठाउनुहोस्"),
    "closed by the desk": lambda c, e: (c.say("let me talk to a person"), resolve.finish(e, c.id, agent="asha", checked=True)),
}
MESSAGES = ("Hi", "Yes", "ok", "no", "thanks", "Naaku delivery Kavali", "where is my parcel?", "tomorrow evening", "asdf")


@pytest.mark.parametrize("text", MESSAGES)
@pytest.mark.parametrize("situation", SITUATIONS)
def test_every_message_is_answered(chat, engine, situation, text):
    customer = chat()
    SITUATIONS[situation](customer, engine)
    assert customer.say(text)


@pytest.mark.parametrize("text", MESSAGES)
def test_only_stop_and_a_person_keep_relay_quiet(chat, engine, sf, text):
    stopped, taken, answered = chat(), chat(), chat()
    stopped.say("STOP")
    engine.set_takeover(taken.id, "asha", True)
    answered.say("let me talk to a person")
    with sf.begin() as session:
        session.add(Message(conversation_id=answered.id, actor="agent", text="Checking.", created_at=engine.clock.now()))
    assert [customer.say(text) for customer in (stopped, taken, answered)] == ["", "", ""]


# -- after the reminder ------------------------------------------------------------
def test_a_late_answer_finds_relay_where_it_was(chat, fake, tenant_key):
    """The reminder was not answered, so the desk has the case. The customer's
    yes, hours later, still books what Relay had offered."""
    customer = chat()
    customer.say("tomorrow evening")
    customer.nobody_answers()
    assert (customer.now.state, customer.now.escalation_reason) == ("escalated", "no_reply")
    assert "booked" in customer.say("yes")
    [booking] = fake.bookings(tenant_key)
    assert (booking["date"], booking["slot"]) == ("2026-12-24", "evening")
    assert customer.now.escalation_reason is None


def test_a_late_yes_to_a_day_that_is_over_books_nothing(chat, clock, fake, tenant_key):
    customer = chat()
    customer.say("tomorrow evening")
    customer.nobody_answers()
    clock.advance(days=2)
    assert customer.say("yes") and customer.now.state in ("collecting", "awaiting_confirmation")
    assert fake.bookings(tenant_key) == []


def test_the_desk_loses_the_case_only_when_the_customer_is_back(chat, sf):
    customer = chat()
    customer.nobody_answers()
    assert _with_the_desk(sf) == [customer.id]
    customer.say("Hi")
    assert _with_the_desk(sf) == []


def _with_the_desk(sf) -> list[str]:
    with sf() as session:
        return list(session.scalars(select(Conversation.id).where(resolve.needs_person())))


def test_the_chat_does_not_say_the_team_is_awaited_when_nobody_asked(chat, engine, sf):
    late, asked = chat(), chat()
    late.nobody_answers()
    asked.say("let me talk to a person")
    with sf() as session:
        views = [chat_view(session, engine, session.get(Conversation, c.id)) for c in (late, asked)]
    assert [view["waiting_for_team"] for view in views] == [False, True]
    assert len(views[0]["choices"]) > 2 and views[1]["choices"] == []  # the days can still be tapped
    assert [view["can_call"] for view in views] == [True, True]  # who waits for a person may still call Relay


def test_a_customer_who_did_not_reply_can_still_change_the_order(chat, engine, sf):
    late, asked = chat(), chat()
    late.nobody_answers()
    asked.say("let me talk to a person")
    with sf() as session:
        for customer, open_to_them in ((late, True), (asked, False)):
            conv = session.get(Conversation, customer.id)
            changes = resolve.customer_changes(conv, session.get(Ndr, conv.ndr_pk), [], None, ist_now(engine.clock))
            assert ("reattempt" in changes) is open_to_them


def test_a_customer_who_did_not_reply_can_call(chat, engine):
    late = chat()
    late.nobody_answers()
    _, said = engine.calls.start(late.id, speech=False)
    assert said.then == "listen" and late.now.escalation_reason is None


# -- after abuse --------------------------------------------------------------------
def test_a_calmer_message_opens_a_closed_chat_again(chat):
    customer = chat()
    customer.say("this is a useless idiotic service, fuck off")
    assert customer.now.state == "closed"
    customer.say("fuck off")
    assert customer.now.state == "closed"
    customer.say("tomorrow evening")
    assert customer.now.state == "awaiting_confirmation"


# -- what the team's customers hear meanwhile ------------------------------------------
def test_facts_are_told_while_the_team_has_the_case(chat):
    customer = chat()
    customer.say("tomorrow evening", "yes", "actually make it saturday")
    reply = customer.say("where is my parcel?")
    assert "booked for Thu, 24 Dec" in reply and reply.endswith("will reply here.")


def test_no_to_a_return_that_is_on_its_way_reaches_a_person(chat):
    customer = chat()
    customer.say("cancel the order, return it", "yes")
    customer.say("no")
    assert (customer.now.state, customer.now.escalation_reason) == ("escalated", "wrote_again")


def test_no_day_after_a_corrected_address_is_not_asked_again(chat):
    customer = chat()
    customer.say("wrong address", ADDRESS, "yes")
    assert "Which day" not in customer.say("no")
    assert "tell me a day" not in customer.say("ok")


@pytest.mark.parametrize("language", supported())
def test_no_message_is_left_with_the_team_in_silence(chat, language):
    customer = chat(language=language)
    customer.say(render("team", language, ONE_O_CLOCK))
    assert customer.now.escalation_reason == "requested_agent"
    assert customer.say("asdf") == render("with_team_day", language, ONE_O_CLOCK)
    assert customer.say("asdf") == f"{render('with_team_again', language, ONE_O_CLOCK)} {render('when', language, ONE_O_CLOCK)}"


def test_the_customer_who_got_no_answer(chat, fake, tenant_key):
    """Seen on a phone: four messages after the reminder, and nothing came back."""
    customer = chat(language="te")
    customer.nobody_answers()
    assert "ఏ రోజు" in customer.say("Naaku delivery Kavali")
    said = [customer.say(text) for text in ("Yes", "Hi", "Hi")]
    assert all("రోజు" in reply for reply in said) and len(set(said)) == 3 and customer.now.escalation_reason is None
    assert "గురువారం, 24 డిసెంబర్" in customer.say("repu sayantram")
    customer.say("avunu")
    [booking] = fake.bookings(tenant_key)
    assert (booking["date"], booking["slot"]) == ("2026-12-24", "evening")


@pytest.mark.parametrize("team", [False, True])
def test_a_second_hi_gets_no_second_introduction(chat, team):
    customer = chat()
    if team:
        customer.say("let me talk to a person")
    first, second = customer.say("Hi"), customer.say("Hi")
    hello = "Hello! I'm Relay, the automatic assistant for your delivery. "
    assert first.startswith(hello) and "I'm Relay" not in second
    assert team or first == hello + second
