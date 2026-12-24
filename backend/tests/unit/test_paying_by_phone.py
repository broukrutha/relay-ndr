"""Customers ask to pay by scanning a code or from their phone, in words that
never say "online". Relay offers the prepaid switch, and only for those."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from relay.conversation import intents
from relay.conversation.nlu import detect_language, parse
from relay.core.clock import IST

NOW = datetime(2026, 12, 23, 7, 30, tzinfo=IST)
FILE = Path(__file__).resolve().parents[1] / "data" / "paying_by_phone.txt"
LINES = [[part.strip() for part in line.split("|")] for line in FILE.read_text(encoding="utf-8").splitlines() if line and line[0] != "#"]


@pytest.mark.parametrize("kind", ("pays", "other"))
def test_only_a_wish_to_pay_from_the_phone_offers_the_prepaid_switch(kind):
    lines = [(language, text) for language, wanted, text in LINES if wanted == kind]
    assert len(lines) > 40
    wrong = [(language, text) for language, text in lines if (intents.intent(parse(text, NOW, language)) == "prepaid") != (kind == "pays")]
    assert wrong == []


def test_paise_is_said_in_hindi_too():
    assert detect_language("paise bhej du kya", "hinglish") == "hinglish"
    assert detect_language("kiti paise dyayche", "en") == "mr"
