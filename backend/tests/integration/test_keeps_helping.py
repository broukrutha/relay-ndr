"""Relay goes on helping: while the team has the case, and after a booking.

A person is still one message away and gets every case Relay may not settle.
What Relay can settle, it settles at once, always after an explicit yes."""

import itertools
from datetime import datetime

import pytest
from sqlalchemy import select

from relay.conversation.choices import choices
from relay.conversation.languages import supported
from relay.conversation.templates import render
from relay.core.clock import IST, ist_now
from relay.db.models import Action, BrandSetting, Conversation, Event, Message, Ndr
from relay.ops import resolve
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import seed_ndr

NOON = datetime(2026, 12, 24, 12, 0, tzinfo=IST)  # a Thursday; the afternoon slot has begun
ADDRESS = "Flat 12, Rose Apartments, MG Road, near the park, Bengaluru 560001"


@pytest.fixture
def chat(engine, fake, tenant_key, sf, clock):
    class Chat:
        def __init__(self, language="en", **ndr):
            clock.set(NOON)
            self.ndr = seed_ndr(fake, tenant_key, **{"language": language, "reason": "CUSTOMER_NOT_REACHABLE", **ndr})
            self.id, _ = engine.start_conversation(tenant_key, self.ndr["awb"], channel="chat")

        def say(self, *texts) -> str:
            for text in texts:
                replies = engine.handle_customer_message(self.id, text)
            return " ".join(replies)

        def books(self):
            self.say("tomorrow evening")
            assert "booked for" in self.say("yes") or self.now.state == "resolved"
            return self

        @property
        def now(self) -> Conversation:
            with sf() as session:
                return session.get(Conversation, self.id)

        @property
        def writes(self) -> dict[str, str]:
            with sf() as session:
                rows = session.execute(select(Action.kind, Action.status).where(Action.conversation_id == self.id))
                return {kind: status for kind, status in rows}

        @property
        def bookings(self):
            return fake.bookings(tenant_key, self.ndr["awb"])

        @property
        def taps(self) -> list[str]:
            with sf() as session:
                conv = session.get(Conversation, self.id)
                last = select(Message.template).where(Message.conversation_id == self.id, Message.actor == "bot")
                asked = session.scalar(last.order_by(Message.id.desc()).limit(1))
                return [c["text"] for c in choices(conv, asked, ist_now(clock))]

    return Chat


# -- the two chats that went wrong --------------------------------------------------
def test_when_delivery_while_the_team_has_a_case_without_a_booking(chat):
    customer = chat()
    customer.say("I'm travelling. Can a person help me?")
    assert customer.now.escalation_reason == "requested_agent"
    first, second = customer.say("Hii"), customer.say("When delivey")
    assert first.startswith("Hello! I'm Relay")
    assert second.startswith("No new delivery is booked yet.") and second != first
    assert customer.taps  # the open days can be tapped
    assert "Fri, 25 Dec" in customer.say("tomorow evning")
    assert "Your re-delivery is booked for Fri, 25 Dec" in customer.say("Yes")
    assert (customer.now.state, len(customer.bookings)) == ("resolved", 1)


def test_a_cancellation_typed_in_telugu_after_the_booking(chat):
    customer = chat(language="te")
    customer.say("repu sayantram", "avunu")
    customer.say(render("team", "te", NOON))
    assert (customer.now.state, customer.now.escalation_reason) == ("escalated", "requested_agent")
    offer = customer.say("Nenu order ni cancel cheyali")
    assert "రద్దు చేసి" in offer and customer.writes == {"reattempt": "verified"}
    fast = customer.say("Fast")
    assert fast != offer and "rto" not in customer.writes
    customer.say("avunu")
    assert set(customer.writes) == {"reattempt", "rto"} and len(customer.bookings) == 1
    assert (customer.now.state, customer.now.workflow) == ("resolved", "rto")


def test_fast_is_answered_with_what_is_booked(chat):
    customer = chat().books()
    reply = customer.say("Fast")
    assert reply.startswith("I understand you want it soon.") and "booked for Fri, 25 Dec" in reply
    assert customer.now.state == "resolved"
    assert "asked our delivery team" in customer.say("fast please")  # it matters to them: a person looks
    assert "booked for Fri, 25 Dec" in customer.say("Fast") and len(customer.bookings) == 1


UNREAD = ("asdf", "Fast", "qwerty zxcv", "ok", "hmm", "Hii", "Hii", "lkj", "lkj", "When delivey", "when delivery", "ok", "ok", "zzz", "yyy")


@pytest.mark.parametrize("language", ["en", "te", "hi", "ta"])
@pytest.mark.parametrize(
    "before", [("let me talk to a person",), ("tomorrow evening", "yes", "let me talk to a person"), ("your delivery boy was very rude",)]
)
def test_relay_never_says_the_same_thing_twice_in_a_row(chat, before, language):
    customer = chat(language=language)
    said = [customer.say(*before)]
    for text in UNREAD:
        said.append(customer.say(text))
        assert said[-1] and said[-1] != said[-2], text


