"""Notes for the person at the door, and days the customer is away, in 14 languages."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest

from relay.conversation import intents, questions, templates
from relay.conversation.languages import supported
from relay.conversation.nlu import parse

NOW = datetime(2026, 12, 23, 13)  # a Wednesday
WED, THU, FRI, SAT = (date(2026, 12, day) for day in (23, 24, 25, 26))
SAID = [
    tuple(part.strip() for part in line.split("|"))
    for line in (Path(__file__).parents[1] / "data" / "delivery_notes.txt").read_text(encoding="utf-8").splitlines()
    if line.strip() and not line.startswith("#")
]


def read(kind: str) -> list[tuple[str, str]]:
    return [(code, text) for code, said, text in SAID if said == kind]


def test_every_language_has_its_examples():
    for kind in ("note", "from", "till", "here"):
        assert {code for code, _ in read(kind)} == {*supported()}


@pytest.mark.parametrize("code, text", read("note"))
def test_a_note_is_not_taken_for_a_day_a_request_or_a_stop(code, text):
    said = parse(text, NOW, code)
    assert questions.topic(said) == "note"
    assert not said.has_fields and not said.stop and intents.intent(said) is None


@pytest.mark.parametrize("code, text", read("from"))
def test_away_from_a_day_rules_out_the_days_after_it_too(code, text):
    said = parse(text, NOW, code)
    assert said.date is None and {THU, FRI, SAT} <= set(said.excludes) and WED not in said.excludes


@pytest.mark.parametrize("code, text", read("till"))
def test_away_until_a_day_rules_out_the_days_before_it_too(code, text):
    said = parse(text, NOW, code)
    assert said.date is None and {WED, THU, FRI} <= set(said.excludes) and SAT not in said.excludes


@pytest.mark.parametrize("code, text", read("here"))
def test_at_home_from_a_day_means_that_day(code, text):
    assert parse(text, NOW, code).date == FRI


@pytest.mark.parametrize("text, days", [("don't come before friday", {WED, THU}), ("not tomorrow", {THU}), ("not until saturday", {WED, THU, FRI, SAT})])
def test_not_before_a_day_leaves_that_day_open(text, days):
    assert set(parse(text, NOW, "en").excludes) == days


@pytest.mark.parametrize("code, text", [
    ("hinglish", "kal se wait kar raha hu"), ("hi", "कल से इंतज़ार कर रहा हूँ"), ("ur", "کل سے انتظار کر رہا ہوں"), ("bn", "কাল থেকে অপেক্ষা করছি"),
    ("pa", "ਕੱਲ੍ਹ ਤੋਂ ਉਡੀਕ ਕਰ ਰਿਹਾ ਹਾਂ"), ("gu", "કાલથી રાહ જોઉં છું"), ("or", "କାଲିଠାରୁ ଅପେକ୍ଷା କରୁଛି"),
])  # fmt: skip
def test_waiting_since_yesterday_asks_for_no_day(code, text):
    """One word is both yesterday and tomorrow in these languages."""
    said = parse(text, NOW, code)
    assert said.date is None and said.past_day


@pytest.mark.parametrize("text, yes", [("ਹਾਂ", True), ("ਹਾਂ ਜੀ", True), ("ਜੀ ਹਾਂ", True), ("ਹਾਂ, ਠੀਕ ਹੈ", True), ("ਮੈਂ ਬਾਹਰ ਹਾਂ", False), ("ਮੈਂ ਘਰ ਹਾਂ", False)])
def test_punjabi_i_am_is_not_a_yes(text, yes):
    assert parse(text, NOW, "pa").yes is yes


@pytest.mark.parametrize("code", [*supported()])
def test_days_ruled_out_are_not_offered(code):
    away = {"2026-12-24", "2026-12-25"}
    offered = templates.render("ask_both", code, NOW, not_on=away)
    assert templates.format_date(SAT, code, WED) in offered and templates.format_date(FRI, code, WED) not in offered
    assert templates.render("noted", code, NOW) not in ("", templates.render("noted", "en", NOW) if code != "en" else "")
