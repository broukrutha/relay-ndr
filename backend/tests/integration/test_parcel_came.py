"""The customer says that the parcel came, though the TMS says it was not delivered. Relay thanks
them and lets the team check. It never offers a new delivery for a parcel they already have."""

from __future__ import annotations

from datetime import datetime

import pytest

from relay.conversation import model
from relay.conversation.nlu import parse
from relay.conversation.questions import came
from relay.core.clock import IST, ist_now
from relay.db.models import Conversation
from tests.support.factories import say, seed_ndr, start

NOW = datetime(2027, 1, 8, 9, 30, tzinfo=IST)
CAME = [
    ("en", "i got the parcel"), ("en", "it came"), ("en", "received it"), ("en", "already received"), ("en", "Already delivered"),
    ("en", "my neighbour received it yesterday"), ("en", "i got it yesterday"), ("en", "parcel arrived just now, thanks"), ("en", "yes i have received my order"),
    ("en", "already recieved"), ("en", "i have the parcel"), ("en", "parcel is with me"), ("en", "they delivered it yesterday"),
    ("hinglish", "mil gaya"), ("hinglish", "parcel mil gaya kal hi"), ("hinglish", "mujhe kal hi mil gaya"), ("hinglish", "order aa gaya bhai"),
    ("hi", "कल ही मिल गया"), ("hi", "पार्सल आ गया"), ("ta", "எனக்கு கிடைச்சிடுச்சு"), ("ta", "parcel vandhuduchu"), ("te", "పార్సిల్ వచ్చింది"), ("te", "naaku ninna vachindi"),
    ("kn", "ನನಗೆ ಸಿಕ್ಕಿತು"), ("ml", "എനിക്ക് കിട്ടി"), ("mr", "मला मिळाले"), ("gu", "મને મળી ગયું"), ("bn", "আমি পেয়ে গেছি"), ("pa", "ਮੈਨੂੰ ਮਿਲ ਗਿਆ"),
    ("en", "i got it last night"), ("en", "i received it on monday"), ("en", "received it two days ago"), ("en", "i got my parcel last week"),
    ("en", "picked it up from the hub"), ("en", "i collected the parcel yesterday evening"), ("en", "my roommate already collected the box"),
    ("hinglish", "saaman to parso hi le liya humne"), ("hinglish", "parso mil gaya tha"), ("hinglish", "kal raat ko mil gaya"), ("hinglish", "somvaar ko mil gaya"),
    ("hi", "परसों मिल गया"), ("te", "monna vachindi"), ("ta", "mundha naal vandhuduchu"), ("kn", "monne banthu"), ("ml", "minjannu kitti"), ("mr", "parva milale"),
    ("bn", "porshu peye gechi"), ("gu", "parmdivse mali gayu"), ("pa", "parson mil gaya"),
    ("or", "ମିଳିଗଲା"), ("as", "মই পাই গ'লোঁ"), ("ur", "مجھے مل گیا"),
]
SOMETHING_ELSE = [
    ("en", "i don't have the parcel"), ("en", "do you have the parcel"), ("en", "i got the wrong parcel"), ("en", "ok got it"), ("en", "got it"), ("en", "got it, thanks"), ("en", "i didn't get the parcel"), ("en", "has it arrived"), ("en", "it never came"),
    ("en", "received your message"), ("en", "otp came"), ("en", "deliver it before my brother came"), ("en", "want my order delivered"),
    ("en", "it came damaged"), ("en", "it came but the box is open"), ("hinglish", "message mil gaya"), ("hinglish", "parcel aa gaya kya"), ("hinglish", "main ghar aa gaya"),
    ("hinglish", "paisa mil gaya"), ("hinglish", "nahi mila"), ("hinglish", "abhi tak nahi aaya"), ("te", "phone vachindi"), ("te", "raledu"), ("ta", "varala"),
    ("en", "you can collect it"), ("en", "who collected it"), ("en", "nobody came last night"), ("en", "collect it from my office"),
    ("hinglish", "parso shaam ko aana"), ("hinglish", "main parso aa gaya tha ghar"), ("hinglish", "kal raat ko aana"),
    ("en", "he came when i was out"), ("en", "delivery boy came and went"),
]


@pytest.mark.parametrize(("language", "text"), CAME)
def test_a_parcel_that_came_is_understood(language, text):
    assert came(parse(text, NOW, language))


@pytest.mark.parametrize(("language", "text"), SOMETHING_ELSE)
def test_other_things_that_came_are_not_the_parcel(language, text):
    assert not came(parse(text, NOW, language))


@pytest.mark.parametrize(("language", "text"), [CAME[0], CAME[1], CAME[11], CAME[19]])
@pytest.mark.parametrize("before", [[], ["9 january evening"], ["9 january evening", "yes"], ["please return it"]], ids=["new", "offered", "booked", "return"])
def test_relay_thanks_them_and_the_team_checks(client, fake, tenant_key, sf, clock, before, language, text):
    clock.set(NOW)
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    for line in before:
        say(client, cid, line)
    booked = len(fake.bookings(tenant_key))
    reply = " ".join(say(client, cid, text))
    with sf() as db:
        conv = db.get(Conversation, cid)
        assert (conv.state, conv.escalation_reason) == ("escalated", "says_arrived")
        if conv.language == "en":
            assert reply == "Thanks for letting me know. I've passed this to our delivery team. They will reply to you here."
    for more in ("ok", "hello"):
        assert "book" not in " ".join(say(client, cid, more)).lower()
    assert len(fake.bookings(tenant_key)) == booked


def test_who_already_waits_for_the_team_is_thanked_too(client, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "i want to talk to a person")
    assert say(client, cid, "i got the parcel") == ["Thanks for letting me know. I've added this for our delivery team too. Their reply will come here."]


def test_a_customer_who_has_it_after_all_no_reply_reminds_nobody(client, engine, fake, tenant_key, sf, clock):
    clock.set(NOW)
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    before = len(say(client, cid, "it came"))
    clock.advance(minutes=200)
    engine.maintain()
    with sf() as db:
        assert db.get(Conversation, cid).escalation_reason == "says_arrived"
    assert before == 1


def test_the_model_can_say_that_it_came():
    assert came(parse(model.SAYS["has_it"], NOW, "en"))


def test_last_night_is_not_a_wish_for_the_night():
    for text in ("your guy called me last night", "i got it last night", "my roommate already took the box from your guy last night"):
        parsed = parse(text, NOW, "en")
        assert not parsed.slot_unavailable and not parsed.has_fields, text
    assert parse("come tomorrow night", NOW, "en").slot_unavailable


def test_a_day_in_the_same_message_is_still_a_wish(client, fake, tenant_key, clock):
    clock.set(NOW)
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    assert "Sat, 9 Jan (tomorrow), evening" in " ".join(say(client, cid, "it came when i was out, bring it tomorrow evening"))
    assert ist_now(clock).date() == NOW.date()
