"""The matching form of a message, and which script it is written in.

`normalise(text)` is what the word lists are compared with: lower case,
single spaces, one spelling per word (spelling.py), numbers split from words
("5pm" -> "5 pm") and a comma token wherever a clause or sentence ends.
"""

from __future__ import annotations

import re
import unicodedata

from relay.core.text import canonical

# Spelling differences that never change a word Relay looks for.
_FOLD = {
    0x200C: None,  # zero-width (non-)joiner
    0x200D: None,
    0x093C: None,  # Devanagari nukta: फ़रवरी / फरवरी
    0x0901: "ं",  # हाँ / हां
    0x0A3C: None,  # Gurmukhi nukta: ਹਫ਼ਤੇ / ਹਫਤੇ
    0x0A71: None,  # Gurmukhi addak: ਕੱਲ / ਕਲ
    0x09F0: "\u09b0",  # Assamese ৰ, often typed as Bengali র
    # Arabic-keyboard letters typed for Urdu ones, and optional vowel marks.
    0x0643: "\u06a9",
    0x064A: "\u06cc",
    0x0649: "\u06cc",
    0x0647: "\u06c1",
    0x06C2: "\u06c1",
    0x06C0: "\u06c1",
    **dict.fromkeys((*range(0x064B, 0x0653), 0x0670)),
    0xFE0F: None,  # emoji variation selector and skin tones
    **dict.fromkeys(range(0x1F3FB, 0x1F400)),
}
# Malayalam chillu letters typed the older way (consonant + virama + joiner).
_CHILLU = {"\u0d23\u0d4d\u200d": "\u0d7a", "\u0d28\u0d4d\u200d": "\u0d7b", "\u0d30\u0d4d\u200d": "\u0d7c",
           "\u0d32\u0d4d\u200d": "\u0d7d", "\u0d33\u0d4d\u200d": "\u0d7e"}


# A silent mark at the end of a word is often left out ("ମେସେଜ୍" / "ମେସେଜ",
# "गर्नुहोस्" / "गर्नुहोस"). South Indian scripts need theirs, so they keep it.
_FINAL_MARK = re.compile(r"[\u094d\u09cd\u0a4d\u0acd\u0b4d](?=[\s,.;:।!?'\"()/*\ue000-]|$)")


def fold(text: str) -> str:
    """Canonical lower-case text without differences that carry no meaning."""
    text = canonical(text)
    for typed, letter in _CHILLU.items():
        text = text.replace(typed, letter)
    text = _FINAL_MARK.sub("", text.translate(_FOLD))
    return unicodedata.normalize("NFC", text.lower())


_LETTER = r"[a-z\u0600-\u06ff\u0900-\u0963\u0966-\u0dff]"
_STEPS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<=\d)\s*([ap])\s?\.?\s?m\b\.?"), r" \1m"),  # 10a.m., 10 a m
    (re.compile(r"\btonight\b"), "today night"),
    (re.compile(r"([a-z])\1{2,}"), r"\1\1"),  # pleaseee, STOPPP
    (re.compile(r"([\u2600-\u27bf\U0001f300-\U0001faff])"), r" \1 "),  # ok👍
    (re.compile(r"\.{2,}|…"), " "),  # "kal.. subah": a pause, not an end
    (re.compile(r"\s*&\s*"), " and "),
    (re.compile(r"(?<=\d)\s*-\s*(?=\d)"), "-"),
    (re.compile(rf"(?<={_LETTER})\s*/\s*(?={_LETTER})"), " or "),
    (re.compile(rf"(?<=[\d]|{_LETTER})[-/](?={_LETTER})|(?<={_LETTER})[-/](?=\d)"), " "),  # 9-jan, day-after
    (re.compile(r"[,;।|!?\n]+|\.(?!\d)|(?<!\d)\.|(?<!\d):|:(?!\d)"), " , "),
    (re.compile(r"[“”\"()\[\]{}*_~<>]+|(?<!\S)'+|'+(?!\S)"), " "),
    (re.compile(r"(?<![a-z\d])(\d)(moro|mrw|morrow|mro|day)(?![a-z])"), "\\1\ue001\\2"),  # 2moro, 2day
    (re.compile(rf"(?<=\d)(?={_LETTER})|(?<={_LETTER})(?=\d)"), " "),  # 5pm, 9th, jan11
    (re.compile("\ue001"), ""),
    (re.compile(r"(?:\s*,\s*)+"), " , "),
    (re.compile(r"\s+"), " "),
    (re.compile(r"\b(do|did|does|is|was|were|have|has|could|should) not\b"), r"\1n't"),
    (re.compile(r"\b(?:will|would) not\b"), "won't"),
    (re.compile(r"\bcan not\b"), "can't"),
)


def normalise(text: str) -> str:
    """The matching form of a message (or of a word-list entry)."""
    from relay.conversation.spelling import respell

    text = fold(text)
    for pattern, replacement in _STEPS:
        text = pattern.sub(replacement, text)
    return " ".join(respell(word) for word in text.strip(" ,").split())


# ---------------------------------------------------------------------------
# which script is this message written in?
# ---------------------------------------------------------------------------
# Scripts used by exactly one conversation language, or by a small family that
# needs a closer look (Devanagari, Bengali-Assamese, Perso-Arabic).
SCRIPT_RANGES = (
    ("deva", "\u0900", "\u097f"),
    ("beng", "\u0980", "\u09ff"),
    ("pa", "\u0a00", "\u0a7f"),
    ("gu", "\u0a80", "\u0aff"),
    ("or", "\u0b00", "\u0b7f"),
    ("ta", "\u0b80", "\u0bff"),
    ("te", "\u0c00", "\u0c7f"),
    ("kn", "\u0c80", "\u0cff"),
    ("ml", "\u0d00", "\u0d7f"),
    ("arab", "\u0600", "\u06ff"),
    ("sat", "\u1c50", "\u1c7f"),  # Ol Chiki
    ("mni", "\uabc0", "\uabff"),  # Meetei Mayek
)


def script_counts(text: str) -> dict[str, int]:
    """Characters per script; shared punctuation (danda) and digits are ignored."""
    counts = {
        name: sum(1 for ch in text if lo <= ch <= hi and ch not in "\u0964\u0965" and not ch.isdigit())
        for name, lo, hi in SCRIPT_RANGES
    }
    counts["latin"] = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    return counts