# -- while the team has the case ----------------------------------------------------
ASKED = {"requested_agent": "let me talk to a person", "complaint": "your delivery boy was very rude", "not_understood": None}


@pytest.mark.parametrize("reason", ASKED)
@pytest.mark.parametrize(
    ("text", "kind"),
    [("cancle my order", "rto"), ("I will pay online", "prepaid"), ("tomorrow morning", "reattempt"), ("deliver it fast", "reattempt")],
)
def test_what_relay_can_do_now_does_not_wait_for_the_team(chat, reason, text, kind):
    customer = chat()
    customer.say(*([ASKED[reason]] if ASKED[reason] else ["qwe rty", "zxc vbn", "asd fgh"]))
    assert customer.now.escalation_reason == reason
    customer.say(text)
    assert customer.now.state == "awaiting_confirmation" and customer.writes == {}  # nothing without a yes
    customer.say("yes")
    assert set(customer.writes) == {kind}


def test_an_address_can_be_corrected_while_the_team_has_the_case(chat):
    customer = chat()
    customer.say("let me talk to a person", "wrong adress", ADDRESS)
    assert customer.writes == {}
    customer.say("yes")
    assert set(customer.writes) == {"address"}


def test_a_complaint_stays_with_the_team_after_the_booking(chat, sf):
    customer = chat()
    customer.say("your delivery boy was very rude", "tomorrow evening")
    assert "booked for" in customer.say("yes")
    assert (customer.now.state, customer.now.escalation_reason) == ("escalated", "complaint")
    with sf() as session:
        assert session.scalar(select(Conversation.id).where(resolve.needs_person())) == customer.id


@pytest.mark.parametrize("reason", ["requested_agent", "complaint"])
def test_someone_who_goes_quiet_is_still_owed_a_person(chat, engine, clock, reason):
    customer = chat()
    customer.say(ASKED[reason], "tomorrow evening")
    for _ in range(2):
        clock.advance(hours=4)
        engine.followups()
    assert (customer.now.state, customer.now.escalation_reason) == ("escalated", reason)


def test_a_person_who_answered_goes_on_alone(chat, sf, engine):
    customer = chat()
    customer.say("let me talk to a person")
    with sf.begin() as session:
        session.add(Message(conversation_id=customer.id, actor="agent", text="Checking.", created_at=engine.clock.now()))
    assert customer.say("cancel my order") == "" and customer.now.state == "escalated"


def test_a_change_the_brand_keeps_for_its_team_stays_there(chat, sf, clock):
    customer = chat(brand="Strict")
    with sf.begin() as session:
        tenant = session.scalar(select(Ndr.tenant_id))
        session.add(BrandSetting(tenant_id=tenant, brand="Strict", display_name="Strict", actions_enabled=["reattempt"], created_at=clock.now(), updated_at=clock.now()))
    customer.say("let me talk to a person")
    customer.say("cancel my order")
    assert customer.now.state == "escalated" and customer.writes == {}


@pytest.mark.parametrize(
    "language,address,later",
    [
        ("mr", "बरोबर पत्ता: फ्लॅट 12B, टेस्ट लेन 4, ग्रीन पार्क", "मंगळवारी १२ तारखेला सकाळी पाठवा"),
        ("en", "correct address: Flat 12B, Test Lane 4, Green Park", "send it on tuesday the 12th morning"),
    ],
)
def test_a_case_handed_over_again_is_not_told_in_the_same_words(chat, sf, clock, language, address, later):
    customer = chat(language, brand="Strict", reason="ADDRESS_ISSUE")
    with sf.begin() as session:
        tenant = session.scalar(select(Ndr.tenant_id))
        session.add(BrandSetting(tenant_id=tenant, brand="Strict", display_name="Strict", actions_enabled=["reattempt"], created_at=clock.now(), updated_at=clock.now()))
    replies = [customer.say(text) for text in (address, later, later, later)]
    assert all(replies) and all(a != b for a, b in itertools.pairwise(replies)), replies


def test_a_write_nobody_can_confirm_is_not_built_upon(chat, transport, engine, clock):
    """The TMS answered nothing: whether the delivery is booked is for a person to find out first."""
    customer = chat()
    customer.say("tomorrow evening")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_500))
    transport.add(FaultRule("GET", customer.ndr["awb"], Fault.ERROR_500_BEFORE, times=1_000))
    customer.say("yes")
    for _ in range(12):
        clock.advance(minutes=10)
        engine.runner.run_due()
    assert customer.now.state == "escalated"
    for text in ("cancel my order", "saturday morning", "fast"):
        customer.say(text)
        assert customer.now.state == "escalated" and set(customer.writes) == {"reattempt"}


