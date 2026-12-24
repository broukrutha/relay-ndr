"""What Relay says aloud in a call.

The conversation is the same as in the chat; only the wording differs where a
text would sound wrong ("Reply YES" becomes "say yes"). Everything this module
returns may go to a speech service, so it never holds an address, a phone
number or a person's name: for those the customer is asked to look at the screen.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

from relay.conversation import templates
from relay.core.privacy import redact

# Replies that name an address or the delivery person, and what is said instead.
ON_SCREEN = {"confirm_address": "address_ok", "courier_known": "screen", "address": "type_address"}

_EMOJI = re.compile("[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f000-\U0001f2ff\ufe0f\u200d]")
_RUPEES = re.compile(r"(?:₹|\bRs\.?|\bINR)\s?(\d[\d,]*(?:\.\d+)?)")
_URL = re.compile(r"https?://\S+")
_SENTENCE = re.compile(r"(?<=[.?!।۔؟])\s+")
_DAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
_MONTHS = "January February March April May June July August September October November December".split()
_FULL = {name[:3]: name for name in (*_DAYS, *_MONTHS)}
# "Fri, 25 Dec" as the dates in the chat are written; "Sun Pharma" stays.
_SHORT = re.compile(rf"\b({'|'.join(d[:3] for d in _DAYS)})(?=, \d)|(?<=\d )({'|'.join(m[:3] for m in _MONTHS)})\b")
MAX_CHARS = 1500


@cache
def _wording() -> dict[str, dict[str, str]]:
    return json.loads(Path(__file__).with_name("spoken.json").read_text(encoding="utf-8"))


def voice_language(language: str) -> str:
    """Hinglish is Hindi in Roman letters. Spoken, it is Hindi."""
    return "hi" if language == "hinglish" else language


def line(key: str, language: str, **values: Any) -> str:
    """One of the sentences that exist only in a call."""
    return plain(_wording()[voice_language(language)][key].format(**values))


def reply(parts: Iterable[tuple[str, Mapping[str, Any]]], language: str, now_ist: datetime, opening: str | None = None) -> str:
    """The spoken form of a chat message made of these templates. An `opening` is
    said too when the voice speaks the language it is written in."""
    code = voice_language(language)
    own = _wording()[code]
    said = [opening] if opening and code == language else []
    for key, values in parts:
        if key == "anything_else":
            continue  # the call itself asks this
        if key in ON_SCREEN:
            said.append(own[ON_SCREEN[key]])
        else:
            said.append(templates.render(key, code, now_ist, wording=own.get(key), **values))
    text = plain(" ".join(said))
    return text if redact(text) == text else own["screen"]


def plain(text: str) -> str:
    """Sentences a voice can read: no links, signs, emoji or short forms."""
    text = _URL.sub("", text)
    text = _RUPEES.sub(r"\1 rupees", text)
    text = _EMOJI.sub("", text).replace("*", "").replace("|", " ")
    text = re.sub(r"\s*\(([^)]*)\)", r", \1", text)  # "Friday, 25 December (tomorrow)"
    text = _SHORT.sub(lambda m: _FULL[m[0]], text)
    return re.sub(r"\s+", " ", text).strip()[:MAX_CHARS]


def sentences(text: str) -> list[str]:
    """Pieces that can be voiced one after another, so the first one is heard early."""
    pieces: list[str] = []
    for piece in filter(None, _SENTENCE.split(text)):
        if pieces and len(pieces[-1]) < 24:
            pieces[-1] += " " + piece
        else:
            pieces.append(piece)
    return pieces
