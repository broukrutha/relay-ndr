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
from bisect import bisect_left
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import cached_property, lru_cache
from typing import Any

from relay.conversation import languages, optout, speak
from relay.conversation.address import holds_address
from relay.conversation.lexicon import (
    CORE,
    ENDS_A_NAME,
    ENGLISH_COMMON,
    ENGLISH_STRONG,
    FRIENDLY,
    HINDI_ALONE,
    HINDI_FUTURE,
    HINGLISH_MARKERS,
    IN_NAMES,
    PLACE_JOINERS,
    PLACE_WORDS,
    ROMAN,
    SAID_EVERYWHERE,
    SHARED_WITH_HINDI,
)
from relay.conversation.policy import MAX_DAYS_AHEAD, check_booking, slot_at
from relay.conversation.scripts import normalise
from relay.conversation.spelling import settle_venam
from relay.conversation.stop_words import STOP_WORDS
from relay.conversation.vocabulary import Tokens, longest, matcher

SLOTS = ("morning", "afternoon", "evening")
_RELATIVE = {"today": 0, "now": 0, "tomorrow": 1, "day_after": 2, "next_week": 7}
_PARTS = (*SLOTS, "night", "any_slot")
# What a customer does in a day, and the part of the day after and before it
_ROUTINES = {
    "work": {"after": "evening", "before": "morning"},
    "school": {"after": "afternoon", "before": "morning"},
    "breakfast": {"after": "morning", "before": "morning"},
    "meal": {"after": "afternoon", "before": "morning"},
    "dinner": {"after": "night", "before": "evening"},
}
_ALL = frozenset("any all anyday anytime anything everything everyday whenever".split())
_RATHER = frozenset("best better prefer preferred preferable preferably ideal ideally".split())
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
    day_any: bool = False  # "any day", "whenever you can"
    soon: bool = False  # "fast", "jaldi bhejo": the first slot that is open
    slot_unavailable: bool = False
    hour_ambiguous: bool = False
    excludes: tuple[Any, ...] = ()  # days and slots that were ruled out
    speak: str | None = None  # the language they ask for by name ("Telugu lo cheppandi")
    message: Message | None = field(default=None, repr=False, compare=False)  # the tokens, for intents.py

    @property
    def has_fields(self) -> bool:
        return self.date is not None or self.slot is not None

    @property
    def other_time(self) -> bool:
        """Says something about time that is no usable day or slot: "at night"."""
        return bool(
            self.date_ambiguous or self.past_day or self.slot_unavailable or self.hour_ambiguous or self.excludes
        )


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
    soft: bool = False  # not ruled out for good: "kal subah nahi", "kal shaadi hai"


@dataclass
class Unit:
    """Neighbouring mentions that belong together: "kal shaam ko"."""

    mentions: list[Mention] = field(default_factory=list)
    status: str | None = None  # negated, past, or busy: something else is on that day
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
        self.days = {name: self.pattern(name) for name in (*_RELATIVE, "yesterday", "weekend", "decoys")}
        self.days |= self._numbered("weekdays", "weekday") | self._numbered("months", "month")
        self.parts = {name: self.pattern(name) for name in (*_PARTS, "decoys")}
        self.numbers = {name: self._numbered(name, name) for name in ("numbers", "half_hours", "hour_numbers")}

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


