"""Intent guards on synthetic phrasings. A date or slot in the message outranks
ambiguous refusal, frustration and off-topic words, so a request that also
names a delivery time is booked rather than refused, closed or redirected."""

from __future__ import annotations

from datetime import datetime

import pytest

from relay.conversation import recovery
from relay.conversation.nlu import parse
from relay.core.clock import IST

NOW = datetime(2027, 1, 8, 10, 30, tzinfo=IST)  # Friday


def classify(text: str) -> str | None:
    """What the engine sees: the guard, or a booking when only fields are given."""
    fields = parse(text, NOW).has_fields
    return recovery.intent(text, has_fields=fields) or ("reattempt" if fields else None)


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


def test_abuse_closes_even_with_a_date():
    assert classify("you idiots, come tomorrow morning") == "close_politely"


def test_keep_order_without_a_date_is_a_redirect():
    assert classify("don't cancel my order") == "redirect"


def test_an_unknown_city_is_asked_for_on_its_own():
    """No city on the NDR: ask only for the city, then take the short answer."""
    fields, missing = recovery.address_fields("Flat 9, Example Road, near Central Park, 560001", {}, None)
    assert missing == "city" and fields["line1"] == "Flat 9, Example Road"
    fields, missing = recovery.address_fields("Bengaluru", fields, None)
    assert missing is None and fields["city"] == "Bengaluru" and fields["pincode"] == "560001"
