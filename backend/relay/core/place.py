"""An exact place, as India Post's DIGIPIN: ten characters for one square of
about 4 by 4 metres. It is worked out here, without asking anybody. A customer
shares a position, types the code, or pastes a map link. The address around a
position is a different question: `relay/integrations/maps.py` asks a map for it.

The grid and the order of its letters are India Post's published algorithm
(github.com/INDIAPOST-gov/digipin, Apache License 2.0).
"""

from __future__ import annotations

import re
from urllib.parse import unquote

GRID = ("FC98", "J327", "K456", "LMPT")  # the northern row first
SOUTH, NORTH, WEST, EAST = 2.5, 38.5, 63.5, 99.5
LENGTH = 10

_NUMBER = r"(-?\d{1,3}\.\d{3,})"
_LINK = re.compile(r"\b(?:https?://\S*(?:\bmaps?\b|goo\.gl/)\S*|maps\.app\.goo\.gl/\S+|(?:www\.)?google\.\w+/maps\S*|geo:\S+)", re.I)
_PAIR = re.compile(rf"(?<![\d.]){_NUMBER}\s*[,;\s]\s*{_NUMBER}(?![\d.])")
_PINNED = re.compile(rf"!3d{_NUMBER}!4d{_NUMBER}")  # the pin in a Google Maps link, not the middle of the map
_LETTER = "[" + "".join(sorted("".join(GRID))) + "]"
# "DIGIPIN 4T3-96F-42L7" in any grouping. Without the word only the two printed
# groupings count: other ten characters may be an order number.
_NAMED = re.compile(rf"\bdigi\s?pin\b\W{{0,4}}(?:(?:is|hai|no|number|code)\b\W{{0,3}}){{0,2}}((?:{_LETTER}[\s-]?){{9}}{_LETTER})\b", re.I)
_PRINTED = re.compile(rf"\b({_LETTER}{{3}}-{_LETTER}{{3}}-{_LETTER}{{4}}|{_LETTER}{{3}}[ -]{_LETTER}{{4}}[ -]{_LETTER}{{3}})\b")


def digipin(lat: float, lon: float) -> str | None:
    """The code of the square around a position, or None outside the grid over India."""
    if not (SOUTH <= lat <= NORTH and WEST <= lon <= EAST):
        return None
    south, west, height, width, code = SOUTH, WEST, NORTH - SOUTH, EAST - WEST, ""
    for _ in range(LENGTH):
        height, width = height / 4, width / 4
        up, right = min(3, int((lat - south) / height)), min(3, int((lon - west) / width))
        code += GRID[3 - up][right]
        south, west = south + up * height, west + right * width
    return code


def position(code: str) -> tuple[float, float]:
    """The middle of a square: the way back, for a map."""
    south, west, height, width = SOUTH, WEST, NORTH - SOUTH, EAST - WEST
    for letter in code:
        height, width = height / 4, width / 4
        row = next(i for i, letters in enumerate(GRID) if letter in letters)
        south, west = south + (3 - row) * height, west + GRID[row].index(letter) * width
    return round(south + height / 2, 6), round(west + width / 2, 6)


def find(text: str) -> tuple[str | None, str, bool]:
    """(the DIGIPIN a message names, the message without it, whether it holds a map
    link that does not say where it leads: Relay opens no links)."""
    code, unread = None, False

    def link(match: re.Match[str]) -> str:
        nonlocal code, unread
        address = unquote(match[0]).replace("+", " ")
        pair = _PINNED.search(address) or _PAIR.search(address)
        found = digipin(float(pair[1]), float(pair[2])) if pair else None
        code, unread = found or code, unread or not found
        return " "

    def pair(match: re.Match[str]) -> str:
        nonlocal code
        code = digipin(float(match[1]), float(match[2])) or code
        return " "

    def typed(match: re.Match[str]) -> str:
        nonlocal code
        code = re.sub(r"[\s-]", "", match[1]).upper()
        return " "

    rest = _PAIR.sub(pair, _LINK.sub(link, text))
    rest = _PRINTED.sub(typed, _NAMED.sub(typed, rest))
    return code, (rest.replace("📍", " ").strip(" ,;\n") if rest != text else text), unread and not code


def as_sent(address: dict[str, str]) -> dict[str, str]:
    """The four fields the TMS takes. It has none for the exact place, so the code
    stands behind the landmark, where the delivery person reads it."""
    fields = {name: address[name] for name in ("line1", "landmark", "city", "pincode")}
    if code := address.get("digipin"):
        fields["landmark"] += f", DIGIPIN {code}"
    return fields