_DELIVERY_TALK = (
    "deliver_verbs", "hour_words", "parcel", "calls", "booking", "prepaid", "no_online", "address", "home", "delivery_talk",
)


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
        self.hours: set[int] = set()  # number words that say "o'clock" themselves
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
        after = bisect_left(self._commas, index)
        end = self._commas[after] if after < len(self._commas) else max(index, len(self))
        return range(self._commas[after - 1] + 1 if after else 0, end)

    @cached_property
    def elsewhere(self) -> bool:
        """They name another place for the parcel: a whole address, or somebody else's house."""
        from relay.conversation.questions import another_house

        sent = self.has("deliver_verbs")
        return holds_address(self.text, sent=sent) or (sent and another_house(self))

    @cached_property
    def _commas(self) -> list[int]:
        return [i for i, word in enumerate(self.words) if word == ","]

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
                        if kind == "hour_numbers":
                            self.hours.add(start)  # পাঁচটায়, ఐదింటికి
        for name, extra in (("half_past", 0.5), ("quarter_past", 0.25), ("quarter_to", -0.25)):
            for _start, end in self.spans(name):
                if end in values:
                    values[end] += extra
        return values

    # ------------------------------------------------------------------ days
    def find_mentions(self, now: datetime) -> list[Mention]:
        """Days and parts of a day are looked up apart, so one word can name
        both: "this evening", రేప్పొద్దున్న (tomorrow morning)."""
        today = now.date()
        named = {start: (end, name) for start, end, name in longest(self.tokens, self.reader.days)}
        parts = {start: (end, name) for start, end, name in longest(self.tokens, self.reader.parts)}
        found: list[Mention] = []
        taken: dict[str, set[int]] = {"date": set(), "slot": set()}

        def add(start: int, end: int, kind: str, label: str, value: Any) -> None:
            if taken[kind].isdisjoint(range(start, end)):
                taken[kind].update(range(start, end))
                found.append(Mention(start, end, kind, label, value))

        for start, end, days in self._days_later():
            add(start, end, "date", "relative", today + timedelta(days=days))
        for start, end, value in self._explicit_dates(named, today):
            add(start, end, "date", "explicit", value)
        for start, (end, name) in named.items():
            label, _, index = name.partition(":")
            if name in _RELATIVE and not self._any_day_after(start, end):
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
        for start, (end, name) in parts.items():
            if name != "decoys" and not self._names_place(start, end):
                add(start, end, "slot", name, name if name in SLOTS else None)
        for start, end in self.spans("that_day"):  # "saturday I'm away, that day won't work"
            earlier = [m for m in found if m.kind == "date" and m.end <= start and m.value]
            if earlier:
                add(start, end, "date", "that_day", max(earlier, key=lambda m: m.start).value)
        for start, end in self.spans("next_day"):  # "we are back on sunday, the next day is fine"
            earlier = [m for m in found if m.kind == "date" and m.end <= start and m.value]
            if earlier:  # over "day after" in "the day after that"
                found = [m for m in found if m.kind != "date" or m.end <= start or m.start >= end]
                taken["date"] -= set(range(start, end))
                add(start, end, "date", "next_day", max(earlier, key=lambda m: m.start).value + timedelta(days=1))
        for m in found:  # "kal" is both: "kal se wait kar raha hoon" is since yesterday
            started = self.is_(m.end, "since") or self.is_(m.end - 1, "from_day")
            if m.label == "tomorrow" and started and any(self.is_(i, "waiting") for i in self.clause(m.start)):
                m.label, m.value = "yesterday", None
        found.sort(key=lambda m: m.start)
        decoys = {i for start, (end, name) in (*named.items(), *parts.items()) if name == "decoys" for i in range(start, end)}
        found += self._times(taken["date"] | taken["slot"] | decoys, found)
        found += self._routines([m for m in found if m.kind == "slot"])
        return sorted(found, key=lambda m: m.start)

    def _any_day_after(self, start: int, end: int) -> bool:
        """The "day after" of "any day after 5 pm" is not the day after tomorrow."""
        any_day = any(s <= start < e for s, e in self.spans("any_day")) or self.word(start - 1) in ("each", "every", "one", "some")
        return any_day and self.words[start:end] == ["day", "after"]

    def _routines(self, said: list[Mention]) -> list[Mention]:
        """"after work", "office jaane se pehle", "భోజనం తర్వాత": a part of the day
        told by what the customer does then. A time in the same clause says it better."""
        found = [(start, end, slot) for slot in SLOTS for start, end in self.spans(f"routine_{slot}")]
        for doing, slots in _ROUTINES.items():
            for start, end in self.spans(doing):
                for relation, slot in slots.items():
                    before = [(s, e) for s, e in self.spans(f"{relation}_doing_pre") if start - 5 <= e <= start]
                    after = [(s, e) for s, e in self.spans(f"{relation}_doing") if end <= s <= end + 3]
                    if before and self._together(before[-1][1], start):
                        found.append((before[-1][0], end, slot))
                    if after and self._together(end, after[0][0]):
                        stop = after[0][1]
                        for s, e in after:  # "முடிஞ்சு வந்ததும்", "khatam karke aane ke baad"
                            stop = e if s <= stop else stop
                        found.append((start, stop, slot))
        out: list[Mention] = []
        for start, end, slot in sorted(found, key=lambda f: (f[0] - f[1], f[0])):
            clause = self.clause(start)
            named = any(m.start in clause or m.start < end and start < m.end for m in (*said, *out))
            if not named and not self._names_place(start, end):
                out.append(Mention(start, end, "slot", slot, slot if slot in SLOTS else None))
        return out

    def _together(self, start: int, end: int) -> bool:
        """No comma and no "am", "is" or "in" between them: "I am in office, come later"."""
        return not any(self.word(i) == "," or self.is_(i, "still_doing") for i in range(start, end))

    def _names_place(self, start: int, end: int) -> bool:
        """"near evening market", "evening star hotel ke paas": a name, not a time."""
        if self.is_(start - 1, "place_near") or (self.word(start - 1) == "the" and self.is_(start - 2, "place_near")):
            return end < len(self) and self.word(end) != "," and not self.is_(end, "filler", "ask", "deliver_verbs")
        clause = self.clause(start)
        beside = [s for s, _ in self.spans("place_beside") if s in clause and s >= end]
        if not beside or beside[0] - end > 3 or any(self.is_(i, "ask", "deliver_verbs") for i in clause):
            return False
        days = any(self.tokens.covered(p) & set(clause) for name, p in self.reader.days.items() if name != "decoys")
        return not days and not self.is_(end, "filler", "hour_words", "place_beside")

    def _day_number(self, index: int) -> tuple[int, int, bool] | None:
        """(day, next token, has an ordinal) for "9", "9th", "9 of"."""
        if not _DAY.fullmatch(self.word(index)) or not 1 <= int(self.word(index)) <= 31:
            return None
        after = index + 1
        ordinal = after < len(self) and (
            self.is_(after, "ordinals") or (self.is_(after, "ordinals_typed") and self.is_(after + 1, "day_words"))
        )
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
        houses = self._house_numbers()
        for i, word in enumerate(self.words):
            if m := _ISO_DATE.fullmatch(word):
                add(i, i + 1, _date(int(m[1]), int(m[2]), int(m[3])))
            elif m := _NUMERIC_DATE.fullmatch(word):
                if (m[2] == "." and not m[4]) or i in houses:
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
                elif day > 12 and self._part_starts(after):
                    add(i, after, _this_month(day, today))  # "26 morning"
                elif self.is_(after, "day_marks") and self.word(after - 1) != "of":
                    add(i, after, _this_month(day, today))  # "12 ko aana"
                elif self.word(i - 1) == "on" and (after >= len(self) or self.word(after) == ","):
                    add(i, after, _this_month(day, today))  # "come on 12"
        return out

    def _part_starts(self, index: int) -> bool:
        return any(start == index and name in SLOTS for start, _, name in longest(self.tokens, self.reader.parts))

    def _house_numbers(self) -> set[int]:
        """"house no 14/2, not 12/4": numbers like these are no dates."""
        numbers = [
            i for i, word in enumerate(self.words)
            if _NUMERIC_DATE.fullmatch(word)
            and self.word(i - 1) != "on" and not self.is_(i + 1, "day_marks", "day_words")
        ]
        housed = any(
            self.is_(j, "place_house") or (self.is_(j, "place_number") and self.word(j) != "no")
            for i in numbers for j in range(max(self.clause(i).start, i - 3), i)
        )
        return set(numbers) if housed else set()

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
        named = unit or index in self.hours
        if not m and not (half or named):
            return None  # a number word is a time only with "baje" or "pm"
        if self.is_(unit or after, "parcel"):
            return None  # "my 2 orders", "২টা পার্সেল"
        return hour, half, bool(half or named or (m and m[2])), unit or after

    def _times(self, taken: set[int], days: list[Mention]) -> list[Mention]:
        """Clock times: "5 pm", "11 baje", "after 6", "between 2 and 4", "10-12"."""
        parts = [m for m in days if m.kind == "slot"]
        starts = {m.start for m in days}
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
            clause = self.clause(start)
            if not any(m.kind == "date" for m in days) and any(j in clause for j in self.at("leaves_home")):
                continue  # "I leave for work at 9" is no wish for 9
            if before[0] and last is None and first[1] is None and 8 <= first[0] < 11 and any(j in clause for j in self.at("job")):
                first = (first[0], "pm")  # "I work till 9": nobody comes home from work at 9 am
            if before[0] and (self._busy_until(start, before[1]) or self._home_by(start, before[1])):
                after, before = (True, before[1], before[2]), (False, end, start)
            end = max(end, after[1], before[1])
            part = self._part_next_to(start, end, parts)
            relation = "after" if after[0] else "before" if before[0] else None
            if part is not None:
                part.start, part.end = min(part.start, start), max(part.end, end)
                if last is None and _in_the_evening(part.label, first[0], relation):
                    part.label = part.value = "evening"
                taken.update(range(start, end))
                i = end
                continue
            placed = after[0] or before[0] or self._before(start, "hour_at") or last is not None
            if end >= len(self) and 1 <= first[0] <= 12:  # "tomorrow 11", but not "friday 25"
                placed = placed or any(m.kind == "date" and m.end == start and m.value and m.value.day != first[0] for m in days)
            if not (sure or (placed and self._closes(end, starts))):
                continue
            slot, opposite, label = _slot_for(first, last, relation)
            begin = min(start, after[2], before[2])
            taken.update(range(begin, end))
            out.append(Mention(begin, end, "slot", label, slot, opposite))
            i = end
        return out

    def only(self, name: str) -> bool:
        """The message is one entry of a list and nothing else."""
        words = [i for i, word in enumerate(self.words) if word != "," and not self.is_(i, "vocatives", "filler")]
        return bool(words) and self.at(name).issuperset(words)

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

    def _home_by(self, start: int, end: int) -> bool:
        """"I'll be home by 5", "5 baje tak ghar pahunchunga": free after 5."""
        arrives = self.at("gets_home")
        return any(i in arrives for i in self.clause(start) if start - 4 <= i < start or end <= i < end + 3)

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

    def _closes(self, index: int, starts: set[int]) -> bool:
        """A number that ends its phrase is a time ("after 5"); "after 5 calls" is not."""
        return index >= len(self) or self.word(index) == "," or index in starts or self.is_(
            index, "ask", "filler", "join", "but", "neutral", "not_before", "not_after", "yes", "no", "today", "tomorrow",
            "day_after", *SLOTS,
        )

    # ------------------------------------------------- what is ruled out
    def settle(self) -> None:
        units = self._units()
        self._owner = {i: unit for unit in units for i in range(unit.start, unit.end)}
        for unit in units:
            forward = self._forward(unit)
            if forward in ("negated", "past", "busy"):
                unit.status, unit.found = forward, "after"
                continue
            backward = self._backward(unit, forward)
            if backward:
                unit.status, unit.found = backward, "before"
        for unit in units:  # "tomorrow i am out whole day": tomorrow is taken as well
            if unit.status == "busy" and unit.day() is None and self._all_day(unit):
                clause = self.clause(unit.start)
                days = [other for other in units if other.day() and other.start in clause]
                if any(day.status for day in days) or any(self.is_(i, "deliver_verbs", "do_it") for i in clause):
                    continue  # "aaj din bhar busy hu kal aana"
                for day in ([day for day in days if day.end <= unit.start][-1:] or days[:1]):
                    if day.end <= unit.start or self._forward(day) != "ask":
                        day.status, day.found = "busy", unit.found
        # "tomorrow and monday not possible", "not tomorrow or monday"
        for first, second in zip(units, units[1:], strict=False):
            gap = range(first.end, second.start)
            if all(self.is_(i, "join", "filler") for i in gap) and first.day() and second.day():
                if second.status and second.found == "after" and first.status is None:
                    first.status = second.status
                elif first.status and first.found == "before" and second.status is None and (gap or len(second.mentions) == 1):
                    # but "not today tomorrow evening" asks for tomorrow evening
                    second.status = first.status
        for unit in units:
            self._apply(unit)
        for i, mention in enumerate(self.mentions):
            if mention.label == "that_day" and mention.status != "live":
                for earlier in self.mentions[:i]:  # "saturday I'm away, that day won't work"
                    if earlier.value == mention.value and earlier.status == "live":
                        earlier.status = mention.status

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
                told = last.label == "any_slot" and self.is_(last.start, "whole_day") and any(unit.day() for unit in units[:-1])
                if told:  # "today I am out whole day, tomorrow evening ok" without the comma
                    units.append(Unit([mention]))
                    continue
                if mention.kind not in {m.kind for m in previous.mentions} and not self._all_but(mention.start) and all(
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
            if self.is_(i, "but", "particles") and not self.is_(i, "neutral"):
                if self.is_(i, "particles") and all(self.is_(j, "filler", "particles") for j in range(unit.end, i)):
                    i += 1  # "kal to nahi", "کل کا دن تو نہیں"
                    continue
                if self.is_(i, "but"):
                    return None
            if self.is_(i, "neutral"):
                i += 1
                continue
            if self.is_(i, "said"):
                return None  # "monday bola tha": I said Monday
            if self.is_(i, "since") and i == unit.end and unit.day() is None:
                return "past"  # "subah se wait kar raha hoon"
            if self.is_(i, "busy") and unit.day() is None and self._nothing_asked(i) and not self.is_(unit.start - 1, "deliver_verbs"):
                return "negated"  # "evening I have class"
            if self.is_(i, "events", "weather", "unwell", "loss") and self._nothing_asked(i):
                return "busy"  # "kal shaadi hai"
            if self.is_(i, "busy", "engaged") and self._all_day(unit) and self._nothing_asked(i):
                self.used.add(i)
                return "busy"  # "din bhar bahar rehta hoon"
            if self.is_(i, "not_past"):
                return "past"
            after, before = self.is_(i, "not_after"), self.is_(i, "not_before") or word == "no"
            if after or before:
                if self.is_(i, "softeners") and not self.is_(i + 1, "ask"):
                    i += 1  # "kal aana na": please do
                    continue
                following = self.end_of(i, "not_before") or i + 1  # "evening instead of morning"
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

    def _all_day(self, unit: Unit) -> bool:
        """"All day" tells how long something takes, unless they are there to take the parcel."""
        if any(self.is_(i, "there_all_day") for i in self.clause(unit.start)):
            return False
        return any(self.is_(m.start, "whole_day") for m in unit.mentions if m.label == "any_slot")

    def _nothing_asked(self, index: int) -> bool:
        """"kal shaadi hai" only tells us about the day; "kal shaadi ke baad aana" asks for it."""
        i = self.end_of(index, "events", "weather", "unwell", "loss") or index + 1
        if self.is_(i, "hour_after_post", "hour_before_post"):
            return False
        if any(self.is_(j, "after_doing_pre", "before_doing_pre") for j in (index - 1, index - 2)):
            return False  # "tomorrow after my meeting"
        while i < len(self) and self.words[i] != "," and i not in self._owner and not self.is_(i, "but"):
            if self.is_(i, "deliver_verbs", "do_it"):
                return False
            i += 1
        return True

    def _all_but(self, start: int) -> bool:
        """"Any day but Monday", "anything but the morning": all except that one. Not "any day but Monday
        is best", nor "I can't do any day but Monday", nor "any day but in the evening"."""
        i = start - 1
        while i > 0 and self.words[i] in ("on", "in", "the"):
            i -= 1
        if i < 1 or self.words[i] != "but":
            return False
        clause = self.clause(start)
        if any(self.is_(j, "no", "not_before") for j in clause if j < i) or any(self.words[j] in _RATHER for j in clause if j > start):
            return False
        what = self.words[i - 1]
        if what in ("day", "days", "anyday", "everyday") and any(m.start == start and m.kind == "slot" for m in self.mentions):
            return False
        return what in _ALL or (what in ("day", "days", "time", "slot", "slots") and self.word(i - 2) in ("any", "all", "every"))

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
        if self._all_but(unit.start):
            return "negated"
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
            if self.is_(i, "events", "weather", "unwell", "loss") and forward is None and not verbs and self._nothing_asked(i):
                if unit.mentions[0].label != "hour":  # "office till 5" is after 5 already
                    return "busy"  # "I have an exam tomorrow"
            told = forward is None and all(self.is_(v, "be") for v in verbs)
            if told and self.is_(i, "busy", "engaged") and self._all_day(unit) and self._nothing_asked(i):
                self.used.add(i)
                return "busy"  # "new job, running around full day"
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

    # ------------------------------------------------------ "not" beside a verb
    def negator(self, index: int, reach: int = 4) -> int | None:
        """The "not" that belongs to the words just before `index`: "book mat karo",
        "confirm na karen", "doosra din nahi chahiye"."""
        for i in range(index, min(index + reach, len(self))):
            if self.words[i] == "," or (self.is_(i, "but") and not self.is_(i, "particles", "neutral")):
                return None
            if any(m.start <= i < m.end for m in self.mentions):
                return None  # the "not" after a day belongs to that day
            if self._is_not(i):
                return i
            if self.is_(i, "do_it", "deliver_verbs"):  # "karo mat", but not "karo ghar pe koi nahi"
                return i + 1 if self._is_not(i + 1) else None
        return None

    def _is_not(self, index: int) -> bool:
        if not self.is_(index, "not_after") or self.is_(index, "neutral", "keep_order", "but"):
            return False
        return not self.is_(index, "softeners") or self.is_(index + 1, "ask", "do_it")

    @cached_property
    def undone(self) -> bool:
        """Told not to book or confirm: "abhi book mat karo", "କନଫର୍ମ କରନ୍ତୁନି"."""
        verbs = {end for name in ("booking", "do_it_objects", "do_it", "yes") for _, end in self.spans(name)}
        return any(self.negator(end, reach=2) is not None for end in verbs)

    @cached_property
    def asks_aside(self) -> bool:
        """They ask about something that is not this delivery: "yes, where can
        I get good biryani?" """
        if not self.at("questions") - self.at("neutral"):  # "why not, go ahead" asks nothing
            return False
        named = {i for m in self.mentions for i in range(m.start, m.end)}
        return not any(i in named or self.is_(i, *_DELIVERY_TALK) for i in range(len(self.words)))

    @cached_property
    def unchanged(self) -> set[int]:
        """The words of "no other day is needed", "don't change it": they
        neither refuse anything nor ask for a change."""
        out: set[int] = set()
        for start, end in self.spans("change"):
            if start in self.at("rto_weak") or self.word(end - 1) == "changed":
                continue  # "mann badal gaya, nahi lena", "my plan changed, I don't need it"
            first, last = start, self.negator(end)
            if last is None:
                last, first = end - 1, start - 1
                while first >= 0 and self.is_(first, "link", "aux", "filler") and not self.is_(first, "no_need", "not_before"):
                    first -= 1
                needless = self.is_(first, "no_need") or (
                    self.is_(first, "not_before") and not self.is_(first, "neutral")  # not "why don't you change it"
                )
                if first < 0 or not needless:
                    continue
            out.update(range(first, last + 1))
        for name in ("no", "rto", "rto_weak", "no_need"):  # "nahi chahiye" as a whole
            for start, end in self.spans(name):
                if not out.isdisjoint(range(start, end)):
                    out.update(range(start, end))
        return out

    @cached_property
    def wants_soon(self) -> bool:
        """"fast", "jaldi bhejo", "need it urgently", but not "no hurry", "jaldi batao" (tell me
        quickly), "the delivery boy was in a hurry" or "how soon can you come?"."""
        past = self.at("past")
        soon = {i for i in self.at("soon") if not any(abs(i - j) <= 3 for j in past & set(self.clause(i)))}
        if not soon or self.has("sooner_later") or (self.at("questions") - self.at("neutral")):
            return False
        if any(self.is_(i, "no", "not_after", "not_before", "prohibit") and not self.is_(i, "neutral") for i in range(len(self))):
            return False
        rest = [i for i, word in enumerate(self.words) if word != "," and i not in soon and not self.is_(i, "filler", "vocatives", "yes")]
        return not rest or any(
            self.is_(i, "deliver_verbs", "wants_it", "wanted", "resend", "parcel", "my_order") for i in rest
        )

    def wanted_now(self, mention: Mention) -> bool:
        """"abhi bhej do" asks for today; "no cash right now", "abhi link bhejo",
        "abhi rehne do" do not."""
        clause = self.clause(mention.start)
        if any(self.is_(i, "prepaid", "leave_it", "rto", "rto_weak") for i in clause):
            return False
        return len(self) <= 3 or any(self.is_(i, "deliver_verbs") for i in clause)

    def either(self, days: list[Mention], now: datetime) -> Mention:
        """The day meant by the last one named. "Tomorrow or Saturday" leaves the
        choice to Relay: the first of them that can be booked."""
        run = [days[-1]]
        for day in reversed(days[:-1]):
            between = range(day.end, run[0].start)
            if not any(self.is_(i, "either") for i in between) or not all(self.is_(i, "either", "filler") for i in between):
                break
            run.insert(0, day)
        slot = next((m.value for m in reversed(self.mentions) if m.kind == "slot" and m.status == "live"), None)
        return next((day for day in run if day.value and check_booking(day.value, slot, now) is None), days[-1])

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

    def before_it(self, mention: Mention) -> bool:
        """"before saturday", "shanivar se pehle", "it's on saturday, bring it before that".
        Not "saturday, call first", which many languages say with the same word."""
        start, end = mention.start, mention.end
        if any(m.kind == "slot" and m.status == "live" and end <= m.start <= end + 1 for m in self.mentions):
            return False  # "before saturday evening"
        lead = start - 2 if self.word(start - 1) == "the" else start - 1
        if self.word(lead) == "before":
            return not self.is_(lead - 1, "no", "not_before")
        after = self.end_of(end, "before_day")
        if after:
            calls = any(self.is_(i, "calls", "call_ahead", "note") for i in self.clause(start) if i >= end)
            # "kal se pehle", but "kal pehle" is more often "first, tomorrow"
            return not calls and (after - end > 1 or mention.label not in ("today", "tomorrow"))
        if self.is_(start - 1, "deliver_verbs", "ask") or self.hours or any(m.kind == "slot" for m in self.mentions):
            return False  # "I leave at 9, come tomorrow before that": before nine
        return any(begin >= end for begin, _ in self.spans("before_that"))

    @staticmethod
    def day_before(mention: Mention, today: date) -> date | None:
        """The last day with deliveries before it. "Before tomorrow" is today."""
        day = mention.value - timedelta(days=1)
        if day.weekday() == 6:
            day -= timedelta(days=1)
        return max(day, today) if mention.value > today else mention.value

    def away(self, mention: Mention, today: date) -> tuple[date, ...]:
        """Every day a ruled-out day stands for. "Away from tomorrow" means the days
        after it too, "till friday" the days before it, "not before friday" only those."""
        day, last = mention.value, mention.end - 1
        lead = self.word(mention.start - 1)
        days = [today + timedelta(days=i) for i in range(MAX_DAYS_AHEAD + 1)]
        if self.is_(mention.end, "until_day") or self.is_(last, "until_day") or lead in ("till", "until", "upto"):
            return (*(d for d in days if d < day), day)
        if self.is_(mention.end, "hour_before_post") or lead == "before":
            return tuple(d for d in days if d < day) or (day,)
        begins = lead in ("from", "starting") and self.word(mention.start - 2) not in ("apart", "aside")
        if self.is_(mention.end, "from_day") or self.is_(last, "from_day") or begins:
            return (day, *(d for d in days if d > day))
        return (day,)

    def _apply(self, unit: Unit) -> None:
        for mention in unit.mentions:
            if mention.label == "yesterday" or unit.status == "past":
                mention.status = "past"
            elif unit.status:
                if mention.kind == "slot" and mention.opposite:
                    mention.value, mention.label = mention.opposite, "hour"  # "not before 5" is after 5
                else:
                    mention.status = "negated"
                    mention.soft = mention.kind == "date" and (len(unit.mentions) > 1 or unit.status == "busy")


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


def _hour24(hour: float, half: str | None) -> float | None:
    if half:
        return hour % 12 + (12 if half == "pm" else 0)
    if 1 <= hour < 8:
        return hour + 12  # nobody delivers at 5 am
    return None if 8 <= hour < 9 else hour  # 8 could be either


def _in_the_evening(part: str, hour: float, relation: str | None) -> bool:
    """"dopahar 5 baje" and "7 at night" fall in the evening slot."""
    if part == "afternoon" and (4 < hour < 8 or (hour == 4 and relation == "after")):
        return _slot_for((hour, "pm"), None, relation)[0] == "evening"
    return part == "night" and 6 <= hour < 12 and _slot_for((hour, "pm"), None, relation)[0] == "evening"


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
        slot = slot_at((begin + end) / 2)
        return slot, None, "hour" if slot else "unavailable"
    hour = _hour24(*first)
    if hour is None:
        if relation == "before":
            hour = 20.0 + first[0] - 8  # "before 8" is the evening
        else:
            return None, None, "ambiguous"
    later = slot_at(hour + 0.5)
    earlier = slot_at(max(9.0, hour - 1.5)) if hour > 9 else None
    slot, opposite = {"after": (later, earlier), "before": (earlier, later)}.get(relation, (slot_at(hour), None))
    return slot, opposite, "hour" if slot else "unavailable"


def parse(text: str, now_ist: datetime, hint: str | None = None) -> Parsed:
    """Read one customer message. `hint` is the conversation's language: it
    settles scripts shared by two languages, and Roman typing."""
    text = settle_venam(text, hint)
    language, unsupported = languages.identify(text, hint)
    message = Message(text, _reader(language, hint))
    if language is None and unsupported is None:
        language, spoken = _latin_language(text, message.words, hint)
        if languages.pack(spoken) and spoken != hint:  # "repu madhyanam": read it as Telugu
            message = Message(text, reader_for(spoken))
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
    parsed.speak = speak.wanted(message.tokens, message.at("filler") | message.at("vocatives") | message.at("yes"), message.at("no") | message.at("not_before"))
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
    if not live and message.has("before_that"):  # "the wedding is on Saturday, bring it before that"
        live = [m for m in days if m.status == "negated" and m.soft and message.before_it(m)][-1:]
    if not live and message.someone_else(days):
        live = [m for m in days if m.status == "negated" and m.label != "now"]
    if live:
        chosen = message.either(live, now)
        if chosen.label == "tomorrow" and now.hour < 4:
            parsed.date_ambiguous = True  # just after midnight: today or tomorrow?
        else:
            parsed.date = message.day_before(chosen, now.date()) if message.before_it(chosen) else chosen.value
            parsed.date_kind = {"weekday": "weekday", "explicit": "explicit", "next_week": "next_week"}.get(
                chosen.label, "relative"
            )
    else:
        parsed.date_negated = any(m.status == "negated" for m in days)
        parsed.past_day = any(
            m.label == "yesterday" and not any(message.is_(i, "past", "not_past") for i in message.clause(m.start))
            for m in days  # "I was out yesterday" only explains
        )
        parsed.day_any = message.has("any_day") and not parsed.date_negated and not parsed.past_day
    named = [m for m in slots if m.value]
    if named:
        parsed.slot = named[-1].value
    else:
        labels = {m.label for m in slots}
        parsed.slot_any = "any_slot" in labels or message.only("any_alone")
        parsed.slot_unavailable = bool(labels & {"night", "unavailable"})
        parsed.hour_ambiguous = "ambiguous" in labels
    if message.wants_soon and not parsed.past_day:
        parsed.soon = parsed.date is None and not parsed.date_ambiguous
        parsed.day_any = parsed.day_any or parsed.soon
        parsed.slot_any = parsed.slot_any or not (named or parsed.slot_unavailable or parsed.hour_ambiguous)
    ruled_out = [
        value for m in message.mentions if m.status == "negated" and m.label != "now" and m.value
        for value in (message.away(m, now.date()) if m.kind == "date" else (m.value,))
    ]
    parsed.excludes = tuple(value for value in dict.fromkeys(ruled_out) if value not in (parsed.date, parsed.slot))


def _read_answer(message: Message, parsed: Parsed) -> None:
    spoken = [i for i, w in enumerate(message.words) if w != ","]
    alone = len(spoken) == 1
    neutral = message.at("neutral") | message.at("keep_order") | message.unchanged
    refusing = message.at("no_alone")  # "na" is a softener inside a sentence, a no by itself
    parsed.no = bool((message.at("no") | message.at("leave_it")) - neutral) or message.undone or (
        bool(refusing) and all(i in refusing or message.is_(i, "filler", "vocatives") for i in spoken)
    )
    agreed = message.at("yes") | (message.at("yes_alone") if alone or len(spoken) == 2 else set())
    # Punjabi "ਹਾਂ" is "yes" in front and "am" at the end: "I am outside" agrees to nothing.
    agreed = {i for i in agreed if not message.is_(i, "am") or message.word(i - 1) == "," or message.is_(i - 1, "yes", "vocatives")}
    for start, _end in message.spans("do_it"):
        before = start - 1
        while before >= 0 and message.is_(before, "filler", "yes", "do_it"):
            before -= 1
        owner = any(m.start <= before < m.end for m in message.mentions)
        if before < 0 or message.word(before) == "," or owner or message.is_(before, "do_it_objects"):
            agreed = agreed | {start}
    if agreed and ("?" in message.text or "؟" in message.text or message.has("questions")):
        agreed = agreed - message.at("weak_yes")  # "is it confirmed?" is not a yes
    parsed.yes = bool(agreed) and not parsed.no and not message.asks_aside
    parsed.changes = bool(message.at("change") - message.unchanged)


def detect_language(text: str, hint: str | None = None) -> str | None:
    """The language a message is written in, or None when it does not show."""
    language, unsupported = languages.identify(text, hint)
    if language or unsupported:
        return language
    return _latin_language(text, normalise(text).split(), hint)[0]


# From here on an address holds names: its first number, or what stands before a landmark.
_NAMES_BEGIN = re.compile(r"\d|\b(?:near|opposite|opp|behind|beside|next to|landmark)\b", re.I)
_BEFORE_A_LANDMARK = re.compile(r"\b(?:near|opposite|opp|behind|beside|next to)\b[^,.;\n]*$", re.I)


def _outside_names(text: str, hindi: list[str]) -> list[str]:
    """The Hindi words of a message that belong to no name of a place. "Mera address 12 Rose Lane" and
    "12 Rose Lane, SBI ke paas" show Hinglish; "12 Nai Sarak, near Apna Bazaar" does not."""
    words = [(m[0], m.start(), m.end()) for m in re.finditer(r"[A-Za-z']+", text)]
    begin = _NAMES_BEGIN.search(text)
    if not begin and not (words and words[-1][0].lower() in ENDS_A_NAME and all(word[0].isupper() for word, *_ in words)):
        return hindi  # "aaj market jana hai"; but "Apna Bazaar" is a name on its own
    with_small = any(word[0].islower() for word, *_ in words)
    spoken = []
    for word, start, end in words:
        plain, capital = normalise(word), word[0].isupper()
        if begin and start < begin.start():
            named = False
        elif capital and with_small:
            named = True  # "near Ghar Ka Khana"
        elif {plain, word.lower()} & IN_NAMES:
            rest = re.match(r"[A-Za-z' ]*", text[end:])
            named = capital or bool(_BEFORE_A_LANDMARK.search(text[max(0, start - 60) : start])) or not ENDS_A_NAME.isdisjoint(rest[0].lower().split())
        else:
            named = False
        if not named:
            spoken.append(plain)
    said = set(" ".join(spoken).split())
    return [word for word in hindi if word in said]


def _latin_language(text: str, words: list[str], hint: str | None) -> tuple[str | None, str | None]:
    """(language to reply in, language to read in) of a message in Roman
    letters. A reply language of None keeps the conversation's."""
    tokens = [w for w in words if re.fullmatch(r"[a-z']+", w)]
    if not tokens or tokens == ["stop"]:  # everyone types STOP
        return None, None
    code, sure = languages.typed_in_roman(tokens, hint)
    if code:
        return (code if sure else None), code
    hindi = [t for t in tokens if t in HINGLISH_MARKERS or HINDI_FUTURE.search(t)]
    if "hai" in hindi and re.search(r"\bhe\b", text.lower()):
        hindi.remove("hai")  # "what time will he come" is English
        tokens = ["he" if t == "hai" else t for t in tokens]
    if hindi:
        hindi = _outside_names(text, hindi)
    if hindi and hint in languages.REGIONAL:  # a Gujarati customer also says "haan ji" and "kal"
        own = SHARED_WITH_HINDI if hint in languages.NORTHERN else SAID_EVERYWHERE
        clear = {t for t in hindi if t not in own}
        if hint not in languages.NORTHERN and "hoon" in tokens and {"main", "mein", "me"} & set(tokens):
            clear.add("hoon")  # "main office me hu"
        alone = clear & HINDI_ALONE or any(HINDI_FUTURE.search(t) for t in clear)
        if len(clear) < (2 if hint in languages.NORTHERN and (hint == "ur" or not alone) else 1):
            return None, None
    if hindi and not (set(hindi) <= FRIENDLY and set(tokens) & (ENGLISH_STRONG | ENGLISH_COMMON)):  # "bring it yaar" is English
        return "hinglish", None
    if len(tokens) == 1 and hint in languages.REGIONAL:
        return None, None  # "evening", "please" and "delivery" are said in every language
    tells = set(tokens)
    if re.search(r"\d{6}", text) or tells & PLACE_WORDS:
        tells -= PLACE_WORDS | PLACE_JOINERS  # every language writes an address in English words
    if tells & ENGLISH_STRONG or (len(tokens) >= 3 and tells & ENGLISH_COMMON):
        return "en", None
    return None, None
