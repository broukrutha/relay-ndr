"""Reads address corrections, a piece at a time and in any script.

Free text stays in this process: it is sealed in the draft, read back to the
customer for confirmation and only then written to the TMS. Nothing is
guessed: a missing house number, landmark or PIN is asked for.

The words (house, near, road, PIN ...) are the "place" lists of lexicon.py
and of the language packs. All languages are read together, because people
mix scripts in one address ("फ्लैट 12B, MG Road, 560034").
"""

from __future__ import annotations

import re
from functools import lru_cache

from relay.conversation.languages import packs
from relay.conversation.lexicon import CORE
from relay.conversation.ordinary import CITIES, WORD, ordinary
from relay.core.text import canonical

PIN = re.compile(r"(?<!\d)[1-9][0-9]{5}(?!\d)")
# Sentence ends: danda, ! or ?, or ". " before a letter (not "No. 12").
_SENTENCE = re.compile(r"[।!?]+\s*|\.\s+(?=[^\W\d_])")
_EDGE = r"-\s,.;:।!?()/"  # what may stand next to a word
_IN, _OUT = rf"(?<![^{_EDGE}])", rf"(?![^{_EDGE}])"


def _any(name: str, *, endings: bool = False) -> str:
    """Regex for any word of one list, in every language. `endings` picks the
    entries that are glued to the word before them ("*जवळ": बेकरीजवळ)."""
    words = {
        canonical(word).lower()
        for source in (CORE, *(p.understand for p in packs().values()), *(p.roman for p in packs().values()))
        for word in source.get(name, ())
        if word.startswith("*") == endings
    }
    if endings:
        words = {word[1:] for word in words}
    ordered = sorted(words, key=lambda w: (-len(w), w))
    ending = rf"[^{_EDGE}\d]*"  # "रोड*": any ending of the same word
    return "|".join(re.escape(w).replace(r"\*", ending).replace(r"\ ", r"\s+") for w in ordered) or "(?!)"


class _Patterns:
    def __init__(self) -> None:
        def compiled(source: str) -> re.Pattern[str]:
            return re.compile(source, re.I)

        house, number, pin = _any("place_house"), _any("place_number"), _any("place_pin")
        phone = _any("place_phone")
        # A lead-in before the house number ("my new address is flat 9") is
        # dropped; a segment before a comma is part of the address and is kept.
        self.lead_in = compiled(rf"^[^,;\n]*?(?={_IN}(?:{house})\s*(?:(?:{number})\s*)?[A-Za-z-]*\d)")
        self.near = compiled(rf"{_IN}(?:{_any('place_near')})\s*[:=-]?\s+(.+)")
        glued = _any("place_beside", endings=True)
        self.beside = compiled(rf"(.+?)\s*(?:{_IN}(?:{_any('place_beside')})|(?:{glued})){_OUT}")
        self.place = compiled(rf"(?:{_IN}(?:{_any('place_words')})|(?:{glued})){_OUT}")
        self.home = compiled(rf"{_IN}(?:{_any('place_home')}){_OUT}")
        # Payment, timing and courier talk: never part of an address.
        self.other_talk = compiled(rf"{_IN}(?:{_any('place_not')}){_OUT}")
        self.aside = compiled(rf"^(?:(?:{_any('place_aside')})\s*)+$")
        self.trailing_is = compiled(rf"\s+(?:{_any('place_is')})$")
        self.wrong = compiled(rf"{_IN}(?:{_any('place_wrong')})")
        self.none = compiled(rf"{_IN}(?:{_any('no')}){_OUT}")
        self.pin_word = compiled(rf"{_IN}(?:{pin})")
        self.pin_number = compiled(rf"{_IN}(?:{pin})\D*\d+|(?:^|[, ])\d{{5,}}\s*[.]?$")
        self.pin_and_word = compiled(rf"(?:{_IN}(?:{pin})\s*[:=-]?\s*)?(?<!\d)[1-9][0-9]{{5}}(?!\d)")
        # Long numbers are phone or order numbers, unless they are typed as the PIN.
        self.long_digits = compiled(rf"({_IN}(?:{pin})\D{{0,3}}\d{{7,}})|(?<!\d)\d{{7,}}(?!\d)")
        self.bad_pin = compiled(rf"(?:{_IN}(?:{pin})\s*[:=-]?\s*)?\d{{5,}}(?!\d)")
        # A phone number, with its "my number is", is never part of an address.
        self.phone = compiled(
            rf"(?:{_IN}(?:{phone}){_OUT}[\s.:-]*){{0,6}}(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{{4}}[\s-]?\d{{5}}(?!\d)"
            rf"(?:\s*(?:{_any('place_is')}){_OUT})?"
        )


# "my new address: flat 9", "flat 3, it's in Baner": only what follows is the place.
_SAYS_SO = re.compile(r"^(?:[^\d,;\n]*?address:|(?:[^\d,;\n]*?\s)?(?:it is|it's|its)\s+(?:in\s|at\s)?)\s*", re.I)

# Ordinary words that name a landmark, beside the words for a place in the lists.
_LANDMARKS = frozenset("stop office bank station gate hotel shop tower police petrol hall".split())


@lru_cache(maxsize=1)
def _patterns() -> _Patterns:
    return _Patterns()


def _not_address(clause: str) -> bool:
    p = _patterns()
    return bool((p.other_talk.search(clause) or clause.rstrip().endswith("?")) and not p.place.search(clause))


