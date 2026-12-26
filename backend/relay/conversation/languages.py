"""The languages Relay converses in, and how to tell them apart.

English, Hinglish, Hindi and Tamil are built in. Every other language is one
JSON file in packs/: its reply texts and its word lists. Adding a language
means adding a file; no code changes.

Which language a message is in is decided offline, by script. Scripts shared
by two languages (Devanagari, Bengali-Assamese) are settled by letters and
words only one of them uses, then by the conversation so far.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from relay.conversation.lexicon import (
    ASSAMESE_MARKERS,
    CORE,
    DEVANAGARI_MARKERS,
    ENGLISH_COMMON,
    HINDI_FUTURE,
    HINGLISH_MARKERS,
    ROMAN_ENDINGS,
    ROMAN_MARKERS,
    ROMAN_MINE,
    SAID_EVERYWHERE,
)
from relay.conversation.scripts import normalise, script_counts
from relay.conversation.vocabulary import Tokens, matcher
from relay.core.text import canonical

PACKS = Path(__file__).with_name("packs")


@dataclass(frozen=True)
class Language:
    code: str
    name: str
    native_name: str
    locale: str  # BCP-47, for speech and the browser
    script: str = "latin"
    rtl: bool = False


BUILT_IN = (
    Language("en", "English", "English", "en-IN"),
    Language("hinglish", "Hinglish", "Hinglish", "hi-IN"),
    Language("hi", "Hindi", "हिन्दी", "hi-IN", "deva"),
    Language("ta", "Tamil", "தமிழ்", "ta-IN", "ta"),
)


# The operators read these, so the desk shows no English line below them.
READ_AS_IS = ("en", "hinglish")


@dataclass(frozen=True)
class Pack(Language):
    """A language added by a file: reply texts and word lists."""

    days: tuple[str, ...] = ()
    months: tuple[str, ...] = ()
    relative: tuple[str, str] = ("", "")
    slots: Mapping[str, str] = field(default_factory=dict)
    templates: Mapping[str, str] = field(default_factory=dict)
    reasons: Mapping[str, str] = field(default_factory=dict)
    understand: Mapping[str, Any] = field(default_factory=dict)  # same schema as lexicon.CORE
    roman: Mapping[str, Any] = field(default_factory=dict)  # the same, typed in Roman letters


@lru_cache(maxsize=1)
def packs() -> dict[str, Pack]:
    """Every language pack, by code, in the order of their English names."""
    found = []
    for path in sorted(PACKS.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        data["relative"] = tuple(data["relative"])
        found.append(Pack(**{**data, "days": tuple(data["days"]), "months": tuple(data["months"])}))
    return {p.code: p for p in sorted(found, key=lambda p: p.name)}


def pack(code: str | None) -> Pack | None:
    return packs().get(code or "")


@lru_cache(maxsize=1)
def supported() -> dict[str, Language]:
    """Every language Relay converses in, built-in ones first."""
    return {lang.code: lang for lang in (*BUILT_IN, *packs().values())}


# Letters that only one of the languages sharing a script uses.
_ASSAMESE = re.compile("[ৰৱ]")
_MARATHI = re.compile(r"[ळॅ]|च्या(?=[\s,.]|$)")
_BENGALI = re.compile("র")
_SINDHI = re.compile("[ٻڀٿٺڄڃڇڊڌڍڏڦڳڱڻڪ]")
_KASHMIRI = re.compile("[ٲۆۄۍؠ]")
_SCHEDULED = {  # recognised, answered with a notice and handed to a person
    "sat": "Santali",
    "mni": "Manipuri",
    "sd": "Sindhi",
    "ks": "Kashmiri",
    "ne": "Nepali",
}


def identify(text: str, hint: str | None = None) -> tuple[str | None, str | None]:
    """(language the message is written in, code of a language Relay cannot
    answer in). Both are None when the message does not show its language."""
    counts = script_counts(text)
    latin = counts.pop("latin")
    script, count = max(counts.items(), key=lambda item: item[1])
    if not count or count * 3 < latin:
        return None, None
    code = _language_of(script, canonical(text), hint)
    if code in supported():
        return code, None
    return None, code if count >= latin else None


def _language_of(script: str, text: str, hint: str | None) -> str:
    if script == "deva":
        return _devanagari(text, hint)
    if script == "beng":
        if _ASSAMESE.search(text) or _assamese_words().search(normalise(text)):
            return "as"
        return "as" if hint == "as" and not _BENGALI.search(text) else "bn"
    if script == "arab":
        if _SINDHI.search(text):
            return "sd"
        return "ks" if _KASHMIRI.search(text) else "ur"
    return script


def _devanagari(text: str, hint: str | None) -> str:
    """Hindi unless the words say Marathi or Nepali; the conversation decides ties."""
    tokens = Tokens(normalise(text))
    scores = {code: len(tokens.covered(pattern)) for code, pattern in _devanagari_markers().items()}
    if _MARATHI.search(text):
        scores["mr"] += 1
    best = max(scores.values())
    if best == 0:
        return hint if hint in scores else "hi"
    leaders = [code for code, score in scores.items() if score == best]
    return hint if hint in leaders else leaders[0]


def only_drifts(text: str, before: str, now: str) -> bool:
    """Whether a spoken answer looks like another language only by the way it was
    written down. A service that listens for Hindi also writes English words in
    Hindi letters, and "कॅन" looks like Marathi. Two Marathi words are Marathi."""
    if (before, now) not in (("hi", "mr"), ("hinglish", "mr"), ("mr", "hi")):
        return False
    return len(Tokens(normalise(canonical(text))).covered(_devanagari_markers()[now])) < 2


@lru_cache(maxsize=1)
def _assamese_words() -> re.Pattern[str]:
    return matcher(ASSAMESE_MARKERS)


@lru_cache(maxsize=1)
def _devanagari_markers() -> dict[str, re.Pattern[str]]:
    return {code: matcher(words) for code, words in DEVANAGARI_MARKERS.items()}


NORTHERN = frozenset({"mr", "gu", "pa", "bn", "or", "as", "ur"})  # share everyday words with Hindi
REGIONAL = NORTHERN | {"ta", "te", "kn", "ml"}


@lru_cache(maxsize=1)
def _roman_markers() -> dict[str, set[str]]:
    """ROMAN_MARKERS, and the day, slot and question words that only one
    language pack lists: "sanivaram", "poddunna", "motham"."""
    listed: dict[str, set[str]] = {}
    for code, added in packs().items():
        for name in _TELLING:
            for entry in added.roman.get(name, ()):
                for words in [entry] if isinstance(entry, str) else entry:
                    word = words.rstrip("*")
                    if word.isalpha() and len(word) >= 5:
                        listed.setdefault(word, set()).add(code)
    shared = ENGLISH_COMMON | HINGLISH_MARKERS | {
        w.rstrip("*") for name in (*_TELLING, "parcel", "delivery_talk", "deliver_verbs") for entry in CORE[name]
        for w in ([entry] if isinstance(entry, str) else entry)
    }
    out = {code: set(words) for code, words in ROMAN_MARKERS.items()}
    for word, codes in listed.items():
        if len(codes) == 1 and word not in shared:
            out[next(iter(codes))].add(word)
    return out


_TELLING = (
    "today", "tomorrow", "day_after", "morning", "afternoon", "evening", "weekdays", "greeting", "thanks",
    "ask_where", "ask_why", "ask_amount", "ask_time",
)


def typed_in_roman(tokens: list[str], hint: str | None) -> tuple[str | None, bool]:
    """(the Indian language a Roman message seems to be typed in, other than
    Hindi; whether that is sure). "repu madhyanam" is Telugu; "naale" alone is
    Kannada or Malayalam, so the conversation goes on in the language it is in."""
    found = {
        code: {t for t in tokens if t in words or (code in ROMAN_ENDINGS and ROMAN_ENDINGS[code].search(t) and not HINDI_FUTURE.search(t))}
        for code, words in _roman_markers().items()
    }
    # "yaar" is Tamil for "who", and "mate" in every other language.
    found = {code: words if words - SAID_EVERYWHERE else set() for code, words in found.items()}
    weight = {code: len(words) + (ROMAN_MINE.get(code, "") in words) for code, words in found.items()}
    most = max(weight.values())
    if not most:
        return None, False
    leading = [code for code in found if weight[code] == most]
    if hint in found and found[hint] and (hint in leading or most == 1):
        return hint, True
    if len(leading) > 1:
        return leading[0], False
    # English grammar (or, beside a language of the south, Hinglish) speaks
    # against it. "order", "evening" and "please" are used in every language.
    plain = ENGLISH_COMMON if leading[0] in NORTHERN else ENGLISH_COMMON | HINGLISH_MARKERS
    others = [t for t in tokens if (t in plain or HINDI_FUTURE.search(t)) and t not in found[leading[0]]]
    # A short word does not move a chat from Gujarati to Marathi. "teliyadu" is Telugu and nothing else.
    certain = any(len(t) >= 6 for t in found[leading[0]])
    return leading[0], most >= 2 or not (others or (hint in REGIONAL and not certain))
