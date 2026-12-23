"""Reading an address correction: what is kept, what is asked for.

Synthetic addresses only. Every field that reaches the TMS is first read back
to the customer (tests/integration/test_recovery.py)."""

from __future__ import annotations

import pytest

from relay.conversation.address import address_fields

COMPLETE = {"city": "Testpur", "pincode": "560034", "landmark": "Star Bakery"}


@pytest.mark.parametrize(
    "text",
    [
        "Flat 12, Rose Lane, near Star Bakery, 560034",
        "Flat 12, Rose Lane, Star Bakery ke paas, 560034",
        "Flat 12, Rose Lane, Star Bakery के पास, पिन ५६००३४",  # Hindi digits
        "Flat 12, Rose Lane, Star Bakery அருகில், பின் ௫௬௦௦௩௪",  # Tamil digits
        "Flat 12, Rose Lane, near Star Bakery, ౫౬౦౦౩౪",  # Telugu digits
        "Flat 12, Rose Lane, near Star Bakery, ৫৬০০৩৪",  # Bengali digits
        "Flat 12, Rose Lane, near Star Bakery, ۵۶۰۰۳۴",  # Urdu digits
    ],
)
def test_a_complete_address_in_one_message(text):
    fields, missing = address_fields(text, {}, "Testpur")
    assert missing is None
    assert fields == {"line1": "Flat 12, Rose Lane", **COMPLETE}


@pytest.mark.parametrize("pin", ["56003", "५६००३", "௫௬௦௦௩", "5600345"])
def test_a_wrong_length_pin_is_asked_for_again(pin):
    fields, missing = address_fields(f"Flat 12, Rose Lane, near Star Bakery, PIN {pin}", {}, "Testpur")
    assert missing == "pin" and "pincode" not in fields


def test_only_what_is_missing_is_asked_for():
    assert address_fields("Flat 12, Rose Lane, near Star Bakery", {}, "Testpur")[1] == "pin_missing"
    assert address_fields("Flat 12, Rose Lane, 560034", {}, "Testpur")[1] == "landmark"
    assert address_fields("Rose Lane, near Star Bakery, 560034", {}, "Testpur")[1] == "house"
    assert address_fields("Flat 12, Rose Lane, near Star Bakery, 560034", {}, None)[1] == "city"


def test_the_pieces_may_come_one_at_a_time():
    fields, missing = address_fields("Rose Lane, 560034", {}, "Testpur")
    assert missing == "house"
    fields, missing = address_fields("मकान नंबर १२", fields, None)
    assert missing == "landmark"
    fields, missing = address_fields("near Star Bakery", fields, None)
    assert missing is None and fields["pincode"] == "560034" and "Rose Lane" in fields["line1"]


def test_an_unknown_city_is_asked_for_on_its_own():
    """No city on the NDR: ask only for the city, then take the short answer."""
    fields, missing = address_fields("Flat 9, Example Road, near Central Park, 560001", {}, None)
    assert missing == "city" and fields["line1"] == "Flat 9, Example Road"
    fields, missing = address_fields("Bengaluru", fields, None)
    assert missing is None and fields["city"] == "Bengaluru" and fields["pincode"] == "560001"


# Found by the conversation fuzzer: while Relay was collecting an address,
# timing and payment talk ("deliver on the 12th, no cash at home, send the
# link") was kept as the street and echoed back in the confirmation.
@pytest.mark.parametrize(
    "text",
    [
        "kal subah",
        "12 tareekh ko subah bhejna, ghar pe cash nahi, online pay kar dunga, link bhej do",
        "send me the OTP for the payment",
        "tomorrow evening please",
        "why so late?",
        "कल सुबह भेज दो",
        "நாளை காலை அனுப்புங்க",
    ],
)
def test_timing_and_payment_talk_is_not_read_as_an_address(text):
    fields, _ = address_fields(text, {}, "Testpur")
    assert set(fields) == {"city"}


@pytest.mark.parametrize(
    "text,line1",
    [
        ("Flat 3, deliver kal subah", "Flat 3"),
        ("Flat 7, Link Road, Malad West", "Flat 7, Link Road, Malad West"),  # "link" inside a street name
        ("Morning Star Apartments, 4th floor, 560034", "Morning Star Apartments, 4th floor"),
        ("कलकत्ता रोड, मकान 5", "कलकत्ता रोड, मकान 5"),  # "कल" only as a whole word
        ("deliver to Flat 12B, Test Lane 4, 560034", "Flat 12B, Test Lane 4"),
        ("call me on +91 98123 45678, flat 3, rose apartments, 560034", "flat 3, rose apartments"),
    ],
)
def test_address_clauses_survive_next_to_other_talk(text, line1):
    fields, _ = address_fields(text, {}, "Testpur")
    assert fields["line1"] == line1


@pytest.mark.parametrize("city", ["City: New Delhi", "शहर: नई दिल्ली", "நகரம்: சென்னை", "నగరం: హైదరాబాద్"])
def test_labelled_city_replaces_stale_city_without_changing_street(city):
    fields, missing = address_fields(f"Flat 7, City Road, near Test Park, {city}, 110042", {}, "Oldtown")
    assert missing is None
    assert fields["city"] == city.split(": ")[1]
    assert fields["line1"] == "Flat 7, City Road"
    assert fields["landmark"] == "Test Park"


def test_city_correction_after_address_preserves_other_fields():
    old = {**COMPLETE, "line1": "Flat 2, City Road"}
    fields, missing = address_fields("City: New Town", old, old["city"])
    assert missing is None
    assert fields == {**old, "city": "New Town"}
