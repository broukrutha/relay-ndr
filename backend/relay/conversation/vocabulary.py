"""Word-list matching, shared by every language.

Entry syntax, in lexicon.py and in the language packs:

    word         that whole token
    stem*        a token that starts with it: case endings (காலையில், రేపటికి)
    *ending      a token that ends with it: verb negation (வராதீங்க, ಬರಬೇಡಿ)
    two words    consecutive tokens, each written as above
    one ~ two    with up to four other words between, in one clause

When two entries overlap, the longest one wins ("day after tomorrow" is not
"tomorrow", Assamese "ৰাতিপুৱা" (morning) is not "ৰাতি" (night)).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from relay.conversation.scripts import normalise

_CARRY = str.maketrans("*~", "\ue000\ue002")  # normalise() would drop these
_BACK = str.maketrans("\ue000\ue002", "*~")
NEVER = re.compile(r"(?!)")


def entry(text: str) -> str:
    """A word-list entry in matching form, wildcards kept."""
    return normalise(text.translate(_CARRY)).translate(_BACK)


_GAP = r"\s+(?:(?!,)\S+\s+){0,4}"


def fragment(text: str) -> str:
    """Regex source for one entry, without boundaries."""
    return _GAP.join(
        r"\s+".join(re.escape(word).replace(r"\*", r"\S*") for word in part.split())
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
        start = sum(1 for s in self._starts if s <= match.start()) - 1
        end = sum(1 for s in self._starts if s < match.end())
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
