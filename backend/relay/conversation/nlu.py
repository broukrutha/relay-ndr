"""Deterministic language understanding: one reader for every language.

Finds the language, STOP, yes/no, a day and a delivery slot in a customer
message. It never decides what to do: engine.py and policy.py do that.

How a message like "kal nahi, parso" or "don't come tomorrow morning, evening
is fine" is read:
- every day or time becomes a `Mention`;
- a "not" is tied to the mention it belongs to, inside its own clause and in
  the word order of the language (before the day in English, after it in the
  others);
- mentions that are ruled out, or about the past, are dropped. Of the ones
  left, the last wins, so a correction replaces what came before it.

The word lists live in lexicon.py and packs/*.json; a language adds words,
never code.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Any

from relay.conversation import languages, optout
from relay.conversation.lexicon import CORE, ENGLISH_STRONG, HINGLISH_MARKERS, ROMAN
from relay.conversation.scripts import normalise
from relay.conversation.stop_words import STOP_WORDS
from relay.conversation.vocabulary import Tokens, longest, matcher

SLOTS = ("morning", "afternoon", "evening")
_RELATIVE = {"today": 0, "now": 0, "tomorrow": 1, "day_after": 2, "next_week": 7}
_NAMED = (*_RELATIVE, "yesterday", "weekend", *SLOTS, "night", "any_slot", "decoys")
_PRESENCE = ("not_after", "not_before", "no", "not_past")
_DAY = re.compile(r"\d{1,2}")
_NUMERIC_DATE = re.compile(r"(\d{1,2})([/.-])(\d{1,2})(?:\2(\d{4}|\d{2}))?")
_ISO_DATE = re.compile(r"(20\d\d)-(\d{1,2})-(\d{1,2})")
_HOUR = re.compile(r"(\d{1,2})(?:[:.](\d{2}))?")
_HOURS = re.compile(r"(\d{1,2})(?:[:.](\d{2}))?([-/])(\d{1,2})(?:[:.](\d{2}))?")


@dataclass
class Parsed:
    language: str | None = None  # the language the message is written in, when it shows
    unsupported: str | None = None  # recognised, but Relay has no replies in it
    stop: bool = False
    refuses: bool = False  # tells us not to send the parcel ("order mat bhejo")
    yes: bool = False
    no: bool = False
    changes: bool = False  # wants something different ("yes, change it")
    date: date | None = None
    date_kind: str | None = None
    date_ambiguous: bool = False
    date_negated: bool = False
    past_day: bool = False  # asks for a day that is gone ("book it for yesterday")
    slot: str | None = None
    slot_any: bool = False
    slot_unavailable: bool = False
    hour_ambiguous: bool = False
    message: Message | None = field(default=None, repr=False, compare=False)  # the tokens, for intents.py

    @property
    def has_fields(self) -> bool:
        return self.date is not None or self.slot is not None


@dataclass
class Mention:
    """A day or a time in the message, and whether the customer wants it."""

    start: int
    end: int
    kind: str  # "date" or "slot"
    label: str  # today, weekday, explicit, morning, night, hour, ...
    value: Any = None
    opposite: Any = None  # the slot meant when "after 5" is ruled out
    status: str = "live"  # live, negated or past
    soft: bool = False  # ruled out together with its slot only


@dataclass
class Unit:
    """Neighbouring mentions that belong together: "kal shaam ko"."""

    mentions: list[Mention] = field(default_factory=list)
    status: str | None = None
    found: str | None = None  # where the "not" was: "after" or "before"

    @property
    def start(self) -> int:
        return self.mentions[0].start

    @property
    def end(self) -> int:
        return self.mentions[-1].end

    def day(self) -> Mention | None:
        return next((m for m in self.mentions if m.kind == "date"), None)


class Reader:
    """The compiled word lists of one language, on top of the core ones."""

    def __init__(self, *sources: Mapping[str, Any]) -> None:
        self._sources = sources
        self._patterns: dict[str, re.Pattern[str]] = {}
        self.mentions = {name: self.pattern(name) for name in _NAMED}
        self.mentions |= self._numbered("weekdays", "weekday")
        self.mentions |= self._numbered("months", "month")
        self.numbers = {name: self._numbered(name, name) for name in ("numbers", "half_hours")}

    def words(self, name: str) -> list[str]:
        return [word for source in self._sources for word in source.get(name, ())]

    def pattern(self, name: str) -> re.Pattern[str]:
        if name not in self._patterns:
            self._patterns[name] = matcher(self.words(name))
        return self._patterns[name]

    def _numbered(self, name: str, label: str) -> dict[str, re.Pattern[str]]:
        groups: list[list[str]] = []
        for source in self._sources:
            for index, words in enumerate(source.get(name, ())):
                if index == len(groups):
                    groups.append([])
                groups[index].extend(words)
        return {f"{label}:{index}": matcher(words) for index, words in enumerate(groups)}


@lru_cache(maxsize=32)
def reader_for(code: str | None) -> Reader:
    """Customers mix English and Hindi words into every language, so the core
    lists always apply; so do the unmistakable Roman words of the others, and
    STOP in every language."""
    pack = languages.pack(code)
    return Reader(CORE, ROMAN, *STOP_WORDS.values(), *((pack.understand, pack.roman) if pack else ()))


class Message:
    """One message being read: its tokens, and where each word list matches."""

    def __init__(self, text: str, reader: Reader) -> None:
        self.text = text
        self.reader = reader
        self.tokens = Tokens(normalise(text))
        self.words = self.tokens.words
        self.mentions: list[Mention] = []
        self.used: set[int] = set()  # negators that belong to a day or slot
        self._cover: dict[str, set[int]] = {}
        self._spans: dict[str, list[tuple[int, int]]] = {}
        self.numbers = self._number_words()  # token index -> value

    def __len__(self) -> int:
        return len(self.words)

    def spans(self, name: str) -> list[tuple[int, int]]:
        if name not in self._spans:
            self._spans[name] = self.tokens.spans(self.reader.pattern(name))
        return self._spans[name]

    def at(self, name: str) -> set[int]:
        if name not in self._cover:
            self._cover[name] = {i for start, end in self.spans(name) for i in range(start, end)}
        return self._cover[name]

    def has(self, name: str) -> bool:
        return bool(self.spans(name))

    def is_(self, index: int, *names: str) -> bool:
        return any(index in self.at(name) for name in names)

    def end_of(self, index: int, *names: str) -> int | None:
        """End of a match of one of the lists starting at `index`."""
        ends = [end for name in names for start, end in self.spans(name) if start == index]
        return max(ends, default=None)

    def word(self, index: int) -> str:
        return self.words[index] if 0 <= index < len(self.words) else ","

    def clause(self, index: int) -> range:
        """The tokens between the commas around `index`."""
        start, end = index, index
        while start > 0 and self.words[start - 1] != ",":
            start -= 1
        while end < len(self) and self.words[end] != ",":
            end += 1
        return range(start, end)

    def _number_words(self) -> dict[int, float]:
        """"paanch" -> 5, "अढ़ाई" -> 2.5, "saadhe 5" -> 5.5 (on the last token)."""
        values: dict[int, float] = {}
        for i, word in enumerate(self.words):
            if re.fullmatch(r"\d{1,2}", word):
                values[i] = int(word)
        for kind, patterns in self.reader.numbers.items():
            for name, pattern in patterns.items():
                for start, end in self.tokens.spans(pattern):
                    if end == start + 1:
                        values.setdefault(start, int(name.partition(":")[2]) + (1.5 if kind == "half_hours" else 1))
        for name, extra in (("half_past", 0.5), ("quarter_past", 0.25), ("quarter_to", -0.25)):
            for _start, end in self.spans(name):
                if end in values:
                    values[end] += extra
        return values

    # ------------------------------------------------------------------ days
    def find_mentions(self, now: datetime) -> list[Mention]:
        today = now.date()
        named = {start: (end, name) for start, end, name in longest(self.tokens, self.reader.mentions)}
        found: list[Mention] = []
        taken: set[int] = set()

        def add(start: int, end: int, kind: str, label: str, value: Any, opposite: Any = None) -> None:
            if taken.isdisjoint(range(start, end)):
                taken.update(range(start, end))
                found.append(Mention(start, end, kind, label, value, opposite))

        for start, end, days in self._days_later():
            add(start, end, "date", "relative", today + timedelta(days=days))
        for start, end, value in self._explicit_dates(named, today):
            add(start, end, "date", "explicit", value)
        for start, (end, name) in named.items():
            label, _, index = name.partition(":")
            if name in _RELATIVE:
                add(start, end, "date", name, today + timedelta(days=_RELATIVE[name]))
            elif name == "yesterday":
                add(start, end, "date", name, None)
            elif name == "weekend":
                add(start, end, "date", "weekday", today + timedelta(days=(5 - today.weekday()) % 7))
            elif label == "weekday":
                ahead = (int(index) - today.weekday()) % 7
                if ahead == 0 and self.is_(start - 1, "next"):
                    ahead = 7
                add(start, end, "date", "weekday", today + timedelta(days=ahead))
            elif name in (*SLOTS, "night", "any_slot"):
                add(start, end, "slot", name, name if name in SLOTS else None)
            elif name == "decoys":
                taken.update(range(start, end))
        found.sort(key=lambda m: m.start)
        for time in self._times(taken, found):
            found.append(time)
        found.sort(key=lambda m: m.start)
        return found

    def _day_number(self, index: int) -> tuple[int, int, bool] | None:
        """(day, next token, has an ordinal) for "9", "9th", "9 of"."""
        if not _DAY.fullmatch(self.word(index)) or not 1 <= int(self.word(index)) <= 31:
            return None
        after = index + 1
        ordinal = after < len(self) and self.is_(after, "ordinals")
        after += ordinal
        if self.word(after) == "of":
            after += 1
        return int(self.word(index)), after, ordinal

    def _explicit_dates(self, named, today: date) -> list[tuple[int, int, date]]:
        out: list[tuple[int, int, date]] = []

        def add(start: int, end: int, value: date | None) -> None:
            if value is not None:
                out.append((start, end, value))

        months = {start: (end, int(name.partition(":")[2]) + 1) for start, (end, name) in named.items()
                  if name.startswith("month:")}
        day_words = dict(self.spans("day_words"))
        for i, word in enumerate(self.words):
            if m := _ISO_DATE.fullmatch(word):
                add(i, i + 1, _date(int(m[1]), int(m[2]), int(m[3])))
            elif m := _NUMERIC_DATE.fullmatch(word):
                if m[2] == "." and not m[4]:
                    continue  # 9.30 is a time
                value = _coming(int(m[1]), int(m[3]), today, m[4])
                if m[2] == "/" or m[4] or (value and 0 <= (value - today).days <= 45):
                    if not (self._hour_unit(i + 1) or self.word(i + 1) in ("am", "pm")):
                        add(i, i + 1, value)
            elif i in months:
                end, month = months[i]
                number = self._day_number(end)
                if number and not self._is_time(end, number[1]):
                    add(i, number[1], _coming(number[0], month, today))
            elif i in day_words and (number := self._day_number(day_words[i])):
                add(i, number[1], _this_month(number[0], today))
            elif number := self._day_number(i):
                day, after, ordinal = number
                if after in months:
                    add(i, months[after][0], _coming(day, months[after][1], today))
                elif after in day_words:
                    add(i, day_words[after], _this_month(day, today))
                elif ordinal and not self.is_(after, "ordinal_places"):
                    add(i, after, _this_month(day, today))
                elif self.is_(after, "day_marks") and self.word(after - 1) != "of":
                    add(i, after, _this_month(day, today))  # "12 ko aana"
                elif self.word(i - 1) == "on" and (after >= len(self) or self.word(after) == ","):
                    add(i, after, _this_month(day, today))  # "come on 12"
        return out

    def _is_time(self, index: int, after: int) -> bool:
        return self.word(after) in ("am", "pm") or self._hour_unit(after) is not None or ":" in self.word(index)

    def _days_later(self) -> list[tuple[int, int, int]]:
        """"after 2 days", "do din baad": lists write the number as "#"."""
        numbers = {i: int(value) for i, value in self.numbers.items() if value < 10 and value == int(value)}
        if not numbers:
            return []
        shadow = Tokens(" ".join("#" if i in numbers else word for i, word in enumerate(self.words)))
        out = []
        for start, end in shadow.spans(self.reader.pattern("days_later")):
            count = next((numbers[i] for i in range(start, end) if i in numbers), 0)
            if count:
                out.append((start, end, count))
        return out

    # ----------------------------------------------------------------- times
    def _hour_unit(self, index: int) -> int | None:
        return self.end_of(index, "hour_words")

    def _clock(self, index: int) -> tuple[float, str | None, bool, int] | None:
        """(hour, am/pm, sure it is a time, next token)."""
        m = _HOUR.fullmatch(self.word(index))
        if m and int(m[1]) > 24 or not m and index not in self.numbers:
            return None
        hour = self.numbers[index] if index in self.numbers else int(m[1]) + int(m[2] or 0) / 60
        after, half = index + 1, None
        if self.word(after) in ("am", "pm"):
            half, after = self.word(after), after + 1
        unit = self._hour_unit(after)
        if not m and not (half or unit):
            return None  # a number word is a time only with "baje" or "pm"
        return hour, half, bool(half or unit or (m and m[2])), unit or after

    def _times(self, taken: set[int], days: list[Mention]) -> list[Mention]:
        """Clock times: "5 pm", "11 baje", "after 6", "between 2 and 4", "10-12"."""
        parts = [m for m in days if m.kind == "slot"]
        out: list[Mention] = []
        i = 0
        while i < len(self):
            start, first, last, end, sure = i, None, None, i + 1, False
            i += 1
            if start in taken:
                continue
            if (m := _HOURS.fullmatch(self.word(start))) and int(m[1]) <= 24 and int(m[4]) <= 24:
                half = self.word(end) if self.word(end) in ("am", "pm") else None
                end += half is not None
                unit = self._hour_unit(end)
                first, last = (int(m[1]) + int(m[2] or 0) / 60, None), (int(m[4]) + int(m[5] or 0) / 60, half)
                sure, end = bool(half or unit or m[2]) or m[3] == "-", unit or end
                if m[3] == "/" and not (half or unit):
                    continue
            elif clock := self._clock(start):
                first, sure, end = (clock[0], clock[1]), clock[2], clock[3]
                link = self.end_of(end, "hour_to")
                if link and link not in taken and (other := self._clock(link)):
                    joined = self.word(end) in ("and", "or", "aur", "ya", "और", "या")
                    between = self._before(start, "hour_at") and self._between(start)
                    between = between or self.end_of(other[3], "hour_between_post") is not None
                    if not joined or between or sure or other[2]:
                        last, end = (other[0], other[1]), other[3]
                        sure = sure or other[2] or between
            if first is None:
                continue
            after, before = self._relation(start, end)
            if before[0] and self._busy_until(start, before[1]):
                after, before = (True, before[1], before[2]), (False, end, start)
            end = max(end, after[1], before[1])
            part = self._part_next_to(start, end, parts)
            if part is not None:
                part.start, part.end = min(part.start, start), max(part.end, end)
                taken.update(range(start, end))
                i = end
                continue
            placed = after[0] or before[0] or self._before(start, "hour_at") or last is not None
            if not (sure or (placed and self._closes(end))):
                continue
            slot, opposite, label = _slot_for(first, last, "after" if after[0] else "before" if before[0] else None)
            begin = min(start, after[2], before[2])
            taken.update(range(begin, end))
            out.append(Mention(begin, end, "slot", label, slot, opposite))
            i = end
        return out

    def _between(self, start: int) -> bool:
        return self.word(start - 1) == "between"

    def _before(self, start: int, name: str) -> bool:
        return start > 0 and self.is_(start - 1, name)

    def _relation(self, start: int, end: int):
        """"after 5", "5 ke baad", "before 11", "11 baje se pehle":
        for each of after and before, (found, end token, start token)."""
        lead = start - 1 if self._before(start, "hour_at") or self.word(start - 1) == "the" else start
        out = []
        for name in ("after", "before"):
            begin = next((s for s, e in self.spans(f"hour_{name}_pre") if e == lead), None)
            stop = self.end_of(end, f"hour_{name}_post")
            if stop is None and self.is_(end - 1, f"hour_{name}_post"):
                stop = end  # the ending is part of the hour word: மணிக்குள்ள
            out.append((begin is not None or stop is not None, stop or end, start if begin is None else begin))
        if out[0][0] and out[1][0]:  # "not before" also contains "before"
            out[1 if out[0][2] <= out[1][2] else 0] = (False, end, start)
        return out

    def _busy_until(self, start: int, end: int) -> bool:
        """"I have office till 5", "5 baje tak aati hoon, uske baad aana": after 5."""
        busy = any(self.is_(i, "busy") for i in self.clause(start) if i < start)
        return busy or any(s >= end for s, _ in self.spans("after_that"))

    def _part_next_to(self, start: int, end: int, parts: list[Mention]) -> Mention | None:
        """The day part a clock time belongs to: "subah 10 baje", "6 in the evening"."""
        small = ("filler", "hour_at", "hour_after_pre", "hour_before_pre")
        left, right = start - 1, end
        while left >= 0 and self.is_(left, *small):
            left -= 1
        while right < len(self) and self.is_(right, "filler"):
            right += 1
        for part in parts:
            if part.label != "any_slot" and (part.start <= left < part.end or part.start == right):
                return part
        return None

    def _closes(self, index: int) -> bool:
        """A number that ends its phrase is a time ("after 5"); "after 5 calls" is not."""
        return index >= len(self) or self.word(index) == "," or index in {m.start for m in self.mentions} or self.is_(
            index, "ask", "filler", "join", "but", "neutral", "not_before", "not_after", "yes", "no", "today", "tomorrow",
            "day_after", *SLOTS,
        )

    # ------------------------------------------------- what is ruled out
    def settle(self) -> None:
        units = self._units()
        self._owner = {i: unit for unit in units for i in range(unit.start, unit.end)}
        for unit in units:
            forward = self._forward(unit)
            if forward in ("negated", "past"):
                unit.status, unit.found = forward, "after"
                continue
            backward = self._backward(unit, forward)
            if backward:
                unit.status, unit.found = backward, "before"
        # "tomorrow and monday not possible", "not tomorrow or monday"
        for first, second in zip(units, units[1:], strict=False):
            gap = range(first.end, second.start)
            if all(self.is_(i, "join", "filler") for i in gap) and first.day() and second.day():
                if second.status and second.found == "after" and first.status is None:
                    first.status = second.status
                elif first.status and first.found == "before" and second.status is None:
                    second.status = first.status
        for unit in units:
            self._apply(unit)

    def _units(self) -> list[Unit]:
        units: list[Unit] = []
        for mention in self.mentions:
            previous = units[-1] if units else None
            if previous:
                gap = range(previous.end, mention.start)
                last = previous.mentions[-1]
                if not gap and mention.kind == last.kind == "date" and (
                    mention.value == last.value or {mention.label, last.label} == {"weekday", "explicit"}
                ):  # "monday 11 jan" is one day
                    keep = mention if mention.label == "explicit" else last
                    last.label, last.value, last.end = keep.label, keep.value, mention.end
                    mention.status = "merged"
                    continue
                if mention.kind not in {m.kind for m in previous.mentions} and all(
                    self.is_(i, "filler", "hour_at", "but") and self.word(i) not in ("so", "if", ",") for i in gap
                ):
                    previous.mentions.append(mention)
                    continue
            units.append(Unit([mention]))
        self.mentions = [m for m in self.mentions if m.status != "merged"]
        return units

    def _forward(self, unit: Unit) -> str | None:
        i = unit.end
        while i < len(self):
            word = self.words[i]
            if word == "," or i in self._owner:
                return None
            if self.is_(i, "but") and not (self.is_(i, "particles") and i == unit.end) and not self.is_(i, "neutral"):
                return None
            if self.is_(i, "neutral"):
                i += 1
                continue
            if self.is_(i, "said"):
                return None  # "monday bola tha": I said Monday
            if self.is_(i, "since") and i == unit.end and unit.day() is None:
                return "past"  # "subah se wait kar raha hoon"
            if self.is_(i, "busy") and unit.day() is None:
                return "negated"  # "evening I have class"
            if self.is_(i, "not_past"):
                return "past"
            after, before = self.is_(i, "not_after"), self.is_(i, "not_before") or word == "no"
            if after or before:
                if self.is_(i, "softeners") and not self.is_(i + 1, "ask"):
                    i += 1  # "kal aana na": please do
                    continue
                following = i + 1
                while following < len(self) and following not in self._owner and self.is_(following, "filler"):
                    following += 1
                if not after and word != "no" and following in self._owner:
                    return None  # "come tomorrow not today": the "not" is about the next day
                self.used.add(i)
                return "negated"
            if self.is_(i, "ask"):
                return self._after_verb(i)
            if self.is_(i, "past"):
                return "past"
            i += 1
        return None

    def _after_verb(self, index: int) -> str | None:
        """"kal aana" asks for the day, "kal aana mat" and "kal aana possible nahi" rule it out."""
        i = index + 1
        while i < len(self) and i not in self._owner and self.words[i] != "," and self.is_(i, "ask", "filler", "be"):
            if self.is_(i, "not_after", "but"):
                break
            i += 1
        if i < len(self) and i not in self._owner and not self.is_(i, "neutral", "but"):
            if self.is_(i, "not_after") and not self.is_(i, "softeners"):
                self.used.add(i)
                return "negated"
            if self.is_(i, "not_before") and self.is_(i + 1, "ask"):
                return "negated"
        if i in self._owner and self.is_(index, "ask_first") and i - index <= 3:
            return None  # "tomorrow come monday": the verb belongs to the next day
        return "ask"

    def _backward(self, unit: Unit, forward: str | None) -> str | None:
        day = unit.day()
        future = day is not None and day.label not in ("today", "now", "yesterday")
        verbs: list[int] = []
        past = False
        if self.word(unit.start - 1) == "since":
            return "past"
        if self.is_(unit.start - 1, "softeners") and (
            self.word(unit.start - 2) == "," or len(self.at("softeners")) > 1
        ):
            return "negated"  # "na kal na parso": neither
        for i in range(unit.start - 1, -1, -1):
            word = self.words[i]
            if word == "," or i in self._owner:
                return None
            if self.is_(i, "but") and not self.is_(i, "particles", "neutral"):
                return None
            if verbs and word == "please":
                return None  # "not at home please come tomorrow"
            if i in self.used or self.is_(i, "neutral"):
                continue
            if self.is_(i, "not_past"):
                if not future:
                    return "past"
                past = True
            elif self.is_(i, "not_before"):
                if past and future:
                    continue
                if verbs and not all(v - 1 <= i or self.is_(v - 1, "link", "not_before") for v in verbs):
                    return None  # "can't take calls come tomorrow"
                unknown = [j for j in range(i + 1, unit.start) if not self.is_(j, "aux", "filler", "ask", "hour_at")]
                if forward == "ask" and unknown:
                    return None  # "phone not working tomorrow is fine"
                return "negated"
            elif self.is_(i, "not_after"):
                between = range(i + 1, unit.start)
                if forward is None and between and all(self.is_(j, "ask", "filler", "be") for j in between) and any(
                    self.is_(j, "ask", "be") for j in between
                ):
                    self.used.add(i)
                    return "negated"  # "mat aana kal"
                return None
            elif self.is_(i, "ask"):
                verbs.append(i)
            elif self.is_(i, "past"):
                if not future and not verbs:
                    return "past"
                past = True
        return None

    def wanted_now(self, mention: Mention) -> bool:
        """"abhi bhej do" asks for today; "no cash right now", "abhi link bhejo" do not."""
        clause = self.clause(mention.start)
        if any(self.is_(i, "prepaid") for i in clause):
            return False
        return len(self) <= 3 or any(self.is_(i, "deliver_verbs") for i in clause)

    def someone_else(self, days: list[Mention]) -> bool:
        """"I won't be home tomorrow but my father will, you can come"."""
        ruled_out = [m for m in days if m.status == "negated" and m.label != "now"]
        for start, end in self.spans("receivers"):
            if not ruled_out or start < ruled_out[-1].end:
                continue
            clause = self.clause(start)
            if not any(self.is_(i, *_PRESENCE) for i in clause if i >= start):
                if clause.stop > end and self.is_(clause.stop - 1, "aux"):
                    return True  # "but my father will"
                return any(self.is_(i, "receives") for i in range(end, len(self)))
        return False

    def _apply(self, unit: Unit) -> None:
        for mention in unit.mentions:
            if mention.label == "yesterday" or unit.status == "past":
                mention.status = "past"
            elif unit.status == "negated":
                if mention.kind == "slot" and mention.opposite:
                    mention.value, mention.label = mention.opposite, "hour"  # "not before 5" is after 5
                else:
                    mention.status = "negated"
                    mention.soft = mention.kind == "date" and len(unit.mentions) > 1


def _date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _coming(day: int, month: int, today: date, year: str | None = None) -> date | None:
    """Day and month as a date near today (December may mean last or next year)."""
    if year:
        return _date(int(year) + (2000 if len(year) == 2 else 0), month, day)
    value = _date(today.year, month, day)
    if value and (today - value).days > 180:
        value = _date(today.year + 1, month, day)
    return value


def _this_month(day: int, today: date) -> date | None:
    """"9 tarikh": this month, or the next one when that day has passed."""
    month, year = today.month, today.year
    if day < today.day:
        month, year = (1, year + 1) if month == 12 else (month + 1, year)
    return _date(year, month, day)


def _slot_at(hour: float) -> str | None:
    # Assumed slot hours; the TMS only names the slots.
    if 9 <= hour < 12:
        return "morning"
    if 12 <= hour < 16:
        return "afternoon"
    return "evening" if 16 <= hour < 20 else None


def _hour24(hour: float, half: str | None) -> float | None:
    if half:
        return hour % 12 + (12 if half == "pm" else 0)
    if 1 <= hour < 8:
        return hour + 12  # nobody delivers at 5 am
    return None if 8 <= hour < 9 else hour  # 8 could be either


def _slot_for(first, last, relation) -> tuple[str | None, str | None, str]:
    """(slot, slot if ruled out, label) for a clock time or range."""
    if last is not None:
        low, high = first[0], last[0]
        half = last[1]
        end = _hour24(high, half) if half or not 8 <= high < 9 else (20.0 + high - 8 if low < 8 else 8.0)
        begin = _hour24(low, first[1] or half)
        if begin is None:
            begin = low
        if end is not None and begin > end:
            begin = low if low < end else begin - 12
        if end is None:
            return None, None, "unavailable"
        if end - begin >= 6:
            return None, None, "any_slot"
        slot = _slot_at((begin + end) / 2)
        return slot, None, "hour" if slot else "unavailable"
    hour = _hour24(*first)
    if hour is None:
        if relation == "before":
            hour = 20.0 + first[0] - 8  # "before 8" is the evening
        else:
            return None, None, "ambiguous"
    later = _slot_at(hour + 0.5)
    earlier = _slot_at(max(9.0, hour - 1.5)) if hour > 9 else None
    slot, opposite = {"after": (later, earlier), "before": (earlier, later)}.get(relation, (_slot_at(hour), None))
    return slot, opposite, "hour" if slot else "unavailable"


def parse(text: str, now_ist: datetime, hint: str | None = None) -> Parsed:
    """Read one customer message. `hint` is the conversation's language: it
    settles scripts shared by two languages, and Roman typing."""
    language, unsupported = languages.identify(text, hint)
    message = Message(text, _reader(language, hint))
    if language is None and unsupported is None:
        language = _latin_language(message.words, hint)
    parsed = Parsed(language=language, unsupported=unsupported, message=message)
    message.mentions = message.find_mentions(now_ist)
    verdict = optout.read(message)
    if verdict == optout.STOP:
        parsed.stop = True
        return parsed
    parsed.refuses = verdict == optout.REFUSAL
    message.settle()
    _read_fields(message, now_ist, parsed)
    _read_answer(message, parsed)
    return parsed


def _reader(language: str | None, hint: str | None) -> Reader:
    code = language if languages.pack(language) or language in ("hi", "ta") else hint
    return reader_for(code if languages.pack(code) else None)


def _read_fields(message: Message, now: datetime, parsed: Parsed) -> None:
    slots = [m for m in message.mentions if m.kind == "slot" and m.status == "live"]
    days = [m for m in message.mentions if m.kind == "date"]
    live = [m for m in days if m.status == "live"]
    if len(live) > 1:
        live = [m for m in live if m.label != "now"] or live
    elif live and live[0].label == "now" and not message.wanted_now(live[0]):
        live = []
    if not live and any(m.value for m in slots):
        # "kal subah nahi, shaam ko": only the morning was ruled out
        live = [m for m in days if m.status == "negated" and m.soft]
    if not live and message.someone_else(days):
        live = [m for m in days if m.status == "negated" and m.label != "now"]
    if live:
        chosen = live[-1]
        if chosen.label == "tomorrow" and now.hour < 4:
            parsed.date_ambiguous = True  # just after midnight: today or tomorrow?
        else:
            parsed.date = chosen.value
            parsed.date_kind = {"weekday": "weekday", "explicit": "explicit", "next_week": "next_week"}.get(
                chosen.label, "relative"
            )
    else:
        parsed.date_negated = any(m.status == "negated" for m in days)
        parsed.past_day = any(
            m.label == "yesterday" and not any(message.is_(i, "past", "not_past") for i in message.clause(m.start))
            for m in days  # "I was out yesterday" only explains
        )
    named = [m for m in slots if m.value]
    if named:
        parsed.slot = named[-1].value
    else:
        labels = {m.label for m in slots}
        parsed.slot_any = "any_slot" in labels
        parsed.slot_unavailable = bool(labels & {"night", "unavailable"})
        parsed.hour_ambiguous = "ambiguous" in labels


def _read_answer(message: Message, parsed: Parsed) -> None:
    spoken = [i for i, w in enumerate(message.words) if w != ","]
    alone = len(spoken) == 1
    neutral = message.at("neutral") | message.at("keep_order")
    refusing = message.at("no_alone")  # "na" is a softener inside a sentence, a no by itself
    parsed.no = bool(message.at("no") - neutral) or (
        bool(refusing) and all(i in refusing or message.is_(i, "filler", "vocatives") for i in spoken)
    )
    agreed = message.at("yes") | (message.at("yes_alone") if alone or len(spoken) == 2 else set())
    for start, _end in message.spans("do_it"):
        before = start - 1
        while before >= 0 and message.is_(before, "filler", "yes", "do_it"):
            before -= 1
        owner = any(m.start <= before < m.end for m in message.mentions)
        if before < 0 or message.word(before) == "," or owner or message.is_(before, "do_it_objects"):
            agreed = agreed | {start}
    if agreed and ("?" in message.text or "؟" in message.text or message.has("questions")):
        agreed = agreed - message.at("weak_yes")  # "is it confirmed?" is not a yes
    parsed.yes = bool(agreed) and not parsed.no
    parsed.changes = message.has("change")


def detect_language(text: str, hint: str | None = None) -> str | None:
    """The language a message is written in, or None when it does not show."""
    language, unsupported = languages.identify(text, hint)
    if language or unsupported:
        return language
    return _latin_language(normalise(text).split(), hint)


def _latin_language(words: list[str], hint: str | None) -> str | None:
    tokens = [w for w in words if re.fullmatch(r"[a-z']+", w)]
    if not tokens or languages.typed_in_roman(tokens, hint):
        return None  # the reply stays in the conversation's language
    if any(t in HINGLISH_MARKERS for t in tokens):
        return "hinglish"
    if any(t in ENGLISH_STRONG for t in tokens) or len(tokens) >= 3:
        return "en"
    return None
