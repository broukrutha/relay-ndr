"""The booked time passed and no parcel came. Relay says so, offers the open days and books the new
one after a yes. The old booking stays in the record, and never two of them stand at once."""

from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from relay.api.app import create_app
from relay.conversation import languages, templates
from relay.core.clock import IST, ist_now
from relay.db.models import Action, BrandSetting, Conversation, Event, Ndr
from relay.ops import metrics, outcomes, proof
from relay.ops.chat import chat_view
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.integration.test_booked_elsewhere import book_elsewhere
from tests.integration.test_calls import Phone
from tests.support.factories import practice_chat, seed_ndr

FRIDAY = datetime(2027, 1, 8, 9, 30, tzinfo=IST)
SUNDAY = datetime(2027, 1, 10, 11, 0, tzinfo=IST)
OPS = {"Authorization": "Bearer ops-test-token"}
PASSED = "Your re-delivery was booked for Sat, 9 Jan, evening, and that time has passed."
DAYS = "Please tell me a day (Mon, 11 Jan (tomorrow), Tue, 12 Jan, Wed, 13 Jan) and a slot: morning, afternoon or evening."
# "That time has passed, so which other day should I choose?" The Telugu one is what a customer said on a call.
WHICH_DAY = {
    "en": "That time has passed, so which other day should I choose?",
    "hinglish": "woh time nikal gaya, toh main kaunsa dusra din choose karu",
    "hi": "वह समय निकल गया, तो मैं और कौन सा दिन चुनूँ?",
    "ta": "அந்த நேரம் கடந்துவிட்டது, வேறு எந்த நாளை நான் தேர்வு செய்ய வேண்டும்?",
    "te": "ఆ సమయం దాటిపోయింది కాబట్టి వేరే ఏ రోజు నేను చూస్ చేసుకోవాలి.",
    "kn": "ಆ ಸಮಯ ಮುಗಿದಿದೆ, ಬೇರೆ ಯಾವ ದಿನ ಆಯ್ಕೆ ಮಾಡಲಿ?",
    "ml": "ആ സമയം കഴിഞ്ഞു, വേറെ ഏത് ദിവസം തിരഞ്ഞെടുക്കണം?",
    "mr": "ती वेळ निघून गेली, मग मी दुसरा कोणता दिवस निवडू?",
    "gu": "તે સમય વીતી ગયો, તો હું બીજો કયો દિવસ પસંદ કરું?",
    "bn": "সেই সময় পেরিয়ে গেছে, তাহলে অন্য কোন দিন বেছে নেব?",
    "as": "সেই সময় পাৰ হৈ গৈছে, তেন্তে আন কোন দিন বাছিম?",
    "or": "ସେ ସମୟ ପାର ହୋଇଗଲା, ତେବେ ଅନ୍ୟ କେଉଁ ଦିନ ବାଛିବି?",
    "pa": "ਉਹ ਸਮਾਂ ਲੰਘ ਗਿਆ, ਫਿਰ ਮੈਂ ਹੋਰ ਕਿਹੜਾ ਦਿਨ ਚੁਣਾਂ?",
    "ur": "وہ وقت گزر گیا، تو میں اور کون سا دن چنوں؟",
}


@pytest.fixture
def missed(engine, fake, tenant_key, sf, clock):
    """A customer whose Saturday evening came and went. It is Sunday, 11:00."""

    class Missed:
        def __init__(self, language="en", now=SUNDAY, **ndr):
            clock.set(FRIDAY)
            self.awb = seed_ndr(fake, tenant_key, language=language, **ndr)["awb"]
            self.id, _ = engine.start_conversation(tenant_key, self.awb, channel="chat")
            self.says("9 january evening", "yes")
            assert [status for _, status, _ in self.actions] == ["verified"]
            clock.set(now)

        def says(self, *texts) -> str:
            return [" ".join(engine.handle_customer_message(self.id, text)) for text in texts][-1]

        def ends_with(self, reason, state="escalated"):
            with sf.begin() as session:
                conv = session.get(Conversation, self.id)
                conv.state, conv.escalation_reason = state, reason
            return self

        @property
        def now(self) -> Conversation:
            with sf() as session:
                return session.get(Conversation, self.id)

        @property
        def actions(self) -> list[tuple[str, str, str | None]]:
            with sf() as session:
                rows = session.scalars(select(Action).where(Action.conversation_id == self.id).order_by(Action.created_at)).all()
                return [(a.kind, a.status, a.payload.get("date")) for a in rows]

        @property
        def bookings(self):
            return fake.bookings(tenant_key, self.awb)

        @property
        def seen(self):
            with sf() as session:
                return chat_view(session, engine, session.get(Conversation, self.id))

        @property
        def taps(self) -> list[str]:
            return [c["text"] for c in self.seen["choices"]]

    return Missed