# -- after a booking ----------------------------------------------------------------
@pytest.mark.parametrize("text", ["cancel it", "I don't want it any more", "cancle my order", "return it please", "cancel the delivery and return it"])
def test_a_booked_delivery_can_be_cancelled(chat, text):
    customer = chat().books()
    offer = customer.say(text)
    assert offer == render("confirm_rto_booked", "en", NOON, date=datetime(2026, 12, 25).date(), slot="evening")
    assert set(customer.writes) == {"reattempt"}
    assert "return request is confirmed" in customer.say("yes")
    assert set(customer.writes) == {"reattempt", "rto"} and len(customer.bookings) == 1


@pytest.mark.parametrize("answer", ["no", "no, keep it", "don't cancel", "no I want it", "leave it", "nahi rehne do"])
def test_no_keeps_the_booking(chat, answer):
    customer = chat().books()
    customer.say("cancel it")
    reply = customer.say(answer)
    assert "booked for" in reply.replace("ke liye book", "booked for") and set(customer.writes) == {"reattempt"}
    now = customer.now
    assert (now.state, now.workflow, now.proposal_slot) == ("resolved", "reattempt", "evening")


def test_a_yes_with_doubt_in_it_cancels_nothing(chat):
    customer = chat().books()
    for text in ("cancel it", "yes maybe", "yes but let me ask my wife", "ok when is it coming?"):
        customer.say(text)
        assert set(customer.writes) == {"reattempt"}


def test_the_address_of_a_booked_delivery_can_be_corrected(chat):
    customer = chat().books()
    assert "house number" in customer.say("change the address")
    assert "Use this corrected address?" in customer.say(ADDRESS)
    assert customer.say("yes") == render("done_address", "en", NOON)  # and no question about a day
    assert set(customer.writes) == {"reattempt", "address"} and len(customer.bookings) == 1
    assert "booked for Fri, 25 Dec" in customer.say("when will it come?")


def test_a_booked_delivery_can_be_paid_online(chat):
    customer = chat().books()
    assert customer.say("I want to pay onlne").startswith("Switch to prepaid?")
    customer.say("yes")
    assert set(customer.writes) == {"reattempt", "prepaid"} and len(customer.bookings) == 1
    assert "booked for Fri, 25 Dec" in customer.say("when will it come?")


def test_never_mind_the_address(chat):
    customer = chat().books()
    customer.say("change the address")
    assert "booked for Fri, 25 Dec" in customer.say("no leave it")
    assert customer.now.state == "resolved"


@pytest.mark.parametrize("begun", ["cancel it", "change the address", "I will pay online"])
def test_another_day_is_never_a_second_booking(chat, begun):
    customer = chat().books()
    customer.say(begun)
    reply = customer.say("make it saturday morning")
    assert "asked our delivery team" in reply and customer.now.escalation_reason == "change_after_booking"
    customer.say("yes", "yes please", "saturday morning", "yes")
    assert set(customer.writes) == {"reattempt"} and len(customer.bookings) == 1


@pytest.mark.parametrize("begun", ["cancel it", "change the address", "I will pay online"])
def test_silence_leaves_the_booking_as_it_is(chat, engine, clock, begun):
    customer = chat().books()
    customer.say(begun)
    for _ in range(3):
        clock.advance(hours=3)
        engine.followups()
    now = customer.now
    assert (now.state, now.workflow, now.proposal_slot) == ("resolved", "reattempt", "evening")
    assert set(customer.writes) == {"reattempt"}


def test_stop_ends_a_change_that_was_begun(chat):
    customer = chat().books()
    customer.say("cancel it", "STOP")
    assert customer.now.opted_out and "rto" not in customer.writes
    assert customer.say("yes") == "" and "rto" not in customer.writes


def test_a_changed_address_changes_once(chat):
    customer = chat().books()
    customer.say("change the address", ADDRESS, "yes")
    customer.say("wrong address again")
    assert (customer.now.state, customer.now.escalation_reason) == ("escalated", "change_after_booking")


def test_an_order_that_is_paid_is_not_switched_to_prepaid(chat):
    customer = chat(payment_mode="PREPAID")
    assert "already paid" in customer.say("I want to pay online")
    assert customer.now.state != "awaiting_confirmation"


