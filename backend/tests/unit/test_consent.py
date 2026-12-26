"""Only a plain yes changes a shipment. The same replies go through the whole
engine in tests/integration/test_confirmations.py."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from relay.conversation import consent, languages
from relay.conversation.nlu import parse
from relay.core.clock import IST
from tests.support.confirmations import KINDS, replies

NOW = datetime(2026, 12, 23, 7, 30, tzinfo=IST)
YES = {
    "en": "yes", "hinglish": "haan", "hi": "हाँ", "ta": "ஆமா", "te": "అవును", "kn": "ಹೌದು", "ml": "അതെ", "mr": "हो", "gu": "હા",
    "bn": "হ্যাঁ", "as": "হয়", "pa": "ਹਾਂ", "or": "ହଁ", "ur": "ہاں",
}  # fmt: skip


@pytest.mark.parametrize("kind", KINDS)
def test_replies_that_are_a_plain_yes_and_replies_that_are_not(kind):
    wrong = []
    for reply in replies():
        if kind in reply.kinds and consent.agrees(parse(reply.text, NOW, reply.language), kind) != reply.agrees:
            # A day or a slot other than the offered one is compared by the engine, not here.
            if reply.agrees or not parse(reply.text, NOW, reply.language).has_fields:
                wrong.append((reply.language, reply.text))
    assert wrong == []


@pytest.mark.parametrize("language", languages.supported())
@pytest.mark.parametrize("kind", KINDS)
def test_one_unknown_word_beside_the_yes_is_enough_to_ask_again(language, kind):
    yes = YES[language]
    assert consent.agrees(parse(yes, NOW, language), kind)
    for word in ("zorblat", "ब्लोरप", "பிளோரப்பு"):
        for text in (f"{yes} {word}", f"{word} {yes}", f"{yes}, {word}, {yes}"):
            assert not consent.agrees(parse(text, NOW, language), kind), text


def test_a_yes_in_front_of_an_everyday_message_is_not_a_yes():
    """1,357 things customers say, each with a yes in front. Only thanks, notes
    for the delivery person and the change itself may still agree."""
    may = {
        "reattempt": {"thanks", "noted", "ask", "friday evening", "? evening", "friday ?"},
        "address": {"thanks", "noted"},
        "prepaid": {"thanks"},
        "rto": {"thanks", "return"},
    }
    checked, wrong = 0, []
    data = Path(__file__).parents[1] / "data" / "everyday_messages.txt"
    for line in data.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        language, text, reading, _ = (part.strip() for part in line.split("|"))
        parsed = parse(f"{YES[language]}, {text}", NOW, language)
        checked += 1
        for kind in KINDS:
            if kind != "reattempt" and parsed.has_fields:
                continue  # another day: the engine offers that
            if kind == "reattempt" and parsed.has_fields and reading not in may[kind]:
                continue  # another day or slot than the offered one: compared by the engine
            if consent.agrees(parsed, kind) and reading not in may[kind]:
                wrong.append((kind, language, text, reading))
    assert checked > 1300
    assert wrong == []


@pytest.mark.parametrize("text", ["yes 🤔", "ok 🙄", "yes 😡", "haan 😕"])
def test_a_doubtful_face_is_not_a_yes(text):
    assert not any(consent.agrees(parse(text, NOW, "en"), kind) for kind in KINDS)


@pytest.mark.parametrize("text", ["yes 😊", "ok 👍", "haan 🙏", "yes ❤️"])
def test_a_friendly_one_is(text):
    assert all(consent.agrees(parse(text, NOW, "en"), kind) for kind in KINDS)


@pytest.mark.parametrize(
    ("kind", "language", "text", "agrees"),
    [
        ("prepaid", "en", "yes, send it", True),
        ("prepaid", "en", "yes send me the link", True),
        ("prepaid", "hinglish", "haan bhejo link", True),
        ("prepaid", "en", "yes, send the parcel", False),  # the parcel is no payment link
        ("prepaid", "en", "yes, send my order again", False),
        ("address", "en", "the address is correct", True),
        ("address", "hinglish", "address sahi hai", True),
        ("address", "hi", "पता सही है", True),
        ("address", "ta", "முகவரி சரியா இருக்கு", True),
        ("address", "en", "the address is not correct", False),
        ("address", "en", "is the address correct?", False),
        ("reattempt", "en", "yes, to the same address", True),
    ],
)
def test_what_belongs_to_a_yes_depends_on_what_was_asked(kind, language, text, agrees):
    assert consent.agrees(parse(text, NOW, language), kind) == agrees