@pytest.mark.parametrize("language", languages.supported())
def test_which_other_day_is_answered_with_the_open_days_and_booked(missed, language, clock):
    customer = missed(language)
    reply = customer.says(WHICH_DAY[language])
    now = ist_now(clock)
    assert reply == " ".join(
        templates.render(key, language, now, **values)
        for key, values in (("was_booked", {"date": datetime(2027, 1, 9).date(), "slot": "evening"}), ("sorry", {}), ("ask_both", {}))
    )
    assert (customer.now.state, customer.now.escalation_reason) == ("collecting", None)
    assert len(customer.taps) == 3, "Monday, Tuesday and Wednesday can be tapped"
    asked_for_a_time = customer.says(customer.taps[0])
    assert len(customer.taps) == 3, asked_for_a_time
    customer.says(customer.taps[2])
    assert customer.now.state == "awaiting_confirmation" and len(customer.bookings) == 1
    done = customer.says(customer.taps[0])
    assert "11" in done and customer.now.state == "resolved"
    assert customer.actions == [("reattempt", "lapsed", "2027-01-09"), ("reattempt", "verified", "2027-01-11")]
    assert [b["date"] for b in customer.bookings] == ["2027-01-09", "2027-01-11"]


@pytest.mark.parametrize("text", [
    "when will it come", "where is my order", "it did not come", "nobody came", "deliver it again", "can you change it", "still waiting",
    "no", "i never got it", "did it come?", "book it again", "book again", "please reschedule", "give me a new slot", "koi aur din do", "delivery nahi aayi",
    "kal delivery nahi aayi", "malli book cheyandi", "inka raledu", "asdf qwer",
])
def test_whoever_asks_after_the_booked_time_hears_the_open_days(missed, text):
    customer = missed()
    reply = customer.says(text)
    assert customer.now.state == "collecting", reply
    assert len(customer.taps) == 3 and len(customer.actions) == 1, reply
    if customer.now.language == "en":
        assert reply == f"{PASSED} I'm sorry about that. {DAYS}"


def test_a_day_that_is_named_is_offered_at_once(missed):
    customer = missed()
    assert customer.says("monday evening").startswith("Please confirm: re-delivery on Mon, 11 Jan (tomorrow), evening.")
    assert "is booked for Mon, 11 Jan" in customer.says("yes") or customer.now.state == "resolved"
    assert "is booked for Mon, 11 Jan (tomorrow), evening" in customer.says("when will it come")
    # The new booking stands, so another day is again a question for the team.
    customer.says("tuesday morning please")
    assert (customer.now.state, customer.now.escalation_reason) == ("escalated", "change_after_booking")
    assert len(customer.bookings) == 2


@pytest.mark.parametrize("text, reply", [
    ("thanks", "You're welcome."), ("how much to pay", "Amount to pay at delivery"), ("i got the parcel", "Thanks for letting me know."),
])
def test_what_needs_no_new_day_is_answered_as_before(missed, text, reply):
    customer = missed()
    assert reply in customer.says(text)
    assert customer.now.state == "resolved" and [status for _, status, _ in customer.actions] == ["verified"]


def test_the_open_days_can_be_tapped_before_a_word_is_written(missed):
    customer = missed()
    assert customer.seen["delivery"] == {
        "state": "late", "date": "2027-01-09", "slot": "evening", "address_updated": False, "payment_link": False,
    }
    assert len(customer.taps) == 3
    assert "morning, afternoon or evening" in customer.says(customer.taps[0])
    assert customer.seen["delivery"]["state"] == "late", "nothing else is booked yet"


@pytest.mark.parametrize("reason", ["booked_day_passed", "change_after_booking"])
def test_relay_takes_back_a_case_it_only_passed_on_because_of_the_booking(missed, reason):
    """The chats that were already waiting for the team when this changed."""
    customer = missed("te").ends_with(reason)
    assert len(customer.taps) == 3
    customer.says(WHICH_DAY["te"])
    assert (customer.now.state, customer.now.escalation_reason) == ("collecting", None)
    customer.says(customer.taps[1])
    customer.says(customer.taps[0])
    customer.says("అవును")
    assert (customer.now.state, len(customer.bookings)) == ("resolved", 2), "the new booking answers what was owed"


