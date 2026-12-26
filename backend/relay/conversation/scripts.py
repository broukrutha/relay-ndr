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


# Days of the month as they are spoken: "twenty sixth", "छब्बीस तारीख". One to
# twelve stay words ("second half", "पांच बजे"); the word lists know them.
_UNITS = ("one first", "two second", "three third", "four fourth", "five fifth", "six sixth", "seven seventh", "eight eighth", "nine ninth")
_DAY_WORDS: dict[str, str] = {
    "tenth": "10 th", "eleventh": "11 th", "twelfth": "12 th",
    **{word: str(n) for n, word in enumerate("thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(), 13)},
    "thirty": "30",
    **{word: f"{n} th" for n, word in enumerate(
        "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(), 13)},
    "thirtieth": "30 th",
    **{f"{tens} {word}": f"{base + n}{' th' if word == ordinal else ''}"
       for tens, base, units in (("twenty", 20, _UNITS), ("thirty", 30, _UNITS[:1]))
       for n, pair in enumerate(units, 1) for ordinal in (pair.split()[1],) for word in pair.split()},
    **{word: str(n) for n, words in enumerate(
        ("तेरह terah", "चौदह chaudah", "पंद्रह पन्द्रह pandrah", "सोलह solah", "सत्रह satrah", "अठारह अट्ठारह atharah", "उन्नीस unnees unnis",
         "बीस bees", "इक्कीस ikkees ikkis", "बाईस बाइस baees bais", "तेईस तेइस teis teyis", "चौबीस chaubees chaubis", "पच्चीस पचीस pachees pachis pacchis",
         "छब्बीस chhabbees chhabbis chabbis", "सत्ताईस सत्ताइस sattaees sattais", "अट्ठाईस अट्ठाइस अठ्ठाईस अठ्ठाइस atthaees atthais",
         "उनतीस उन्तीस untees untis", "तीस", "इकतीस इकत्तीस ikattees ikattis"), 13) for word in words.split()},
    # up to twelve only together with "date": "ग्यारह तारीख", "gyarah tareekh"
    **{f"{word} {date}": f"{n} {date}" for n, words in enumerate(
        ("एक ek", "दो", "तीन teen", "चार char chaar", "पांच पाँच paanch panch", "छह छः chhe chhah", "सात saat", "आठ aath", "नौ nau",
         "दस das", "ग्यारह gyarah gyaarah", "बारह barah baarah"), 1) for word in words.split() for date in ("तारीख", "tareekh", "tarikh")},
}

_LETTER = r"[a-z\u0600-\u06ff\u0900-\u0963\u0966-\u0dff]"
_STEPS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?<=\d)\s*([ap])\s?\.?\s?m\b\.?"), r" \1m"),  # 10a.m., 10 a m
    (re.compile(r"\btonight\b"), "today evening"),
    (re.compile(r"\b(today|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day)'s\b"), r"\1"),  # "today's delivery"
    (re.compile(r"([a-z])\1{2,}"), r"\1\1"),  # pleaseee, STOPPP
    (re.compile(r"([\u2600-\u27bf\U0001f300-\U0001faff])"), r" \1 "),  # ok👍
    (re.compile(r"\.{2,}|…"), " "),  # "kal.. subah": a pause, not an end
    (re.compile(r"\s*&\s*"), " and "),
    (re.compile(r"(?<=\d)\s*-\s*(?=\d)"), "-"),
    (re.compile(rf"(?<={_LETTER})\s*/\s*(?={_LETTER})"), " or "),
    (re.compile(rf"(?<=[\d]|{_LETTER})[-/](?={_LETTER})|(?<={_LETTER})[-/](?=\d)"), " "),  # 9-jan, day-after
    (re.compile(r"[,;।|!?\n]+|\.(?!\d)|(?<!\d)\.|(?<!\d):|:(?!\d)"), " , "),
    (re.compile(r"[“”\"()\[\]{}*_~<>]+|(?<!\S)'+|'+(?!\S)"), " "),
    (re.compile(r"(?<![a-z\d])(\d)(moro|mrw|mrow|morrow|morow|mro|day)(?![a-z])"), "\\1\ue001\\2"),  # 2moro, 2day
    (re.compile(rf"(?<=\d)(?={_LETTER})|(?<={_LETTER})(?=\d)"), " "),  # 5pm, 9th, jan11
    (re.compile(r"\bb 4(?= (?:u|you|he|they|com|cum|cmng|reach|deliver|sat|sun|mon|tue|wed|thu|fri|tom|tmr|2m|noon|lunch|dinner|office|work)|\s\d)"), "before"),  # b4 coming
    (re.compile("\ue001"), ""),
    (re.compile(r"(?:\s*,\s*)+"), " , "),
    (re.compile(r"\s+"), " "),
    (re.compile(r"\b(do|did|does|is|was|were|have|has|could|should) not\b"), r"\1n't"),
    (re.compile(r"\b(?:will|would) not\b"), "won't"),
    (re.compile(r"\bcan not\b"), "can't"),
    (  # "yes, flat no 14" says no "no"
        re.compile(
            r"\b(flat|house|door|plot|room|shop|office|building|block|sector|gali|street|lane|road|ward|gate|wing|tower|floor|unit|quarter|villa|cross|main|"
            r"ghar|makan|makaan|apartment|apt|order|awb|tracking|phone|mobile|contact|whatsapp|bill|invoice) no\b[\s,]*"
            r"(?=(?:is )?[a-z]{0,2}[ -]?\d|(?:is|was|hai|galat|wrong|change|changed|sahi|correct)\b)"
        ),
        r"\1 number ",
    ),
)


_DAY_NUMBER = re.compile(
    rf"(?<!{_LETTER})({'|'.join(w.replace(' ', '[ -]') for w in sorted(_DAY_WORDS, key=len, reverse=True))})(?!{_LETTER})"
)


# "H.No 14", "the h.no is wrong", "h no 14", "H-14": a house. Alone, "h" is Hinglish for "is" ("theek h").
_HOUSE_NUMBER = re.compile(r"(?<![^\W_])(?:[Hh]\.?[Nn][Oo](?![^\W_])\.?|[Hh]\s?\.?\s?[Nn][Oo](?=[\s.:#-]*(?:is\s+)?[A-Za-z]?-?\d)|(?:H\s?-?\s?|h-?)(?=\d))")


def normalise(text: str) -> str:
    """The matching form of a message (or of a word-list entry)."""
    from relay.conversation.spelling import respell

    text = _HOUSE_NUMBER.sub(lambda m: "house number" if m[0].lower().strip(" .").endswith("no") else "house ", text)
    text = _DAY_NUMBER.sub(lambda m: _DAY_WORDS[re.sub(r"[\s-]+", " ", m[1])], fold(text))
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
