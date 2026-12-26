"""Intent guards on synthetic phrasings. A date or slot in the message outranks
ambiguous refusal, frustration and off-topic words, so a request that also
names a delivery time is booked rather than refused, closed or redirected."""

from __future__ import annotations

from datetime import datetime

import pytest

from relay.conversation.intents import intent
from relay.conversation.nlu import parse
from relay.core.clock import IST

NOW = datetime(2027, 1, 8, 10, 30, tzinfo=IST)  # Friday


def classify(text: str) -> str | None:
    """What the engine sees: the guard, or a booking when only fields are given."""
    parsed = parse(text, NOW)
    found = intent(parsed)
    # The customer wants the parcel: with a day it is simply a new attempt.
    return "reattempt" if parsed.has_fields and found in (None, "recognised") else found


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # "come back" is not "send back"
        ("Main bahar tha, kal wapas aaunga, kal shaam ko bhej do", "reattempt"),
        ("मैं कल वापस आऊंगा, कल शाम को भेज दो", "reattempt"),
        # changing a slot is not cancelling the order
        ("cancel the evening slot, make it tomorrow morning", "reattempt"),
        ("please don't cancel, deliver tomorrow", "reattempt"),
        # frustration plus a concrete request is still a request
        ("This is nonsense, I was home all day. Deliver tomorrow morning", "reattempt"),
        ("no online payment, I will pay cash tomorrow", "reattempt"),
        # payment questions
        ("abhi payment nahi kiya, online kar sakta hoon?", "prepaid"),
        ("I dont want to pay cash, send me a payment link", "prepaid"),
        ("pay online", "prepaid"),
        # an address correction that says "match"
        ("The pincode does not match my area, correct one is 560034", "address"),
        ("my address is wrong", "address"),
        # genuine refusals
        ("I never ordered this, return it", "rto"),
        ("maine order nahi kiya", "rto"),
        ("मैंने ऑर्डर नहीं किया", "rto"),
        ("I don't want it", "rto"),
        ("nahi chahiye", "rto"),
        ("cancel", "rto"),
        ("वापस भेज दो", "rto"),
        ("मुझे यह नहीं चाहिए", "rto"),
        ("எனக்கு வேண்டாம்", "rto"),
        ("திருப்பி அனுப்புங்கள்", "rto"),
        ("ஆர்டர் செய்யவில்லை", "rto"),
        # guards
        ("you idiots", "close_politely"),
        ("useless people", "close_politely"),
        ("give me a refund", "no_promise"),
        ("who won the cricket match yesterday?", "redirect"),
        ("what's the score", "redirect"),
        ("tell me a joke", "redirect"),
        ("talk to a human", "handoff"),
        ("please call me", "handoff"),
        ("kal subah", "reattempt"),
        # the customer's own phone is not phone shopping (unreachable is the largest NDR class)
        ("Phone off tha, kal subah best rahega", "reattempt"),
        ("my phone was dead, tomorrow evening is best", "reattempt"),
        ("kal shaam aana, phone pe bata dena", "reattempt"),
        ("Which phone should I buy?", "redirect"),
        ("best phone under 20000 bata do", "redirect"),
        # asking the rider to ring ahead is a delivery instruction, not a hand-off
        ("Please call before coming, tomorrow morning", "reattempt"),
        ("kal subah aana, aane se pehle call karna", "reattempt"),
        # "chahiye nahi" is a refusal in either word order
        ("Mujhe ye chahiye nahi, wapas bhej do", "rto"),
        ("mujhe chahiye nahi", "rto"),
    ],
)
def test_intent(text, expected):
    assert classify(text) == expected


@pytest.mark.parametrize(
    "text",
    ["my son ordered it by mistake", "bete ne galti se order kar diya", "बेटे ने गलती से ऑर्डर कर दिया", "என் பையன் தெரியாம ஆர்டர் பண்ணிட்டான்"],
)
def test_an_order_made_by_mistake_goes_back(text):
    assert classify(text) == "rto"


def test_the_next_day_counts_from_the_day_they_name():
    parsed = parse("we are back on Sunday, the next day is fine", NOW, "en")
    assert parsed.date.isoformat() == "2027-01-11"


def test_abuse_closes_even_with_a_date():
    assert classify("you idiots, come tomorrow morning") == "close_politely"


@pytest.mark.parametrize(
    "text",
    ["don't cancel my order", "please don't return it", "order cancel mat karo", "मैंने मना नहीं किया", "ஆர்டர் கேன்சல் பண்ணாதீங்க",
     "my wife ordered it", "mere bhai ne order kiya tha"],
)
def test_wanting_the_parcel_is_never_read_as_a_return(text):
    assert classify(text) == "recognised"


@pytest.mark.parametrize("text", ["weather kaisa hai", "वैसे आज मौसम कैसा रहेगा?", "இன்னைக்கு மழை வருமா?"])
def test_weather_talk_is_off_topic(text):
    assert classify(text) == "redirect"


@pytest.mark.parametrize(
    "text",
    [
        "Can a person help me?", "I'm travelling. Can a person help me?", "can someone help me please",
        "are you a bot? I want a person", "is anyone there who can help", "can I talk to your team",
        "someone from your side should talk to me", "mujhe agent chahiye", "koi madad karega?",
        "koi aadmi hai kya baat karne ke liye", "मुझे एजेंट चाहिए", "कोई व्यक्ति मदद कर सकता है?",
        "ஒரு நபர் உதவ முடியுமா?", "மனிதரிடம் பேச வேண்டும்",
    ],
)
def test_asking_for_a_person_is_heard(text):
    assert classify(text) == "handoff"


@pytest.mark.parametrize(
    "text",
    [
        "someone will be home tomorrow", "give it to the person at the desk", "leave it with the security person",
        "can someone else receive it tomorrow evening", "any person at home can take it", "I will be there in person",
        "the delivery person did not call me", "the delivery person was rude, send someone else tomorrow",
        "the person who came was not helpful, tomorrow morning", "can you help me with the address",
        "koi ghar pe hoga kal shaam", "कल शाम कोई घर पर होगा",
    ],
)
def test_mentioning_a_person_is_not_asking_for_one(text):
    assert classify(text) != "handoff"
