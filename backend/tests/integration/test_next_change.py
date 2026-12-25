"""An address or a payment is settled, but no delivery is booked yet. The TMS
holds the parcel until it has a date, so the customer can still choose one."""

import pytest
from sqlalchemy import select

from relay.conversation import languages, templates
from relay.conversation.choices import choices, yes_no
from relay.conversation.engine import last_said
from relay.core.clock import ist_now
from relay.db.models import Action, BrandSetting, Conversation
from relay.ops import resolve
from tests.acceptance.utterances import t
from tests.support.factories import seed_ndr

ADDRESS = "Flat 12B, MG Road, near the lake, Hyderabad 500034"


@pytest.fixture
def chat(engine, fake, tenant_key, sf, clock):
    class Chat:
        def __init__(self, reason="ADDRESS_ISSUE", language="en", **ndr):
            self.language = language
            self.awb = seed_ndr(fake, tenant_key, reason=reason, language=language, **ndr)["awb"]
            self.id, _ = engine.start_conversation(tenant_key, self.awb, channel="chat")

        def say(self, *texts):
            for text in texts:
                clock.advance(seconds=1)  # as in a real chat: `written` sorts by time
                replies = engine.handle_customer_message(self.id, text)
            return " ".join(replies)

        @property
        def case(self):
            with sf() as session:
                conv = session.get(Conversation, self.id)
                return conv.state, conv.escalation_reason

        def taps(self):
            with sf() as session:
                return choices(session.get(Conversation, self.id), last_said(session, self.id), ist_now(clock))

        def asks_for_a_time(self, reply):
            return reply.endswith(templates.render("ask_both", self.language, ist_now(clock)))

    return Chat


def written(sf, cid):
    with sf() as session:
        return list(session.scalars(select(Action.kind).where(Action.conversation_id == cid).order_by(Action.created_at)))


@pytest.mark.parametrize("language", languages.supported())
def test_after_the_address_the_customer_chooses_the_time(chat, fake, sf, language):
    one = chat(language=language)
    said = one.say(ADDRESS, yes_no(language)[0])
    assert said.startswith(templates.texts(language)["done_address"]) and one.asks_for_a_time(said)
    assert one.case == ("resolved", None) and len(one.taps()) == 3  # the open days
    one.say(t("01.request", language), yes_no(language)[0])
    assert written(sf, one.id) == ["address", "reattempt"] and one.case == ("resolved", None)
    [write] = fake.writes("/reattempt")
    assert (write.payload["date"], write.payload["slot"]) == ("2027-01-09", "morning")


@pytest.mark.parametrize("language", languages.supported())
def test_after_the_payment_switch_too(chat, fake, sf, language):
    one = chat("COD_NOT_READY", language)
    assert one.asks_for_a_time(one.say(t("20.pay_online", language), yes_no(language)[0]))
    one.say(t("01.request", language), yes_no(language)[0])
    assert written(sf, one.id) == ["prepaid", "reattempt"] and len(fake.writes("/reattempt")) == 1


def test_a_tap_on_a_day_is_enough_to_go_on(chat, sf):
    one = chat()
    one.say(ADDRESS, "yes")
    one.say(one.taps()[1]["text"])
    assert [chip["label"] for chip in one.taps()] == ["Morning", "Afternoon", "Evening"]
    one.say("Evening", "Yes")
    assert written(sf, one.id) == ["address", "reattempt"]


@pytest.mark.parametrize("text", ["any time is fine", "when will it come?", "as soon as possible", "after 5 pm", "where is my parcel"])
def test_loose_answers_get_the_question_that_helps(chat, text):
    one = chat()
    one.say(ADDRESS, "yes")
    assert one.say(text) and one.case[0] in ("collecting", "awaiting_confirmation")


def test_thanks_ends_it_and_silence_is_left_alone(chat, clock, engine):
    one = chat()
    one.say(ADDRESS, "yes")
    assert one.say("thank you") == templates.texts("en")["welcome"]
    clock.advance(days=2)
    assert engine.followups() == 0 and one.case == ("resolved", None)


def test_the_other_change_is_made_as_well(chat, sf):
    one = chat()
    one.say(ADDRESS, "yes")
    assert "confirm" in one.say("I have no cash, I will pay online").lower()
    one.say("yes", "tomorrow evening", "yes")
    assert written(sf, one.id) == ["address", "prepaid", "reattempt"]
    two = chat("COD_NOT_READY")
    two.say("I will pay online", "yes", "my address is wrong", ADDRESS, "yes")
    assert written(sf, two.id) == ["prepaid", "address"]


