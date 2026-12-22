"""Deterministic language understanding (offline adapter).

Extracts language, STOP, yes/no, a proposed date and a delivery slot from a
customer message. It never decides what to do: dialogue/engine.py and
dialogue/policy.py do that. A model-backed adapter can sit behind the same
`Parsed` contract later; validation stays in application code.

Rules that matter for corrections ("kal nahi, parso", "shaam ko mat aana,
subah aana", "change evening to morning"):
- when several dates or slots are mentioned, the last one wins;
- a date or slot directly negated ("kal nahi", "not tomorrow",
  "நாளை வேண்டாம்") is discarded.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from relay.conversation import lexicon as L

_DIGITS = str.maketrans("०१२३४५६७८९௦௧௨௩௪௫௬௭௮௯", "01234567890123456789")
_NUMBER_WORDS = {"ek": 1, "one": 1, "do": 2, "two": 2, "teen": 3, "three": 3, "char": 4, "chaar": 4, "four": 4,
                 "paanch": 5, "panch": 5, "five": 5}
_NEG_AFTER = {"nahi", "nahin", "nai", "nhi", "not", "no", "mat", "नहीं", "नही", "मत", "na"}
_NEG_BEFORE = {"not", "dont", "don't"}
_POSTPOSITIONS = {"ko", "ke", "ki", "me", "mein", "wala", "wali", "को", "में", "वाला", "वाली"}


@dataclass
class Parsed:
    language: str | None = None
    unsupported: str | None = None  # bn/pa/gu/or/te/kn/ml/ur: a script Relay does not converse in
    stop: bool = False
    yes: bool = False
    no: bool = False
    date: date | None = None
    date_kind: str | None = None
    date_ambiguous: bool = False
    date_negated: bool = False
    slot: str | None = None
    slot_unavailable: bool = False
    hour_ambiguous: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def has_fields(self) -> bool:
        return self.date is not None or self.slot is not None


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\u200c", "").replace("\u200d", "")
    text = text.translate(_DIGITS).lower()
    text = re.sub(r"[,;।|]+", " , ", text)
    text = re.sub(r"[“”\"!?()\[\]{}…]+", " ", text)
    text = re.sub(r"(?<![\d])\.|\.(?![\d])", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _is_tamil(token: str) -> bool:
    return any("\u0b80" <= ch <= "\u0bff" for ch in token)


def detect_language(text: str) -> str | None:
    tamil = sum(1 for ch in text if "\u0b80" <= ch <= "\u0bff")
    deva = sum(1 for ch in text if "\u0900" <= ch <= "\u097f")
    if tamil and tamil >= deva:
        return "ta"
    if deva:
        return "hi"
    tokens = re.findall(r"[a-z']+", text.lower())
    if not tokens:
        return None
    if any(t in L.HINGLISH_MARKERS for t in tokens):
        return "hinglish"
    if any(t in L.ENGLISH_STRONG for t in tokens) or len(tokens) >= 3:
        return "en"
    return None


# Arabic-keyboard letters typed for Urdu ones (kaf, yeh, alef maksura, heh).
_URDU_FORMS = str.maketrans({"\u0643": "\u06a9", "\u064a": "\u06cc", "\u0649": "\u06cc", "\u0647": "\u06c1"})
_INDIC_STOP = tuple(normalise(p).translate(_URDU_FORMS) for p in L.STOP_PATTERNS_INDIC)


def unsupported_language(text: str) -> str | None:
    """The script a message is mostly written in, when Relay cannot converse in it."""
    counts = {code: sum(1 for ch in text if lo <= ch <= hi) for code, lo, hi in L.UNSUPPORTED_SCRIPTS}
    code, count = max(counts.items(), key=lambda item: item[1])
    supported = sum(1 for ch in text if ch.isascii() and ch.isalpha()) + sum(
        1 for ch in text if "\u0900" <= ch <= "\u097f" or "\u0b80" <= ch <= "\u0bff"
    )
    return code if count >= 2 and count > supported else None


def _ta_match(token: str, stems) -> str | None:
    if _is_tamil(token):
        for stem in stems:
            if token.startswith(stem):
                return stem
    return None


def _any_ta(tokens: list[str], stems) -> bool:
    return any(_ta_match(t, stems) for t in tokens)


def _negated(tokens: list[str], start: int, end: int) -> bool:
    j = end
    while j < len(tokens) and tokens[j] in _POSTPOSITIONS:
        j += 1
    if j < len(tokens) and (tokens[j] in _NEG_AFTER or _ta_match(tokens[j], L.NO_TA)):
        return True
    return start > 0 and tokens[start - 1] in _NEG_BEFORE


def _token_index(norm: str, char_pos: int) -> int:
    return len(norm[:char_pos].split())


def _detect_stop(norm: str) -> bool:
    if any(p in norm for p in L.STOP_PATTERNS_NATIVE):
        return True
    padded = f" {norm.translate(_URDU_FORMS)} "
    if any(f" {p} " in padded for p in _INDIC_STOP):
        return True
    if any(re.search(p, norm) for p in L.STOP_PATTERNS_LATIN):
        return True
    tokens = norm.split()
    for i, token in enumerate(tokens):
        if token in L.STOP_WORDS_NATIVE and not (i > 0 and tokens[i - 1] in L.STOP_NOT_PRECEDED_BY):
            return True
    for match in re.finditer(r"\bstop\b", norm):
        before = norm[: match.start()].split()
        after = norm[match.end():].split()
        # An idiom expressing frustration is not an instruction to unsubscribe.
        if after[:3] == ["wasting","my","time"]:
            continue
        if before and before[-1] in L.STOP_NOT_PRECEDED_BY:
            continue
        if after and after[0] in {"ke", "ki", "ka", "near", "se", "par", "pe"}:
            continue
        return True
    return False


_TIME_AMPM = re.compile(r"(?<![\d/-])(\d{1,2})(?::(\d{2}))?\s*(am|pm|a m|p m)\b")
_TIME_BAJE = re.compile(r"(?<![\d/-])(\d{1,2})(?::(\d{2}))?\s*(?:baje|bje|बजे|மணி|o'?clock)")


def _hour24_slot(hour24: int) -> str | None:
    # Assumed slot hours; the TMS only names the slots.
    if 9 <= hour24 < 12:
        return "morning"
    if 12 <= hour24 < 16:
        return "afternoon"
    if 16 <= hour24 < 20:
        return "evening"
    return None


def _bare_hour_slot(hour: int) -> str | None:
    if hour in (9, 10, 11):
        return "morning"
    if hour in (12, 1, 2, 3):
        return "afternoon"
    if hour in (4, 5, 6, 7):
        return "evening"
    return _hour24_slot(hour) if hour > 12 else None


def _slot_candidates(norm: str, tokens: list[str], parsed: Parsed) -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    for m in _TIME_AMPM.finditer(norm):
        hour = int(m.group(1)) % 12 + (12 if m.group(3).replace(" ", "") == "pm" else 0)
        slot = _hour24_slot(hour)
        if slot:
            found.append((_token_index(norm, m.start()), slot))
        else:
            parsed.slot_unavailable = True
    night = any(t in L.NIGHT or _ta_match(t, L.NIGHT_TA) for t in tokens)
    for m in _TIME_BAJE.finditer(norm):
        hour = int(m.group(1))
        if night:  # "raat 10 baje" is 10 pm, outside delivery slots
            parsed.slot_unavailable = True
            continue
        slot = _bare_hour_slot(hour)
        if slot:
            found.append((_token_index(norm, m.start()), slot))
        elif hour == 8:
            parsed.hour_ambiguous = True
        else:
            parsed.slot_unavailable = True
    for i, token in enumerate(tokens):
        for slot, words in L.SLOT_WORDS.items():
            if token in words or _ta_match(token, L.SLOT_TA[slot]):
                if not _negated(tokens, i, i + 1):
                    found.append((i, slot))
        if token in L.NIGHT or _ta_match(token, L.NIGHT_TA):
            parsed.slot_unavailable = True
    return found


def _resolve_day_month(day: int, month: int, today: date) -> date | None:
    try:
        candidate = date(today.year, month, day)
    except ValueError:
        return None
    if (today - candidate).days > 180:
        try:
            candidate = date(today.year + 1, month, day)
        except ValueError:
            return None
    return candidate


def _date_candidates(norm: str, tokens: list[str], now_ist: datetime, parsed: Parsed) -> list[tuple[int, int, date, str]]:
    """Return (start_token, end_token, date, kind) for every date mention."""
    today = now_ist.date()
    out: list[tuple[int, int, date, str]] = []

    def add_regex(m: re.Match, value: date | None, kind: str) -> None:
        if value is not None:
            start = _token_index(norm, m.start())
            out.append((start, start + max(1, len(m.group(0).split())), value, kind))

    months = "|".join(sorted((re.escape(m) for m in L.MONTHS), key=len, reverse=True))
    for m in re.finditer(rf"(?<!\d)(\d{{1,2}})\s*(?:st|nd|rd|th|ஆம்)?\s*(?:of\s+)?({months})(?![a-z])", norm):
        add_regex(m, _resolve_day_month(int(m.group(1)), L.MONTHS[m.group(2)], today), "explicit")
    for m in re.finditer(rf"(?<![a-z])({months})\s+(\d{{1,2}})(?!\d)", norm):
        add_regex(m, _resolve_day_month(int(m.group(2)), L.MONTHS[m.group(1)], today), "explicit")
    for m in re.finditer(r"(?<![\d:])(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2,4}))?(?![\d:])", norm):
        add_regex(m, _resolve_day_month(int(m.group(1)), int(m.group(2)), today), "explicit")
    day_words = "|".join(sorted((re.escape(w) for w in L.DATE_DAY_WORDS), key=len, reverse=True))
    for m in re.finditer(rf"(?<!\d)(\d{{1,2}})(?:\s*(?:st|nd|rd|th|ஆம்))?\s*(?:{day_words})|(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)\b", norm):
        day = int(m.group(1) or m.group(2))
        month, year = today.month, today.year
        if day < today.day:
            month, year = (1, year + 1) if month == 12 else (month + 1, year)
        try:
            value = date(year, month, day)
        except ValueError:
            value = None
        if not any(s == _token_index(norm, m.start()) for s, *_ in out):
            add_regex(m, value, "explicit")

    for m in re.finditer(
        r"\b(?:in\s+)?(\d|ek|one|do|two|teen|three|char|chaar|four|paanch|panch|five)\s+(?:days?|din)\s*(baad|bad|later)?",
        norm,
    ):
        if m.group(2) or m.group(0).startswith("in "):
            raw = m.group(1)
            n = int(raw) if raw.isdigit() else _NUMBER_WORDS[raw]
            add_regex(m, today + timedelta(days=n), "relative")
    hi_numbers = "|".join(L.HI_NUMBER_WORDS)
    for m in re.finditer(rf"(?<!\S)(\d|{hi_numbers})\s+दिन\s+बाद", norm):
        raw = m.group(1)
        add_regex(m, today + timedelta(days=int(raw) if raw.isdigit() else L.HI_NUMBER_WORDS[raw]), "relative")
    for m in re.finditer(r"(?<!\d)(\d)\s*(?:நாள்|நாட்கள்|நாள்ல|நாளில்|நாட்களில்)\s*(?:கழித்து|கழிச்சு|பிறகு|அப்புறம்)", norm):
        add_regex(m, today + timedelta(days=int(m.group(1))), "relative")
    for phrase in L.NEXT_WEEK_PHRASES:
        for m in re.finditer(re.escape(phrase), norm):
            add_regex(m, today + timedelta(days=7), "next_week")

    day_after_spans: set[int] = set()
    for phrase in L.DAY_AFTER_PHRASES + L.DAY_AFTER_TA:
        for m in re.finditer(rf"(?<!\w){re.escape(phrase)}(?!\w)" if phrase.isascii() else re.escape(phrase), norm):
            start = _token_index(norm, m.start())
            if start in day_after_spans:
                continue
            n = len(phrase.split())
            day_after_spans.update(range(start, start + n))
            out.append((start, start + n, today + timedelta(days=2), "relative"))

    for i, token in enumerate(tokens):
        if i in day_after_spans:
            continue
        value = None
        if token in L.DAY_AFTER:
            value = today + timedelta(days=2)
        elif token in L.TOMORROW or _ta_match(token, L.TOMORROW_TA):
            if now_ist.hour < 4:
                if not _negated(tokens, i, i + 1):
                    parsed.date_ambiguous = True
                continue
            value = today + timedelta(days=1)
        elif token in L.TODAY or _ta_match(token, L.TODAY_TA):
            value = today
        else:
            wd = L.WEEKDAYS.get(token)
            if wd is None and _is_tamil(token):
                wd = next((v for stem, v in L.WEEKDAYS_TA.items() if token.startswith(stem)), None)
            if wd is not None:
                ahead = (wd - today.weekday()) % 7
                if i > 0 and tokens[i - 1] in L.NEXT_WORDS and ahead == 0:
                    ahead = 7
                out.append((i, i + 1, today + timedelta(days=ahead), "weekday"))
            continue
        out.append((i, i + 1, value, "relative"))
    return out


def _extract_yes_no(norm: str, tokens: list[str], parsed: Parsed) -> None:
    yes_phrase = any(p in norm for p in L.YES_PHRASES)
    stripped = norm
    for phrase in ("no problem", "koi baat nahi", "koi baat nahin"):
        stripped = stripped.replace(phrase, " ")
    stripped_tokens = stripped.split()
    no = any(t in L.NO for t in stripped_tokens) or _any_ta(stripped_tokens, L.NO_TA)
    words = [t for t in tokens if t != ","]
    if len(words) == 1 and words[0] in L.NO_STANDALONE:
        no = True
    yes = yes_phrase or any(t in L.YES for t in tokens) or _any_ta(tokens, L.YES_TA)
    parsed.no = no
    parsed.yes = yes and not no


def parse(text: str, now_ist: datetime) -> Parsed:
    parsed = Parsed()
    norm = normalise(text)
    parsed.language = detect_language(text)
    parsed.unsupported = unsupported_language(text)
    parsed.stop = _detect_stop(norm)
    if parsed.stop:
        return parsed
    tokens = norm.split()

    slots = _slot_candidates(norm, tokens, parsed)
    if slots:
        parsed.slot = max(slots)[1]
        parsed.hour_ambiguous = False

    dates = _date_candidates(norm, tokens, now_ist, parsed)
    live = [d for d in dates if not _negated(tokens, d[0], d[1])]
    if live:
        start, _end, value, kind = max(live, key=lambda d: d[0])
        parsed.date, parsed.date_kind = value, kind
        parsed.date_ambiguous = False
    elif dates:
        parsed.date_negated = True

    _extract_yes_no(norm, tokens, parsed)
    return parsed
