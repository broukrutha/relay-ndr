"""Word-list matching, shared by every language.

Entry syntax, in lexicon.py and in the language packs:

    word         that whole token
    stem*        a token that starts with it: case endings (காலையில், రేపటికి).
                 A stem that ends in a bare consonant may end in a short vowel
                 instead: నంబర్* finds నంబరు, വൈകിട്ട്* finds വൈകിട്ടാണ്
    *ending      a token that ends with it: verb negation (வராதீங்க, ಬರಬೇಡಿ)
    two words    consecutive tokens, each written as above
    one ~ two    with up to four other words between, in one clause

When two entries overlap, the longest one wins ("day after tomorrow" is not
"tomorrow", Assamese "ৰাতিপুৱা" (morning) is not "ৰাতি" (night)).
"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Mapping
from functools import cache

from relay.conversation.scripts import normalise

_CARRY = str.maketrans("*~", "\ue000\ue002")  # normalise() would drop these
_BACK = str.maketrans("\ue000\ue002", "*~")
NEVER = re.compile(r"(?!)")


@cache  # the lists share many words
def entry(text: str) -> str:
    """A word-list entry in matching form, wildcards kept."""
    return normalise(text.translate(_CARRY)).translate(_BACK)


_GAP = r"\s+(?:(?!,)\S+\s+){0,4}"
# The scripts that write a bare final consonant, with a mark or as a letter of
# its own, and the vowels a speaker adds to it: -u, and -aa(n) or -ee for stress.
# Any other vowel makes another word: Tamil கால் is a call, காலை is the morning.
_VOWELLESS = "\u0bcd\u0c4d\u0ccd\u0d4d"
_CHILLU = {"ൺ": "ണ", "ൻ": "ന", "ർ": "രറ", "ൽ": "ല", "ൾ": "ള"}
_SPOKEN = r"(?:[\u0bc1\u0bbe\u0bc7\u0c41\u0c3e\u0c47\u0cc1\u0cbe\u0cc7\u0d41\u0d3e\u0d47]|\u0d3eണ്)"


def _word(word: str) -> str:
    source = re.escape(word).replace(r"\*", r"\S*")
    stem, last = word[:-2], word[-2:-1]
    if not stem or not word.endswith("*") or (last not in _VOWELLESS and last not in _CHILLU):
        return source
    spoken = f"[{_CHILLU[last]}]{_SPOKEN}" if last in _CHILLU else _SPOKEN
    return rf"{_word(stem)}(?:{last}\S*|{spoken})"


@cache
def fragment(text: str) -> str:
    """Regex source for one entry, without boundaries."""
    return _GAP.join(
        r"\s+".join(_word(word) for word in part.split())
        for part in entry(text).split(" ~ ")
    )


def alternatives(entries: Iterable[str]) -> str:
    unique = {entry(e) for e in entries}
    return "|".join(fragment(e) for e in sorted(unique, key=lambda e: (-len(e), e)) if e)


def matcher(entries: Iterable[str]) -> re.Pattern[str]:
    """Matches any entry as whole tokens of a normalised message."""
    source = alternatives(entries)
    return re.compile(rf"(?<!\S)(?:{source})(?!\S)") if source else NEVER


class Tokens:
    """A normalised message with its token positions."""

    def __init__(self, norm: str):
        self.norm = norm
        self.words = norm.split()
        self._starts: list[int] = []
        position = 0
        for word in self.words:
            position = norm.index(word, position)
            self._starts.append(position)
            position += len(word)

    def __len__(self) -> int:
        return len(self.words)

    def span(self, match: re.Match[str]) -> tuple[int, int]:
        """Token range covered by a regex match."""
        start = bisect_right(self._starts, match.start()) - 1
        end = bisect_left(self._starts, match.end())
        return max(start, 0), max(end, start + 1)

    def spans(self, pattern: re.Pattern[str]) -> list[tuple[int, int]]:
        return [self.span(m) for m in pattern.finditer(self.norm)]

    def covered(self, pattern: re.Pattern[str]) -> set[int]:
        return {i for start, end in self.spans(pattern) for i in range(start, end)}


def longest(
    tokens: Tokens, patterns: Mapping[str, re.Pattern[str]]
) -> list[tuple[int, int, str]]:
    """Every match of every pattern, longest first where two overlap."""
    found = [
        (m.end() - m.start(), *tokens.span(m), name)
        for name, pattern in patterns.items()
        for m in pattern.finditer(tokens.norm)
    ]
    taken: set[int] = set()
    kept = []
    for _length, start, end, name in sorted(found, key=lambda f: (-f[0], f[1])):
        if taken.isdisjoint(range(start, end)):
            taken.update(range(start, end))
            kept.append((start, end, name))
    return sorted(kept)