# -- soon ----------------------------------------------------------------------------
SOON = {
    "en": ("Fast", "deliver it fast", "please send it quickly", "come soon", "as soon as possible", "asap", "need it urgently", "hurry up"),
    "hinglish": ("jaldi", "jaldi bhejo", "jaldi se jaldi bhej do", "fatafat bhej do"),
    "hi": ("जल्दी", "जल्दी भेजो", "जल्दी से जल्दी भेज दीजिए"),
    "ta": ("சீக்கிரம் அனுப்புங்க", "seekiram anuppunga", "சீக்கிரம்"),
    "te": ("త్వరగా పంపండి", "tondaraga pampandi", "త్వరగా"),
    "kn": ("ಬೇಗ ಕಳುಹಿಸಿ", "bega kalisi", "ಬೇಗ"),
    "ml": ("വേഗം അയക്കൂ", "vegam ayakku", "വേഗം"),
    "mr": ("लवकर पाठवा", "lavkar pathva", "लवकर"),
    "gu": ("જલ્દી મોકલો", "jaldi moklo", "જલ્દી"),
    "bn": ("তাড়াতাড়ি পাঠান", "taratari pathan", "তাড়াতাড়ি"),
    "pa": ("ਜਲਦੀ ਭੇਜੋ", "chheti bhejo", "ਜਲਦੀ"),
    "or": ("ଶୀଘ୍ର ପଠାନ୍ତୁ", "ଶୀଘ୍ର"),
    "as": ("সোনকালে পঠাওক", "সোনকালে"),
    "ur": ("جلدی بھیجیں", "جلدی"),
}


def test_every_language_has_a_word_for_soon():
    assert set(SOON) == set(supported())


@pytest.mark.parametrize(("language", "text"), [(language, text) for language, texts in SOON.items() for text in texts])
def test_soon_offers_the_first_open_slot(chat, clock, language, text):
    customer = chat(language=language)
    customer.say(text)
    now = customer.now
    assert (str(now.proposal_date), now.proposal_slot, now.state) == ("2026-12-24", "evening", "awaiting_confirmation")
    late = chat(language=language)
    clock.set(NOON.replace(hour=21))
    late.say(text)
    assert (str(late.now.proposal_date), late.now.proposal_slot) == ("2026-12-25", "morning")
    offer = late.say(text)  # said again: the same offer, no second thought
    assert late.now.state == "awaiting_confirmation" and offer and late.now.unclear_count == 0


@pytest.mark.parametrize(
    "text", ["jaldi batao", "why so fast", "it is not urgent", "no hurry", "tell me quickly what happened", "how soon can you come", "call me fast"]
)
def test_soon_is_not_always_a_wish_for_the_parcel(chat, text):
    customer = chat()
    customer.say(text)
    assert customer.now.state != "awaiting_confirmation"


# -- "speak Telugu" -------------------------------------------------------------------
IN_LANGUAGE = [
    ("en", "Naaku Telugulo cheppu", "te"), ("en", "speak in telugu please", "te"), ("en", "Hindi mein bolo", "hi"),
    ("en", "Tamil la pesunga", "ta"), ("en", "can you talk in Kannada?", "kn"), ("en", "malayalam", "ml"), ("en", "marathi madhe bola", "mr"),
    ("en", "తెలుగులో చెప్పండి", "te"), ("hi", "English please", "en"), ("te", "talk in english", "en"), ("te", "ఇంగ్లీష్ లో చెప్పండి", "en"),
    ("hinglish", "gujarati me baat karo", "gu"), ("en", "do you know bengali", "bn"), ("en", "reply in punjabi", "pa"),
]


@pytest.mark.parametrize(("language", "text", "wanted"), IN_LANGUAGE)
def test_the_chat_goes_on_in_the_language_they_ask_for(chat, language, text, wanted):
    customer = chat(language=language)
    assert customer.say(text) == render("when", wanted, NOON)
    now = customer.now
    assert (now.language, now.unclear_count) == (wanted, 0)


def test_the_language_can_be_changed_after_a_booking_and_with_the_team(chat):
    booked, waiting = chat().books(), chat()
    assert booked.say("Naaku Telugulo cheppu").startswith("మీ డెలివరీ మళ్ళీ బుక్ అయి ఉంది")
    waiting.say("let me talk to a person")
    assert "బృందం" in waiting.say("telugu lo cheppandi")


@pytest.mark.parametrize("text", ["I ordered a Telugu book", "the english dictionary is mine", "I don't know hindi", "is the manual in english"])
def test_the_name_of_a_language_alone_changes_nothing(chat, text):
    customer = chat()
    customer.say(text)
    assert customer.now.language == "en"


def test_a_day_beside_the_language_is_not_lost(chat):
    customer = chat()
    assert "శుక్రవారం" in customer.say("telugu lo cheppandi, tomorrow evening")
    assert customer.now.proposal_slot == "evening"


def test_every_new_reply_is_recorded(chat, sf):
    customer = chat()
    customer.say("let me talk to a person", "tomorrow evening", "yes")
    with sf() as session:
        kinds = session.scalars(select(Event.kind).where(Event.conversation_id == customer.id).order_by(Event.id)).all()
    assert kinds.index("conversation.escalated") < kinds.index("conversation.taken_back") < kinds.index("conversation.resolved")
