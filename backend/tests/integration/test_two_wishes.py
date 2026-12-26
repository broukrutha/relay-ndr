"""Two wishes in one message: "I'll pay online, bring it tomorrow evening". Relay makes one
change at a time and offers the other one afterwards. Each of them needs its own yes."""

from datetime import date

import pytest
from sqlalchemy import select

from relay.conversation import languages, templates
from relay.conversation.choices import yes_no
from relay.conversation.engine import last_said
from relay.conversation.languages import pack
from relay.core.capability import chat_key
from relay.core.clock import ist_now
from relay.db.models import Conversation, Message
from relay.ops import resolve
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.acceptance.utterances import t
from tests.integration.test_next_change import ADDRESS, chat, written  # noqa: F401

TOMORROW_MORNING = {"en": "send it tomorrow morning", "hinglish": "kal subah bhej do", "hi": "कल सुबह भेज दो", "ta": "நாளை காலை அனுப்புங்க"}


def tomorrow_morning(language):
    return TOMORROW_MORNING.get(language) or " ".join(pack(language).understand[name][0] for name in ("tomorrow", "morning"))


@pytest.fixture
def last(sf):
    def last(cid):
        with sf() as session:
            conv = session.get(Conversation, cid)
            return last_said(session, cid), conv.state
    return last


def booked(fake):
    return [(w.payload["date"], w.payload["slot"]) for w in fake.writes("/reattempt")]


@pytest.mark.parametrize("language", languages.supported())
def test_the_address_and_then_the_time(chat, fake, sf, last, language):  # noqa: F811
    one, yes = chat(language=language), yes_no(language)[0]
    one.say(f"{ADDRESS}. {t('01.request', language)}")
    assert last(one.id) == ("confirm_address", "awaiting_confirmation")
    said = one.say(yes)
    assert said.startswith(templates.texts(language)["done_address"]) and not one.asks_for_a_time(said)
    assert last(one.id) == ("propose", "awaiting_confirmation") and not booked(fake)
    one.say(yes)
    assert written(sf, one.id) == ["address", "reattempt"] and booked(fake) == [("2027-01-09", "morning")]


@pytest.mark.parametrize("language", languages.supported())
def test_the_payment_and_then_the_time(chat, fake, sf, last, language):  # noqa: F811
    one, yes = chat("COD_NOT_READY", language), yes_no(language)[0]
    one.say(f"{t('20.pay_online', language)}. {t('01.request', language)}")
    assert last(one.id) == ("confirm_prepaid", "awaiting_confirmation")
    one.say(yes)
    assert last(one.id) == ("propose", "awaiting_confirmation") and not booked(fake)
    one.say(yes)
    assert written(sf, one.id) == ["prepaid", "reattempt"] and booked(fake) == [("2027-01-09", "morning")]


@pytest.mark.parametrize("language", languages.supported())
def test_a_time_beside_the_yes(chat, fake, sf, last, language):  # noqa: F811
    one, yes = chat("COD_NOT_READY", language), yes_no(language)[0]
    one.say(t("20.pay_online", language), f"{yes}, {tomorrow_morning(language)}")
    assert written(sf, one.id) == ["prepaid"] and last(one.id) == ("propose", "awaiting_confirmation")
    one.say(yes)
    assert booked(fake) == [("2027-01-09", "morning")]


def test_no_to_the_second_one_changes_nothing_more(chat, fake, sf, last):  # noqa: F811
    one = chat("COD_NOT_READY")
    one.say("I'll pay online, bring it tomorrow evening", "yes", "no")
    assert written(sf, one.id) == ["prepaid"] and not booked(fake) and last(one.id) == ("declined", "collecting")
    one.say("Monday morning", "yes")
    assert booked(fake) == [("2027-01-11", "morning")]