def test_who_complained_gets_the_new_day_and_a_person(missed):
    customer = missed().ends_with("complaint")
    customer.says("monday evening", "yes")
    assert len(customer.bookings) == 2
    assert (customer.now.state, customer.now.escalation_reason) == ("escalated", "complaint")


def test_a_person_who_answered_goes_on_alone(missed, client):
    customer = missed().ends_with("booked_day_passed")
    client.post(f"/api/ops/conversations/{customer.id}/takeover", headers=OPS, json={})
    client.post(f"/api/ops/conversations/{customer.id}/reply", headers=OPS, json={"text": "I am checking with the courier."})
    assert customer.says("which other day?") == "" and customer.taps == []
    assert [status for _, status, _ in customer.actions] == ["verified"]


def test_a_parcel_the_tms_calls_delivered_is_for_a_person(missed, sf):
    customer = missed()
    with sf.begin() as session:
        session.get(Ndr, customer.now.ndr_pk).tms_status = "DELIVERED"
    assert customer.taps == []
    assert customer.says("it did not come") == f"{PASSED} Our delivery team has your message and will reply here."
    assert (customer.now.state, customer.now.escalation_reason) == ("escalated", "booked_day_passed")


def test_the_shipment_is_read_again_before_the_new_booking(missed, fake, tenant_key):
    """Delivered or on its way back since: the TMS would still take a booking, so Relay does not send one."""
    customer = missed()
    customer.says("monday evening")
    fake._tenants[tenant_key].shipments[customer.awb]["status"] = "DELIVERED"
    customer.says("yes")
    assert len(customer.bookings) == 1
    assert (customer.now.state, customer.now.escalation_reason) == ("escalated", "shipment_state_changed")


def test_another_channel_booked_in_the_meantime(missed, fake, tenant_key):
    customer = missed()
    customer.says("monday evening")
    book_elsewhere(fake, tenant_key, customer.awb, date="2027-01-12", slot="morning")
    customer.says("yes")
    assert [b["date"] for b in customer.bookings] == ["2027-01-09", "2027-01-12"], "one visit is enough"
    assert customer.now.escalation_reason == "booked_elsewhere"


def test_a_lost_answer_still_makes_one_new_booking(missed, transport):
    customer = missed()
    customer.says("monday evening")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    customer.says("yes", "is it booked?")
    assert [b["date"] for b in customer.bookings] == ["2027-01-09", "2027-01-11"]


def test_the_same_yes_twice_books_once(missed):
    customer = missed()
    customer.says("monday evening", "yes", "yes")
    assert len(customer.bookings) == 2 and len(customer.actions) == 2


def test_a_brand_that_books_no_new_attempts_keeps_the_team(missed, sf):
    customer = missed(brand="No Rebook")
    with sf.begin() as session:
        session.add(BrandSetting(
            tenant_id=customer.now.tenant_id, brand="No Rebook", display_name="No Rebook", actions_enabled=["address", "rto"], languages=[],
            created_at=SUNDAY, updated_at=SUNDAY,
        ))
    assert "Our delivery team has your message" in customer.says("which other day?")
    assert customer.now.escalation_reason == "booked_day_passed"


def test_silence_after_the_question_brings_the_case_to_the_team(missed, engine, clock):
    customer = missed()
    customer.says("it did not come")
    for _ in range(4):
        clock.advance(minutes=130)
        engine.maintain()
    assert (customer.now.state, customer.now.escalation_reason) == ("escalated", "no_reply")
    assert customer.says("monday evening").startswith("Please confirm: re-delivery on Mon, 11 Jan")


def test_a_return_and_a_new_address_are_still_possible(missed):
    customer = missed()
    assert "Return this parcel to the sender?" in customer.says("cancel my order")
    customer.says("yes")
    assert ("rto", "verified", None) in customer.actions
    other = missed()
    other.says("it did not come")
    assert "Return this parcel" in other.says("cancel my order")
    third = missed()
    third.says("it did not come", "my address is wrong")
    assert third.now.workflow == "address" and third.now.state == "collecting"


