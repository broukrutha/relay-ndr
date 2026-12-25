"""What the chat page, notifications and emails write, in every language.

A missing text, a lost placeholder or a leftover English word would only show
up in front of a customer. No native speaker has reviewed the wording yet.
"""

from __future__ import annotations

import json
import re

import pytest

from relay.api.routes import pages
from relay.conversation import templates
from relay.conversation.languages import supported
from relay.conversation.phrases import WORDS, phrase, phrases
from relay.conversation.questions import WHY
from tests.acceptance.vocabulary import PROMISES, script_problem

ENGLISH = phrases("en")
CODES = [code for code in supported() if code != "en"]


def shape(text: str) -> tuple:
    """What a translation may not change: placeholders, numbers, the word STOP, a question."""
    return (
        sorted(re.findall(r"\{\w+\}", text)),
        sorted(re.findall(r"\d+", text)),
        "STOP" in text,
        bool(re.search("[?\u061f]", text)),
        text.endswith("…"),
    )


def test_every_language_has_a_file_and_no_file_is_left_over():
    assert {path.stem for path in WORDS.glob("*.json")} == set(supported())


@pytest.mark.parametrize("code", CODES)
def test_every_text_is_there_and_says_the_same(code):
    assert list(phrases(code)) == list(ENGLISH)
    for key, text in phrases(code).items():
        assert text.strip() == text and text, key
        assert shape(text) == shape(ENGLISH[key]), (key, text)


@pytest.mark.parametrize("code", [c for c in CODES if c != "hinglish"])
def test_texts_are_in_the_languages_own_script(code):
    for key, text in phrases(code).items():
        plain = re.sub(r"\{\w+\}", " ", text)
        assert script_problem(plain, code) is None, (key, text)
        assert set(re.findall(r"[A-Za-z]+", plain)) <= {"STOP"}, (key, text)


@pytest.mark.parametrize("code", list(PROMISES))
def test_no_text_promises_money(code):
    for key, text in phrases(code).items():
        for promise in PROMISES[code]:
            assert not re.search(promise, text), (key, text)


def test_every_text_is_used_and_every_used_text_exists():
    files = (p for p in pages.WEB.rglob("*") if p.suffix in (".js", ".html") and p.name != "copilot.js")
    web = "\n".join(p.read_text(encoding="utf-8") for p in files)  # the copilot has its own table, checked below
    python = "\n".join(p.read_text(encoding="utf-8") for p in pages.WEB.parent.rglob("*.py"))
    asked = set(re.findall(r'data-t(?:-label|-hint)?="(\w+)"', web)) | set(re.findall(r'\bt\("(\w+)"', web))
    asked |= set(re.findall(r'phrase\("(\w+)"', python))
    assert asked - {"status_", "label_"} <= set(ENGLISH), asked - set(ENGLISH)
    words = set(re.findall(r"\w+", web + python))
    built = re.compile(r"(status|label)_\w+|(missed|confirming|booked|late|delivered)(_on)?|arriving_on|returning")
    assert [key for key in ENGLISH if key not in words and not built.fullmatch(key)] == []


@pytest.mark.parametrize("code", supported())
def test_the_page_dates_and_notes_match_relays_messages(code):
    book = json.loads(pages.words(code))
    assert (len(book["days"]), len(book["months"]), len(book["slots"])) == (7, 12, 3)
    assert book["noted"] == {reason: templates.texts(code)[key] for reason, key in WHY.items()}


def test_an_unknown_language_reads_english():
    assert phrase("title_brand", "xx", brand="Acme") == phrase("title_brand", None, brand="Acme") == "Acme delivery"


def test_the_copilot_has_every_text_it_shows_in_its_four_languages():
    source = (pages.WEB / "copilot.js").read_text(encoding="utf-8")
    table = source[source.index("const lines = {"):source.index("const t = ")]
    texts = dict(re.findall(r'^\s+(\w+): "(.*)",$', table, re.M))
    assert {key for key, text in texts.items() if len([part for part in text.split("|") if part.strip()]) != 4} == set()
    replies = {"stop", "final", "verify", "agent", "verified", "closed", "confirm", "address", "cash", "refused", "slot"}
    meanings = {"none", "stop", "handoff", "address", "prepaid", "rto", "timing", "negative", "positive", "unclear"}
    used = set(re.findall(r'\bt\("(\w+)"\)', source)) | replies | meanings | set(WHY)
    assert used <= set(texts), used - set(texts)