def test_no_to_the_first_one_still_offers_the_time(chat, fake, sf, last):  # noqa: F811
    one = chat("COD_NOT_READY")
    said = one.say("I'll pay online, bring it tomorrow evening", "no, I have cash")
    assert last(one.id) == ("propose", "awaiting_confirmation") and said.startswith(templates.texts("en")["no_problem"])
    one.say("yes")
    assert written(sf, one.id) == ["reattempt"] and booked(fake) == [("2027-01-09", "evening")]


@pytest.mark.parametrize("cash", ["I will pay by cash", "cash hi dunga", "नकद दे दूँगा", "கேஷ் குடுத்துடுறேன்"])
def test_cash_after_all_leads_to_the_day(chat, sf, last, cash):  # noqa: F811
    one = chat("COD_NOT_READY")
    one.say("I want to pay online", cash)
    assert last(one.id) == ("when", "collecting") and written(sf, one.id) == []


@pytest.mark.parametrize("said", [
    "No cash right now. Come on Monday evening, I'll pay cash then", "I don't have cash today, monday evening is fine",
    "abhi cash nahi hai, monday shaam ko aana", "अभी कैश नहीं है, सोमवार शाम को आना", "இப்போ கேஷ் இல்ல, திங்கட்கிழமை சாயங்காலம் வாங்க",
])  # fmt: skip
def test_no_cash_today_is_no_wish_to_pay_online(chat, fake, sf, last, said):  # noqa: F811
    one = chat("COD_NOT_READY")
    one.say(said)
    assert last(one.id) == ("propose", "awaiting_confirmation")
    one.say("yes")
    assert written(sf, one.id) == ["reattempt"] and booked(fake) == [("2027-01-11", "evening")]
    assert one.case == ("resolved", None) and last(one.id)[0] != "confirm_prepaid"


def test_the_time_first_then_the_payment(chat, fake, sf, last):  # noqa: F811
    one = chat("CUSTOMER_NOT_REACHABLE")
    one.say("tomorrow evening, and I will pay online")
    assert last(one.id)[0] == "propose"
    one.say("yes")
    assert booked(fake) == [("2027-01-09", "evening")] and last(one.id) == ("confirm_prepaid", "awaiting_confirmation")
    one.say("yes")
    assert written(sf, one.id) == ["reattempt", "prepaid"] and one.case == ("resolved", None)


def test_all_three_in_one_message(chat, fake, sf, last):  # noqa: F811
    one = chat()
    one.say(f"{ADDRESS}. Bring it on Monday evening, I will pay online", "yes")
    assert last(one.id)[0] == "confirm_prepaid"
    one.say("yes")
    assert last(one.id)[0] == "propose" and not booked(fake)
    one.say("yes")
    assert written(sf, one.id) == ["address", "prepaid", "reattempt"] and booked(fake) == [("2027-01-11", "evening")]


def test_words_of_the_address_name_no_time(chat, last):  # noqa: F811
    for address in ("12 Morning Star Apartments, MG Road, near SBI bank, Pune 411014", "9/1 Rose Lane, near SBI bank, Pune 411014",
                    "Nobody came on Monday evening. 14, Rose Lane, near SBI bank, Pune 411014"):
        one = chat()
        said = one.say(address, "yes")
        assert one.asks_for_a_time(said) and last(one.id) == ("done_address", "resolved")


def test_a_day_without_delivery_is_said_when_its_turn_comes(chat, last):  # noqa: F811
    one = chat("COD_NOT_READY")
    one.say("I'll pay online, bring it on Sunday", "yes")
    assert last(one.id) == ("sunday", "collecting")
    two = chat("COD_NOT_READY")
    two.say("I'll pay online, bring it tomorrow", "yes")
    assert last(two.id) == ("ask_slot", "collecting")


def test_a_time_that_is_taken_back_is_forgotten(chat, last):  # noqa: F811
    one = chat("COD_NOT_READY")
    one.say("I'll pay online, bring it tomorrow evening", "not tomorrow", "yes")
    assert last(one.id)[0] in ("done_prepaid", "ask_both") and one.case[0] == "resolved"