def _only_talk(line: str) -> bool:
    """"My address is wrong", "one minute": ordinary words that name no place.
    A line with a number is always kept."""
    p = _patterns()
    words = WORD.findall(line.casefold())
    if not words or any(c.isdigit() for c in line) or not all(ordinary(w) for w in words):
        return False
    if p.wrong.search(line) or p.none.search(line) or not {"wrong", "incorrect"}.isdisjoint(words):
        return True  # "the address is wrong", "there is no landmark"
    return not (p.place.search(line) or p.home.search(line) or not _LANDMARKS.isdisjoint(words))


def _address_only(text: str, city: str | None) -> str:
    """Drop phone numbers and whole sentences that carry no address ("the
    courier never called me", "ask him to call first"). A message that is all
    address comes back as it was."""
    p = _patterns()
    text = p.long_digits.sub(lambda m: m[1] or " ", p.phone.sub(" ", text))
    text = re.sub(r"([.।!?])[\s,;]+", r"\1 ", text).strip(" ,;")  # "me. , I'm at" -> "me. I'm at"
    sentences = [part.strip(" ,;") for part in _SENTENCE.split(text) if part.strip(" ,;")]
    if len(sentences) >= 2:
        kept = [
            part
            for part in sentences
            if re.search(r"\d", part)
            or p.place.search(part)
            or p.home.search(part)
            or (city and city.casefold() in part.casefold())
        ]
        if kept and len(kept) < len(sentences):
            text = ", ".join(kept)
    # Then clause by clause: "Flat 3, deliver kal subah" keeps "Flat 3".
    clauses = [c for c in re.split(r"[,;\n]", text) if c.strip(" .")]
    kept = [c for c in clauses if not _not_address(c)]
    return text if len(kept) == len(clauses) else ",".join(kept).strip(" ,")


def address_fields(text: str, previous: dict, city: str | None) -> tuple[dict, str | None]:
    """Merge a partial correction into `previous`. Returns the fields and the
    template key of what is still missing (None when the address is complete)."""
    p = _patterns()
    data = dict(previous)
    if city:
        data.setdefault("city", city)
    text = _address_only(canonical(text), city or data.get("city"))
    if p.wrong.search(text):  # "the address is wrong. It is Flat 9, ..."
        text = re.sub(r"^.*?(?:[।.]\s+(?:it is |it's |its )?|address:\s*)", "", text, count=1, flags=re.I)
    pin = PIN.search(text)
    invalid = False
    text = _SAYS_SO.sub("", text)
    if pin:
        data["pincode"] = pin.group()
    elif p.pin_number.search(text):
        data.pop("pincode", None)
        invalid = True
        text = p.bad_pin.sub("", text)
    cleaned = p.pin_and_word.sub("", text)
    if invalid:
        cleaned = re.sub(r"[,;]\s*[^,;]*\d{5,}[^,;]*$", "", cleaned)
    cleaned = p.lead_in.sub("", cleaned.strip()).strip(" ,.-")
    parts = []
    for part in re.split("[,;\n]", cleaned):
        part = _SAYS_SO.sub("", part.strip(" :.-"))
        if not part or (invalid and p.pin_word.match(part)):
            continue
        # A labelled city is unambiguous. Never infer it from a bare locality
        # or from street names such as "City Road".
        city_label = re.fullmatch(r"(?:city|शहर|நகரம்|నగరం)\s*[:=]\s*([^\d:;=]{1,70})", part, re.I)
        if city_label and any(c.isalpha() for c in city_label[1]):
            data["city"] = city_label[1].strip()
            continue
        if part.casefold() in CITIES:  # "..., Bengaluru 560034": they may have moved
            data["city"] = part
            continue
        match = p.beside.search(part) or p.near.search(part)
        if match:
            data["landmark"] = match.group(1).strip(" :.-")
            if match.start():
                parts.append(part[: match.start()].strip())
            continue
        if ":" in part:  # "address adhoora hai: Test Lane" keeps only the address
            part = part.rsplit(":", 1)[1].strip()
        part = p.trailing_is.sub("", part).strip()
        if part and not p.aside.match(part) and part.casefold() != data.get("city", "").casefold():
            parts.append(part)
    line = ", ".join(parts)
    if _only_talk(line):
        line = ""  # "wrong address", "sure, one minute"
    if pin and previous.get("line1") and not re.search(r"\d", line):
        line = ""
    if not data.get("city") and data.get("line1") and line and not pin and not re.search(r"\d", line):
        data["city"] = line  # the answer to "which city?"
    elif re.search(r"\d", line) and not re.search(r"\d{9,}", line):
        street = data.pop("street", "")
        # A house number sent after the street completes it; the street is kept.
        data["line1"] = f"{line}, {street}" if street and street.casefold() not in line.casefold() else line
    elif data.get("line1") and not pin and not data.get("landmark") and line:
        data["landmark"] = line
    elif not data.get("line1") and line:
        data["street"] = line  # a street without a house number: ask for the number
    if invalid:
        return data, "pin"
    if not data.get("line1") and data.get("street") and data.get("city") and data.get("pincode"):
        return data, "house"
    if data.get("line1") and data.get("pincode") and not data.get("city"):
        return data, "city"
    if data.get("line1") and data.get("city") and not data.get("pincode"):
        return data, "pin_missing"
    if not all(data.get(k) for k in ("line1", "city", "pincode")):
        return data, "address"
    return data, None if data.get("landmark") else "landmark"