# -- on a call, on the order page and on the desk -------------------------------------
def test_a_call_after_the_booked_time_asks_for_the_new_day(missed, client, engine, sf):
    customer = missed()
    phone = Phone(client, engine, customer.id)
    engine.calls.ring(customer.id, "desk")
    assert phone.answer() == "listen"
    assert any("that time has passed" in line for line in phone.said) and "day" in phone.said[-1], phone.said
    phone.say("monday evening")
    phone.say("yes")
    assert len(customer.bookings) == 2 and customer.now.state == "resolved"


def test_a_call_for_a_case_that_waited_for_the_team_asks_too(missed, client, engine):
    customer = missed("te").ends_with("booked_day_passed")
    phone = Phone(client, engine, customer.id)
    engine.calls.ring(customer.id, "desk")
    assert phone.answer() == "listen"
    phone.say(WHICH_DAY["te"])
    assert customer.now.state == "collecting", phone.said


def test_the_order_page_offers_a_new_time(settings, sf, clock, transport):
    clock.set(FRIDAY)
    client = TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport))
    cid, desk, _, send = practice_chat(client, "CUSTOMER_NOT_REACHABLE", "en")
    send("tomorrow evening")
    send("yes")

    def order():
        [one] = [o for o in client.get("/api/preview/orders", headers=desk).json()["orders"] if o["id"] == cid]
        return one

    assert (order()["delivery"]["state"], "reattempt" in order()["changes"]) == ("booked", False)
    clock.set(SUNDAY)
    assert (order()["delivery"]["state"], "reattempt" in order()["changes"], len(order()["days"])) == ("late", True, 3)
    body = {"change": "reattempt", "date": "2027-01-12", "slot": "morning", "language": "en"}
    made = client.post(f"/api/preview/orders/{order()['awb']}/changes", headers=desk, json=body)
    assert made.status_code == 200, made.text
    assert (order()["delivery"]["state"], order()["delivery"]["date"], "reattempt" in order()["changes"]) == ("booked", "2027-01-12", False)
    assert client.post(f"/api/preview/orders/{order()['awb']}/changes", headers=desk, json=body).status_code == 409


def test_the_desk_books_again_and_shows_both(missed, client):
    customer = missed().ends_with("requested_agent")
    case = client.get("/api/ops/conversations/" + customer.id, headers=OPS).json()
    assert "reattempt" in case["desk"]["actions"] and case["brief"]["open"] == "a day and a time"
    made = client.post(
        f"/api/ops/conversations/{customer.id}/resolve", headers=OPS,
        json={"action": "reattempt", "customer_agreed": True, "date": "2027-01-11", "slot": "morning"},
    )
    assert made.status_code == 200, made.text
    case = client.get("/api/ops/conversations/" + customer.id, headers=OPS).json()
    assert [a["status"] for a in case["actions"]] == ["lapsed", "verified"] and "reattempt" not in case["desk"]["actions"]


def test_the_record_and_the_totals(missed, engine, sf):
    customer = missed()
    customer.says("monday evening", "yes")
    with sf() as session:
        conv = session.get(Conversation, customer.id)
        kinds = session.scalars(select(Event.kind).where(Event.conversation_id == customer.id)).all()
        old, new = session.scalars(select(Action).where(Action.conversation_id == customer.id).order_by(Action.created_at)).all()
        totals = metrics.totals(session, Conversation.id == customer.id)
    assert kinds.count("booking.lapsed") == 1
    assert (totals["verified_reattempts"], totals["writes"]["verified"]) == (1, 2)
    first, second = proof.of(engine, conv, old.id), proof.of(engine, conv, new.id)
    assert (first["verdict"], second["verdict"]) == ("lapsed", "matches")
    assert "passed without a delivery" in first["says"]


def test_a_delivery_reported_late_is_still_found(missed, engine, fake, tenant_key, sf):
    customer = missed()
    customer.says("it did not come")
    fake._tenants[tenant_key].shipments[customer.awb]["status"] = "DELIVERED"
    outcomes.collect(engine)
    with sf() as session:
        assert session.get(Ndr, customer.now.ndr_pk).tms_status == "DELIVERED"


def test_what_the_model_is_told_about_a_passed_booking(missed, engine, sf):
    from relay.conversation import situation
    customer = missed()
    with sf() as session:
        conv = session.get(Conversation, customer.id)
        said = situation.describe(conv, session.get(Ndr, conv.ndr_pk), engine._booking(session, conv), ist_now(engine.clock))
    assert "was booked for Saturday evening, but that time has passed" in said