@pytest.mark.parametrize("language", languages.supported())
@pytest.mark.parametrize("reason", ["COD_NOT_READY", "ADDRESS_ISSUE"])
def test_tomorrow_said_just_after_midnight(chat, fake, clock, last, reason, language):  # noqa: F811
    """At half past midnight on a Monday "tomorrow" is Monday or Tuesday: asked when its turn comes."""
    clock.advance(days=2, hours=14)
    one, yes = chat(reason, language), yes_no(language)[0]
    first = t("20.pay_online", language) if reason == "COD_NOT_READY" else ADDRESS
    one.say(f"{first}. {tomorrow_morning(language)}")
    said = one.say(yes)
    assert last(one.id) == ("clarify_kal", "collecting") and not booked(fake)
    assert templates.render("clarify_kal", language, ist_now(clock), today=date(2027, 1, 11), tomorrow=date(2027, 1, 12)) in said
    one.say("12 Jan", yes)
    assert booked(fake) == [("2027-01-12", "morning")]


@pytest.mark.parametrize("hours", [0, 9, 24])
def test_what_was_said_after_midnight_is_offered_later(chat, fake, clock, last, hours):  # noqa: F811
    """"Tomorrow evening", at half past midnight on Sunday the 10th: no delivery on Sunday, so Monday is meant."""
    clock.advance(days=1, hours=14)
    one = chat("COD_NOT_READY")
    one.say("I'll pay online, bring it tomorrow evening")
    clock.advance(hours=hours)
    one.say("yes")
    assert last(one.id) == ("propose", "awaiting_confirmation")
    one.say("yes")
    assert booked(fake) == [("2027-01-11", "evening")]


def test_a_day_that_is_over_when_its_turn_comes_is_not_offered(chat, clock, last):  # noqa: F811
    one = chat("COD_NOT_READY")
    one.say("I'll pay online, bring it tomorrow evening")
    clock.advance(days=2, hours=20)  # Monday morning
    said = one.say("yes")
    assert last(one.id)[1] == "collecting" and "9 Jan" not in said and "Tue, 12 Jan" in said


def test_a_yes_with_a_time_just_after_midnight(chat, fake, clock, last):  # noqa: F811
    clock.advance(days=1, hours=14)
    one = chat("COD_NOT_READY")
    one.say("I'll pay online", "yes, and bring it tomorrow evening")
    assert last(one.id) == ("propose", "awaiting_confirmation")
    one.say("yes")
    assert booked(fake) == [("2027-01-11", "evening")]


@pytest.mark.parametrize("language", languages.supported())
@pytest.mark.parametrize("reason, first", [("COD_NOT_READY", "20.pay_online"), ("ADDRESS_ISSUE", None)])
def test_a_second_yes_is_asked_for_the_day_in_few_words(chat, last, reason, first, language):  # noqa: F811
    one, yes = chat(reason, language), yes_no(language)[0]
    one.say(t(first, language) if first else ADDRESS, yes)
    done, _ = last(one.id)
    assert done.startswith("done_")
    said = one.say(yes)
    assert last(one.id) == ("ask_both", "resolved") and one.asks_for_a_time(said) and len(said) < 260
    assert len(one.taps()) == 3  # the open days
    one.say(t("01.request", language))
    assert last(one.id) == ("propose", "awaiting_confirmation")


def test_silence_after_the_offer_keeps_what_was_changed(chat, clock, engine, sf):  # noqa: F811
    one = chat("COD_NOT_READY")
    one.say("I'll pay online, bring it tomorrow evening", "yes")
    clock.advance(minutes=31)
    assert engine.followups() == 1 and one.case[0] == "awaiting_confirmation"  # one reminder
    clock.advance(minutes=61)
    engine.followups()
    assert one.case == ("resolved", None) and written(sf, one.id) == ["prepaid"]
    one.say("tomorrow evening", "yes")
    assert written(sf, one.id) == ["prepaid", "reattempt"]


