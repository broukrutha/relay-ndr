"""DIGIPIN: India Post's published examples, and what customers send. Invented positions."""

from __future__ import annotations

import random

import pytest

from relay.conversation.model import shareable
from relay.core import place
from relay.core.privacy import local_voice_only, redact


def test_the_published_examples():
    """From the tests in India Post's own repository."""
    assert place.digipin(13.11179621, 80.20264269) == "4T396F42L7"
    assert place.position("4P3JK852C9") == pytest.approx((12.971601, 77.594584), abs=2e-6)


def test_there_and_back_stays_within_the_square():
    pick = random.Random(7)
    for _ in range(500):
        lat, lon = pick.uniform(place.SOUTH, place.NORTH), pick.uniform(place.WEST, place.EAST)
        back = place.position(place.digipin(lat, lon))
        assert back == pytest.approx((lat, lon), abs=2.1e-5)  # half a square: about 2 metres
    assert place.digipin(place.NORTH, place.EAST) and place.digipin(51.5, -0.12) is None


HERE = place.digipin(12.9716, 77.5946)


@pytest.mark.parametrize(
    "text",
    [
        "📍 12.971600, 77.594600", "12.9716, 77.5946", "https://maps.google.com/?q=12.9716,77.5946", "https://www.google.com/maps/@12.9716,77.5946,17z",
        "https://www.google.com/maps/search/12.9716,+77.5946", "https://www.google.com/maps?q=12.9716%2C77.5946", "geo:12.9716,77.5946",
        "https://www.google.com/maps/place/X/@13.05,77.61,14z/data=!4m2!3d12.9716!4d77.5946",
    ],
)  # fmt: skip
def test_a_shared_position_or_map_link_names_the_place(text):
    assert place.find(text) == (HERE, "", False)
    assert place.find(f"Flat 7, Rose Lane, {text}")[:2] == (HERE, "Flat 7, Rose Lane")


@pytest.mark.parametrize("text", ["DIGIPIN 4T396F42L7", "digipin: 4t3-96f-42l7", "digipin is 4T3 96F4 2L7", "4T3-96F-42L7", "4T3 96F4 2L7", "mera digi pin hai 4T396F42L7"])
def test_a_typed_digipin(text):
    assert place.find(text)[0] == "4T396F42L7"


@pytest.mark.parametrize(
    "text", ["Flat 7, Rose Lane, 560034", "98765 43210", "call 987-654-3210", "order DLV4T396F42L7", "₹1,249.00, 2 items", "12.30, 4.45", "4T396F42L7", "kal 5.30 baje"]
)
def test_other_numbers_are_no_place(text):
    assert place.find(text) == (None, text, False)


def test_a_short_link_cannot_be_read_and_is_no_address():
    assert place.find("Flat 7, https://maps.app.goo.gl/AbC123xyz") == (None, "Flat 7", True)
    assert place.find("51.5074, -0.1278")[:2] == (None, "")  # outside India


def test_the_place_travels_behind_the_landmark():
    fields = {"line1": "Flat 7", "landmark": "behind the bank", "city": "Testpur", "pincode": "560034"}
    assert place.as_sent(fields) == fields
    assert place.as_sent({**fields, "digipin": HERE}) == {**fields, "landmark": f"behind the bank, DIGIPIN {HERE}"}


@pytest.mark.parametrize("text", ["📍 12.971600, 77.594600", f"my DIGIPIN is {HERE}", "I am here https://maps.app.goo.gl/AbC123xyz", "https://www.google.com/maps/@12.9716,77.5946,17z"])
def test_no_language_model_sees_a_place(text):
    seen = str(shareable(text))
    assert not any(part in seen for part in ("12.97", "9716", "77.59", HERE, "AbC123xyz", "abc123xyz"))


def test_a_place_is_personal_data():
    for text in ("📍 12.971600, 77.594600", f"Flat 7, DIGIPIN {HERE}", "at 12.9716,77.5946"):
        assert "9716" not in redact(text) and HERE not in redact(text)
        assert local_voice_only("bot", "greeting", text)
