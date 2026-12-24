"""Answers as speech recognition writes them: full stops, native scripts, and
English words ("yes", "tomorrow morning") in the letters of the language."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from relay.conversation.nlu import parse
from relay.core.clock import IST

SPOKEN = json.loads((Path(__file__).parent.parent / "data" / "spoken_answers.json").read_text(encoding="utf-8"))
THURSDAY = datetime(2026, 12, 24, 9, 0, tzinfo=IST)


def _read(text: str, language: str) -> str:
    parsed = parse(text, THURSDAY, language)
    if parsed.stop:
        return "stop"
    if parsed.yes != parsed.no:
        return "yes" if parsed.yes else "no"
    return " ".join(str(part) for part in (parsed.date and parsed.date.day, parsed.slot) if part)


@pytest.mark.parametrize("language", SPOKEN)
def test_spoken_answers(language):
    wrong = [
        (text, meaning, got)
        for meaning, texts in SPOKEN[language].items()
        for text in texts
        if (got := _read(text, language)) != meaning
    ]
    assert wrong == []


@pytest.mark.parametrize(
    "text, day",
    [("on the twenty sixth", 26), ("twenty-six December", 26), ("छब्बीस तारीख को", 26), ("chhabbees tarikh ko", 26), ("पच्चीस को", 25)],
)
def test_the_day_of_the_month_in_words(text, day):
    assert parse(text, THURSDAY, "hi").date.day == day


def test_other_number_words_keep_their_meaning():
    assert parse("second half tomorrow", THURSDAY, "en").slot == "afternoon"
    assert parse("house number twenty two, near the school", THURSDAY, "en").date is None