def test_a_complaint_after_the_offer_is_not_hidden_by_silence(chat, clock, engine):  # noqa: F811
    one = chat()
    one.say(f"{ADDRESS}. Bring it tomorrow evening", "yes", "which phone will he call?")
    clock.advance(minutes=31)
    engine.followups()
    clock.advance(minutes=61)
    engine.followups()
    assert one.case[0] == "escalated"


def test_the_offer_is_made_only_to_the_turn_that_waits_for_it(chat, engine, transport, fake, sf, last, clock):  # noqa: F811
    """The TMS confirms after the customer's turn is over: a yes that is on its way must not book."""
    one = chat("COD_NOT_READY")
    one.say("I'll pay online, bring it tomorrow evening")
    transport.add(FaultRule("POST", "/payment-mode", Fault.ERROR_500_BEFORE))
    engine.handle_customer_message(one.id, "yes", wait_s=0)
    assert one.case[0] == "booking"
    clock.advance(minutes=2)
    assert engine.runner.run_due() == 1
    assert written(sf, one.id) == ["prepaid"] and last(one.id) == ("done_prepaid", "resolved")
    one.say("yes")
    assert not booked(fake)


@pytest.mark.parametrize("reason", ["COD_NOT_READY", "ADDRESS_ISSUE"])
def test_a_yes_written_before_the_offer_was_on_the_screen_books_nothing(chat, engine, fake, sf, last, reason):  # noqa: F811
    one = chat(reason)
    one.say("I'll pay online, bring it tomorrow evening" if reason == "COD_NOT_READY" else f"{ADDRESS}. Bring it tomorrow evening")
    with sf() as session:
        seen = session.scalar(select(Message.id).where(Message.conversation_id == one.id).order_by(Message.id.desc()).limit(1))
    engine.handle_customer_message(one.id, "yes", seen=seen)
    engine.handle_customer_message(one.id, "yes", seen=seen)  # pressed twice
    assert last(one.id) == ("reconfirm", "awaiting_confirmation") and not booked(fake)
    with sf() as session:
        seen = session.scalar(select(Message.id).where(Message.conversation_id == one.id).order_by(Message.id.desc()).limit(1))
    engine.handle_customer_message(one.id, "yes", seen=seen)
    assert booked(fake) == [("2027-01-09", "evening")]


def test_the_page_tells_which_message_the_customer_saw(chat, client, engine, fake):  # noqa: F811
    one = chat("CUSTOMER_NOT_REACHABLE")
    page, key = f"/api/chat/{one.id}", {"Authorization": "Bearer " + chat_key(engine.vault, one.id)}

    def newest():
        return client.get(page, headers=key).json()["messages"][-1]["id"]

    def post(text, seen):
        assert client.post(page, headers=key, json={"text": text, "seen": seen}).status_code == 200

    before = newest()
    post("tomorrow evening", before)
    post("yes", before)
    assert not booked(fake)
    post("yes", newest())
    assert booked(fake) == [("2027-01-09", "evening")]


def test_a_person_who_takes_the_case_ends_what_waited(chat, engine, sf, last):  # noqa: F811
    one = chat("COD_NOT_READY")
    one.say("I'll pay online, bring it tomorrow evening")
    engine.set_takeover(one.id, "Asha", True)
    resolve.solve(engine, one.id, "prepaid", agent="Asha")
    engine.set_takeover(one.id, "Asha", False)
    assert last(one.id)[0] != "propose" and written(sf, one.id) == ["prepaid"]


def test_who_answers_twice_with_a_time_gets_the_time_first(chat, fake, sf, last):  # noqa: F811
    one = chat("COD_NOT_READY")
    one.say("I'll pay online, bring it tomorrow morning", "sorry, tomorrow evening")
    assert last(one.id)[0] == "propose"
    one.say("yes")
    assert booked(fake) == [("2027-01-09", "evening")] and last(one.id)[0] == "confirm_prepaid"
    one.say("yes")
    assert written(sf, one.id) == ["reattempt", "prepaid"]
