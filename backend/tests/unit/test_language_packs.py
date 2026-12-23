"""Every language pack is complete, and says only what Relay may say.

A pack is one JSON file; the engine renders it as it is. A missing template,
a wrong placeholder, a promise or a word nobody reads would only show up in
front of a customer, so all of it is checked here. What these tests cannot
judge is style: no native speaker has reviewed the ten packs yet.
"""

from __future__ import annotations

import ast
import re
from datetime import date, datetime
from pathlib import Path
from string import Formatter

import pytest

from relay.conversation import lexicon, templates
from relay.conversation.languages import packs, supported
from relay.conversation.lexicon import CORE, ROMAN
from relay.conversation.nlu import parse
from relay.core.clock import IST
from tests.acceptance.vocabulary import PROMISES, script_problem

NOW = datetime(2027, 1, 8, 10, 30, tzinfo=IST)
PACKS = packs()
CODES = tuple(PACKS)
SAT = date(2027, 1, 9)
CODES_IN_LATIN = {"AWB", "OTP", "CVV", "PIN"}  # as printed on the label and the card
WIDTHS = {"weekdays": 7, "months": 12, "numbers": 12, "half_hours": None, "hour_numbers": None}


def fields(text: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(text) if name}


def test_fourteen_languages():
    assert list(supported())[:4] == ["en", "hinglish", "hi", "ta"]
    assert set(CODES) == {"as", "bn", "gu", "kn", "ml", "mr", "or", "pa", "te", "ur"}


@pytest.mark.parametrize("code", CODES)
def test_every_reply_exists_with_the_same_placeholders_as_english(code):
    english = templates.texts("en")
    assert set(PACKS[code].templates) == set(english)
    assert set(PACKS[code].reasons) == set(templates.reasons("en"))
    for key, text in PACKS[code].templates.items():
        assert fields(text) == fields(english[key]), key


@pytest.mark.parametrize("code", CODES)
def test_replies_are_in_the_languages_own_script(code):
    pack = PACKS[code]
    labels = {f"slot {k}": v for k, v in pack.slots.items()}
    names = {f"day {i}": v for i, v in enumerate(pack.days)} | {f"month {i}": v for i, v in enumerate(pack.months)}
    for key, text in {**pack.templates, **pack.reasons, **labels, **names, "native name": pack.native_name}.items():
        plain = re.sub(r"\{\w+\}", " ", text)
        assert script_problem(plain, code) is None, (key, text)
        assert set(re.findall(r"[A-Za-z]+", plain)) <= CODES_IN_LATIN, (key, text)


@pytest.mark.parametrize("code", CODES)
def test_calendar_names_are_complete_and_distinct(code):
    pack = PACKS[code]
    assert len(set(pack.days)) == 7 and len(set(pack.months)) == 12
    assert set(pack.slots) == {"morning", "afternoon", "evening"} == {k for k, v in pack.slots.items() if v}
    assert len(set(pack.relative)) == 2


@pytest.mark.parametrize("code", CODES)
def test_replies_never_promise_money_or_invent_numbers(code):
    english = templates.texts("en")
    for key, text in PACKS[code].templates.items():
        for promise in PROMISES[code]:
            assert not re.search(promise, text), (key, text)
        assert not re.search(r"https?:|www\.", text), key
        numbers = set(re.findall(r"\d+", re.sub(r"\{\w+\}", "", text)))
        assert numbers <= {"6"} | set(re.findall(r"\d+", english[key])), (key, text)


@pytest.mark.parametrize("code", CODES)
def test_a_reply_asks_where_the_english_one_asks(code):
    english = templates.texts("en")
    for key, text in PACKS[code].templates.items():
        if "?" in english[key]:
            assert re.search("[?\u061f]", text), (key, text)


@pytest.mark.parametrize("code", ("hi", "ta", *CODES))
def test_the_answers_a_proposal_suggests_are_understood(code):
    """A proposal says "reply 'yes' or 'no'" in the customer's language: those very words have to work."""
    for key, count in (("propose", 1), ("reconfirm", 2)):
        words = re.findall("'([^']{1,24})'", templates.render(key, code, NOW, date=SAT, slot="morning"))
        assert len(words) == count, (key, words)
        read = [parse(word, NOW, code) for word in words]
        assert read[0].yes and not read[0].no, (key, words[0])
        assert all(r.no and not r.yes for r in read[1:]), (key, words)


@pytest.mark.parametrize("code", CODES)
def test_every_date_and_slot_a_reply_names_can_be_said_back(code):
    """A customer copies "Sat, 9 Jan" or "evening" from the reply."""
    for day in (date(2027, 1, 9), date(2027, 1, 11), date(2027, 1, 12)):
        read = parse(templates.format_date(day, code, NOW.date()), NOW, code)
        assert read.date == day, templates.format_date(day, code, NOW.date())
    for slot in ("morning", "afternoon", "evening"):
        assert parse(templates.slot_label(slot, code), NOW, code).slot == slot


@pytest.mark.parametrize("code", CODES)
def test_word_lists_have_known_names_and_shapes(code):
    known = set(CORE) | set(ROMAN) | WIDTHS.keys()
    for name in ("understand", "roman"):
        lists = getattr(PACKS[code], name)
        assert set(lists) <= known, set(lists) - known
        for key, words in lists.items():
            if key in WIDTHS:
                assert WIDTHS[key] in (None, len(words)), key
                assert all(isinstance(group, list) for group in words), key
            else:
                assert words and all(isinstance(w, str) and w.strip() for w in words), key
    if PACKS[code].understand:
        assert PACKS[code].locale.endswith("-IN")


def test_no_word_list_is_defined_twice():
    """Written in two blocks of lexicon.py, the second would silently hide the first."""
    tree = ast.parse(Path(lexicon.__file__).read_text(encoding="utf-8"))
    names = [
        key.value
        for node in tree.body
        if isinstance(node, (ast.AnnAssign, ast.AugAssign)) and getattr(node.target, "id", "") == "CORE"
        for key in node.value.keys
    ]
    assert len(names) > 100
    assert [name for name in names if names.count(name) > 1] == []