def test_a_return_after_the_address_needs_its_own_yes(chat, fake, sf):
    one = chat()
    one.say(ADDRESS, "yes", "I don't want it any more, cancel it")
    assert written(sf, one.id) == ["address"]
    one.say("yes")
    assert written(sf, one.id) == ["address", "rto"] and one.case[0] == "resolved"
    one.say("actually deliver it tomorrow evening")  # it is on its way back: a person decides
    assert one.case == ("escalated", "wrote_again") and not fake.writes("/reattempt")


def test_a_second_correction_and_a_problem_still_reach_a_person(chat):
    for text in ("the address is still wrong", "can I talk to someone"):
        one = chat()
        one.say(ADDRESS, "yes", text)
        assert one.case[0] == "escalated"


def test_a_brand_that_books_by_hand_is_not_asked_for_a_time(chat, sf, clock):
    now = clock.now()
    with sf.begin() as session:
        session.add(BrandSetting(brand="By Hand", display_name="By Hand", tone="friendly", languages=["en"], actions_enabled=["address"],
                                 reminder_minutes=30, voice_enabled=False, created_at=now, updated_at=now))
    one = chat(brand="By Hand")
    assert one.say(ADDRESS, "yes") == templates.texts("en")["done_address"] and one.taps() == []
    one.say("tomorrow evening")
    assert one.case[0] == "escalated"


def test_a_change_beside_a_booking_keeps_the_booking_in_the_chat(chat, engine, sf):
    """The app lets a customer correct the address after booking."""
    one = chat("CUSTOMER_NOT_REACHABLE")
    booked = one.say("tomorrow evening", "yes")
    resolve.solve(engine, one.id, "address", agent=None,
                  address={"line1": "Flat 12B", "landmark": "lake", "city": "Hyderabad", "pincode": "500034"})
    with sf() as session:
        assert last_said(session, one.id) == "done_address"
    assert one.taps() == []  # nothing left to choose
    assert "Sat, 9 Jan (tomorrow), evening" in booked and "Sat, 9 Jan (tomorrow), evening" in one.say("ok, when is it coming?")
    assert one.case == ("resolved", None)


def test_paying_online_is_not_switched_on_twice(chat, sf):
    """Asked again on the way to a time: the link is confirmed, and the question about the time stays open."""
    done = templates.texts("en")["done_prepaid"]
    one = chat("COD_NOT_READY")
    one.say("I will pay online", "yes", "tomorrow")
    said = one.say("I will pay online")
    assert said.startswith(done) and said != done
    one.say("evening")
    two = one.say("I will pay online, ok?")
    assert one.case[0] in ("awaiting_confirmation", "escalated") and two
    three = chat("COD_NOT_READY")
    three.say("I will pay online", "yes", "tomorrow evening")
    assert "evening" in three.say("I want to pay online") and three.case[0] == "awaiting_confirmation"
    three.say("yes")
    assert written(sf, three.id) == ["prepaid", "reattempt"]


def test_a_second_address_on_the_way_to_a_time_reaches_a_person(chat, sf):
    one = chat()
    one.say(ADDRESS, "yes", "tomorrow", "my address is wrong")
    assert one.case == ("escalated", "wrote_again") and written(sf, one.id) == ["address"]


@pytest.mark.parametrize(("reason", "ask"), [("COD_NOT_READY", "prepaid"), ("ADDRESS_ISSUE", "address")])
def test_a_change_made_by_the_desk_is_not_asked_for_again(chat, engine, sf, reason, ask):
    one = chat(reason)
    given = {"address": {"line1": "Flat 12B", "landmark": "lake", "city": "Hyderabad", "pincode": "500034"}} if ask == "address" else {}
    engine.set_takeover(one.id, "Asha", True)
    resolve.solve(engine, one.id, ask, agent="Asha", **given)
    engine.set_takeover(one.id, "Asha", False)
    one.say("yes", "ok", "tomorrow evening", "yes")
    assert written(sf, one.id) == [ask, "reattempt"]


@pytest.mark.parametrize("before", [(), ("tomorrow",), ("tomorrow evening",)])
def test_a_case_handed_back_before_a_time_is_chosen_has_no_booking(chat, engine, sf, fake, before):
    one = chat()
    one.say(ADDRESS, "yes", *before, "can I talk to someone")
    engine.set_takeover(one.id, "Asha", True)
    engine.set_takeover(one.id, "Asha", False)
    booked = templates.texts("en")["already_booked"].split("{")[0]
    assert booked not in one.say("ok") and not fake.writes("/reattempt")
    one.say("day after tomorrow")  # Sunday
    one.say("tomorrow morning", "yes")
    assert written(sf, one.id) == ["address", "reattempt"] and one.case == ("resolved", None)
