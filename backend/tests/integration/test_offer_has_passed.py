"""A customer who comes back when the offered or the booked day has passed. Relay never offers that
day again, and never speaks of a past delivery as if it were still coming."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from relay.conversation import languages, templates
from relay.core.clock import IST, ist_now
from relay.db.models import Action, Conversation, Message, Ndr
from relay.ops.chat import delivery
from tests.support.factories import say, seed_ndr, start

FIRST = datetime(2027, 1, 8, 9, 30, tzinfo=IST)  # a Friday
BACK = {
    "the same evening": datetime(2027, 1, 8, 19, 0, tzinfo=IST),
    "the evening after": datetime(2027, 1, 9, 19, 0, tzinfo=IST),
    "on Sunday": datetime(2027, 1, 10, 11, 0, tzinfo=IST),
    "three weeks later": datetime(2027, 1, 29, 11, 0, tzinfo=IST),
}
ASKED = ["today any time", "tomorrow any time", "tomorrow evening", "today afternoon"]
WRITES = ["hello", "where is my order", "ok any time", "evening", "no", "no, evening", "fast", "my cousin was here", "asdf qwer zxcv", "how much to pay"]


def _day(asked: str) -> str:
    return "Fri, 8 Jan" if asked.startswith("today") else "Sat, 9 Jan"


def _begun(client, fake, tenant_key, clock, asked):
    clock.set(FIRST)
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    [offer] = say(client, cid, asked)
    assert _day(asked) in offer and "YES" in offer
    return cid


@pytest.mark.parametrize("asked, back", [
    (asked, back) for asked in ASKED for back in BACK if asked.startswith("today") or back != "the same evening"
])
def test_a_day_that_has_passed_is_not_offered_again(client, fake, tenant_key, clock, asked, back):
    for text in WRITES:
        cid = _begun(client, fake, tenant_key, clock, asked)
        clock.set(BACK[back])
        reply = " ".join(say(client, cid, text))
        assert reply and _day(asked) not in reply, f"{text!r} -> {reply!r}"


def test_a_remark_with_a_not_in_it_is_no_answer_to_the_old_offer(client, fake, tenant_key, clock):
    for text in ("usne call nahi kiya", "कूरियर वाले ने मुझे फोन नहीं किया", "not my fault", "delivery boy ne phone nahi kiya, mera number 98123 45670 hai"):
        cid = _begun(client, fake, tenant_key, clock, "tomorrow evening")
        clock.set(FIRST + timedelta(hours=75))
        reply = " ".join(say(client, cid, text))
        assert reply and not any(day in reply for day in ("9 Jan", "9 जनवरी")), f"{text!r} -> {reply!r}"


@pytest.mark.parametrize("asked", ASKED)
def test_a_late_yes_says_that_the_day_is_over_and_books_nothing(client, fake, tenant_key, clock, asked):
    cid = _begun(client, fake, tenant_key, clock, asked)
    clock.set(BACK["on Sunday"])
    [reply] = say(client, cid, "yes")
    assert reply.startswith("That date has already passed.") and "Mon, 11 Jan" in reply
    [reply] = say(client, cid, "monday evening")
    assert "Mon, 11 Jan (tomorrow), evening" in reply
    [reply] = say(client, cid, "yes")
    assert "booked for Mon, 11 Jan (tomorrow), evening" in reply


def test_the_time_they_chose_is_kept_for_another_day(client, fake, tenant_key, clock):
    cid = _begun(client, fake, tenant_key, clock, "tomorrow evening")
    clock.set(BACK["on Sunday"])
    [reply] = say(client, cid, "monday")
    assert "Mon, 11 Jan (tomorrow), evening" in reply and "YES" in reply


def test_todays_later_time_is_offered_when_the_first_has_started(client, fake, tenant_key, clock):
    cid = _begun(client, fake, tenant_key, clock, "today afternoon")
    clock.set(FIRST.replace(hour=13))
    [reply] = say(client, cid, "hello")
    assert reply.endswith("On Fri, 8 Jan (today) only evening is still open. Shall we deliver then?")


def test_an_offer_that_still_stands_is_repeated(client, fake, tenant_key, clock):
    cid = _begun(client, fake, tenant_key, clock, "tomorrow evening")
    clock.set(FIRST + timedelta(hours=10))
    [reply] = say(client, cid, "hello")
    assert "Sat, 9 Jan (tomorrow), evening" in reply and "YES" in reply


def test_the_reminder_does_not_offer_a_day_that_has_passed(engine, client, fake, tenant_key, sf, clock):
    cid = _begun(client, fake, tenant_key, clock, "today any time")
    clock.set(BACK["the evening after"])
    engine.maintain()
    with sf() as db:
        said = db.scalars(select(Message).where(Message.conversation_id == cid, Message.actor == "bot").order_by(Message.id.desc())).first()
        assert said.template == "reminder" and "8 Jan" not in said.text
        assert db.get(Conversation, cid).proposal_date is None


BOOKED = "Your re-delivery was booked for Sat, 9 Jan, evening, and that time has passed."


def _booked(client, fake, tenant_key, clock, back, language="en"):
    clock.set(FIRST)
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language=language)["awb"])
    say(client, cid, "tomorrow evening")
    [done] = say(client, cid, "yes")
    assert done.startswith("Done.")
    clock.set(BACK[back])
    return cid


@pytest.mark.parametrize("text", [
    "when will it come", "where is my order", "it did not come", "nobody came", "monday evening", "evening", "deliver it again",
    "can you change it", "still waiting", "no", "i never got it", "did it come?",
])
def test_after_the_booked_day_a_person_takes_over(client, fake, tenant_key, sf, clock, text):
    cid = _booked(client, fake, tenant_key, clock, "on Sunday")
    reply = " ".join(say(client, cid, text))
    assert reply == f"{BOOKED} Our delivery team has your message and will reply here."
    with sf() as db:
        conv = db.get(Conversation, cid)
        assert (conv.state, conv.escalation_reason) == ("escalated", "booked_day_passed")
        assert db.scalar(select(func.count()).select_from(Action).where(Action.conversation_id == cid)) == 1  # nothing is booked twice
    again = " ".join(say(client, cid, "when will it come"))
    assert "is booked for" not in again and again != reply and BOOKED in again


@pytest.mark.parametrize("text, reply", [
    ("thanks", "You're welcome."), ("hello", "If you need anything else for this delivery, just write here."),
    ("how much to pay", "Amount to pay at delivery"), ("received it thanks", "You're welcome."),
    ("i got the parcel", "Thanks for letting me know. If you need anything else"), ("mil gaya", "Batane ke liye shukriya."),
])
def test_after_the_booked_day_other_messages_are_answered_as_before(client, fake, tenant_key, sf, clock, text, reply):
    cid = _booked(client, fake, tenant_key, clock, "on Sunday")
    assert reply in " ".join(say(client, cid, text))
    with sf() as db:
        assert db.get(Conversation, cid).state == "resolved"


def test_on_the_booked_day_the_booking_still_stands(client, fake, tenant_key, clock):
    cid = _booked(client, fake, tenant_key, clock, "the evening after")
    assert "is booked for Sat, 9 Jan (today), evening" in " ".join(say(client, cid, "when will it come"))


@pytest.mark.parametrize("language", languages.supported())
def test_every_language_can_say_that_the_time_has_passed(clock, language):
    clock.set(BACK["on Sunday"])
    text = templates.render("was_booked", language, ist_now(clock), date=datetime(2027, 1, 9).date(), slot="evening")
    assert "9" in text and "{" not in text and text != templates.render("already_booked", language, ist_now(clock), date=datetime(2027, 1, 9).date(), slot="evening")


@pytest.mark.parametrize("language, came, did_not", [
    ("ta", "கிடைச்சிடுச்சு", "இன்னும் வரல"), ("hi", "पार्सल मिल गया", "पार्सल नहीं मिला"), ("hinglish", "parcel mil gaya", "abhi tak nahi mila"),
    ("te", "పార్సెల్ వచ్చింది", "ఇంకా రాలేదు"), ("kn", "ಪಾರ್ಸೆಲ್ ಬಂತು", "ಇನ್ನೂ ಬಂದಿಲ್ಲ"), ("ml", "പാർസൽ കിട്ടി", "ഇതുവരെ കിട്ടിയില്ല"),
    ("mr", "पार्सल मिळाले", "अजून मिळाले नाही"), ("gu", "પાર્સલ મળી ગયું", "હજી મળ્યું નથી"), ("bn", "পার্সেল পেয়ে গেছি", "এখনও পাইনি"),
    ("as", "পাৰ্চেল পালোঁ", "এতিয়াও পোৱা নাই"), ("or", "ପାର୍ସଲ ମିଳିଗଲା", "ଏପର୍ଯ୍ୟନ୍ତ ମିଳିନାହିଁ"), ("pa", "ਪਾਰਸਲ ਮਿਲ ਗਿਆ", "ਅਜੇ ਨਹੀਂ ਮਿਲਿਆ"),
    ("ur", "پارسل مل گیا", "ابھی تک نہیں ملا"),
])
def test_it_came_and_it_did_not_come_in_every_language(client, fake, tenant_key, sf, clock, language, came, did_not):
    for text, state in ((came, "resolved"), (did_not, "escalated")):
        clock.set(FIRST)
        cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language=language)["awb"])
        say(client, cid, "9 january evening")
        say(client, cid, "yes")
        clock.set(BACK["on Sunday"])
        reply = " ".join(say(client, cid, text))
        with sf() as db:
            assert db.get(Conversation, cid).state == state, (text, reply)


def test_a_return_begun_before_the_booked_day_and_answered_after_it(client, fake, tenant_key, sf, clock):
    clock.set(FIRST)
    for text, state, said in (
        ("no", "escalated", f"{BOOKED} Our delivery team has your message and will reply here."),
        ("hello", "awaiting_confirmation", "Return this parcel to the sender? Reply YES to confirm."),
        ("yes", "resolved", "Your return request is confirmed."),
    ):
        cid = _booked(client, fake, tenant_key, clock, "the same evening")
        [asked] = say(client, cid, "cancel my order")
        assert "is booked for Sat, 9 Jan (tomorrow), evening" in asked
        clock.set(BACK["on Sunday"])
        reply = " ".join(say(client, cid, text))
        assert "is booked for" not in reply and said in reply, (text, reply)
        with sf() as db:
            assert db.get(Conversation, cid).state == state


def test_a_late_yes_to_a_return_that_was_left_goes_to_the_team(engine, client, fake, tenant_key, sf, clock):
    cid = _booked(client, fake, tenant_key, clock, "the same evening")
    say(client, cid, "cancel my order")
    clock.set(BACK["the evening after"])
    engine.maintain()  # nobody answered: the booking stands
    clock.set(BACK["on Sunday"])
    assert " ".join(say(client, cid, "yes do it")) == f"{BOOKED} Our delivery team has your message and will reply here."
    with sf() as db:
        assert db.get(Conversation, cid).escalation_reason == "booked_day_passed"
        assert [a.kind for a in db.scalars(select(Action).where(Action.conversation_id == cid))] == ["reattempt"]


@pytest.mark.parametrize("slot, last_minute", [("morning", (11, 59)), ("afternoon", (15, 59)), ("evening", (19, 59))])
def test_a_booked_time_is_over_when_its_part_of_the_day_ends(client, fake, tenant_key, sf, clock, slot, last_minute):
    clock.set(FIRST)
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, f"tomorrow {slot}")
    say(client, cid, "yes")
    end = datetime(2027, 1, 9, *last_minute, tzinfo=IST)
    clock.set(end)
    assert " ".join(say(client, cid, "where is my order")) == f"Your re-delivery is booked for Sat, 9 Jan (today), {slot}."
    clock.set(end + timedelta(minutes=1))
    assert " ".join(say(client, cid, "where is my order")) == (
        f"Your re-delivery was booked for Sat, 9 Jan (today), {slot}, and that time has passed. "
        "Our delivery team has your message and will reply here."
    )
    with sf() as db:
        assert db.get(Conversation, cid).escalation_reason == "booked_day_passed"


@pytest.mark.parametrize("text", ["i got the parcel", "mil gaya", "received it"])
def test_a_parcel_that_came_on_the_booked_day_is_thanked(client, fake, tenant_key, sf, clock, text):
    clock.set(FIRST)
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "tomorrow morning")
    say(client, cid, "yes")
    clock.set(datetime(2027, 1, 9, 10, 40, tzinfo=IST))
    reply = " ".join(say(client, cid, text))
    assert "is booked for" not in reply and reply.startswith(("Thanks for letting me know.", "Batane ke liye shukriya."))
    with sf() as db:
        assert db.get(Conversation, cid).state == "resolved"


def test_the_order_page_does_not_say_arriving_after_the_booked_time(engine, client, fake, tenant_key, sf, clock):
    clock.set(FIRST)
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "tomorrow morning")
    say(client, cid, "yes")

    def shown():
        with sf() as db:
            conv = db.get(Conversation, cid)
            actions = db.scalars(select(Action).where(Action.conversation_id == cid)).all()
            return delivery(db.get(Ndr, conv.ndr_pk), list(actions), ist_now(clock))

    clock.set(datetime(2027, 1, 9, 11, 59, tzinfo=IST))
    assert (shown()["state"], shown()["date"], shown()["slot"]) == ("booked", "2027-01-09", "morning")
    clock.set(datetime(2027, 1, 9, 12, 0, tzinfo=IST))
    assert (shown()["state"], shown()["date"], shown()["slot"]) == ("late", "2027-01-09", "morning")
