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

from relay.conversation.lexicon import ASSAMESE_MARKERS, DEVANAGARI_MARKERS, ROMAN_MARKERS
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
    if "ळ" in text:
        scores["mr"] += 1
    best = max(scores.values())
    if best == 0:
        return hint if hint in scores else "hi"
    leaders = [code for code, score in scores.items() if score == best]
    return hint if hint in leaders else leaders[0]


@lru_cache(maxsize=1)
def _assamese_words() -> re.Pattern[str]:
    return matcher(ASSAMESE_MARKERS)


@lru_cache(maxsize=1)
def _devanagari_markers() -> dict[str, re.Pattern[str]]:
    return {code: matcher(words) for code, words in DEVANAGARI_MARKERS.items()}


def typed_in_roman(tokens: list[str], hint: str | None) -> str | None:
    """The Indian language a Roman message seems to be typed in, other than
    Hindi: its reply stays in the conversation's language."""
    for code in (hint, *ROMAN_MARKERS):
        if code in ROMAN_MARKERS and not ROMAN_MARKERS[code].isdisjoint(tokens):
            return code
    return None
