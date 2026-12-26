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

from relay.conversation.cities import CITIES, DISTRICTS, city_for
from relay.conversation.languages import packs
from relay.conversation.lexicon import CORE
from relay.conversation.ordinary import WORD, ordinary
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
        near, by, copula = _any("place_near"), _any("place_by"), _any("place_is")
        very = rf"(?:(?:{_any('place_very')})\s+)?"  # "right opposite", "ke theek saamne"
        glued = _any("place_beside", endings=True)
        sides = _any("place_side").replace(r"\s+", rf"\s+{very}")
        # Before the landmark: "near Star Bakery", "behind Star Bakery".
        self.near = compiled(rf"{_IN}(?:{near})\s*[:=-]?\s+(?:is\s+|(?:{copula})\s+)?(.+)")
        self.by = compiled(rf"{_IN}{very}(?:{by}){_OUT}[\s:-]*(?=[^\W\d_])(.+)")
        # After it: "Star Bakery ke paas", "Star Bakery ke saamne", "Star Bakery opposite la".
        beside = _any("place_beside").replace(r"\s+", rf"\s+{very}")
        self.beside = compiled(rf"(.+?)\s*(?:{_IN}(?:{beside})|(?:{glued})){_OUT}")
        self.side = compiled(rf"(.+?)\s*(?:{_IN}{very}(?:{sides})|(?:{_any('place_side', endings=True)})){_OUT}")
        particle = rf"(?:\s+(?:{copula}|la|le|lo|il|aanu|me|mein|alli|nalli|side|only))*"
        self.near_it = compiled(rf"(.+?)\s+(?:is\s+)?(?:(?:the|a|my|our|nearest)\s+)*(?:{near}){particle}$")
        self.by_it = compiled(rf"(.+?)\s+{very}(?:{by}){particle}$")
        self.leads = compiled(rf"(?:^|\s+)(?:(?:{near}|{by}|is|{copula})[\s:=-]*)+$")
        self.no_name = compiled(rf"(?:(?:{near}|{by}|{beside}|{sides}|{copula})\s*)+")
        self.opening = compiled(rf"^(?:(?:{_any('place_aside')}){_OUT}\s*)+(?=\S)")  # "haan temple ke saamne"
        self.street = compiled(rf"{_IN}(?:(?:{_any('place_street')})|[^\W\d_]?-?\d+[^\s,]*){_OUT}")
        self.place = compiled(rf"(?:{_IN}(?:{_any('place_words')})|(?:{glued})){_OUT}")
        self.house = compiled(rf"{_IN}(?:{house})\b\D{{0,12}}\d")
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
        # Two PIN codes, one of them taken back: "500085 is wrong, use 500081".
        between = rf"(?:\s*(?:is|was|hai|tha|the|pin|code|pincode|a|an|my|it's|its|है|था|பின்|కోడ్|పిన్)(?![^{_EDGE}]))*"
        self.pin_wrong = compiled(rf"(?<!\d)[1-9]\d{{5}}(?!\d){between}[\s,:-]*(?:{_any('pin_is_wrong')}){_OUT}(?!\s+(?:address|pata|पता)(?![^{_EDGE}]))(?:\s*(?:{_any('place_is')}){_OUT})?")
        self.pin_no = compiled(rf"(?<!\d)[1-9]\d{{5}}(?!\d){between}[\s,:-]*(?:{_any('pin_is_not')}){_OUT}(?:\s*(?:{_any('place_is')}){_OUT})?")
        self.pin_not = compiled(rf"{_IN}(?:{_any('pin_not_this')}){_OUT}(?:\s+(?:pin|code|pincode|was|is|the|i|gave|said|typed)(?![^{_EDGE}]))*[\s:-]*[1-9]\d{{5}}(?!\d)")
        right, pin_code = _any("pin_is_right"), r"(?:\s+(?:pin|code|pincode|is|one|hai|the|पिन|कोड|है|பின்|కోడ్|పిన్))*"
        self.pin_right = compiled(rf"{_IN}(?:{right}){_OUT}{pin_code}[\s:-]*([1-9]\d{{5}})(?!\d)|(?<!\d)([1-9]\d{{5}})(?!\d){between}\s+(?:{right}){_OUT}")
        # A phone number, with its "my number is", is never part of an address.
        self.phone = compiled(
            rf"(?:{_IN}(?:{phone}){_OUT}[\s.:-]*){{0,6}}(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{{4}}[\s-]?\d{{5}}(?!\d)"
            rf"(?:\s*(?:{_any('place_is')}){_OUT})?"
        )


# "opp. Star Bakery": the point ends no sentence.
_SHORT = re.compile(r"\b(opp|nr|no|apt|bldg|adj)\.\s*(?=\w)", re.I)

# "my new address: flat 9", "flat 3, it's in Baner": only what follows is the place.
_SAYS_SO = re.compile(r"^(?:[^\d,;\n]*?address:|(?:[^\d,;\n]*?\s)?(?:it is|it's|its)\s+(?:in\s|at\s)?)\s*", re.I)

# Ordinary words that name a landmark, beside the words for a place in the lists.
_LANDMARKS = frozenset(
    "stop office bank station gate hotel shop tower police petrol hall mandir college dukan dukaan ground kirana kiraana clinic nadi "
    "signal medical store".split()
)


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


def _landmark(part: str, city: str, *, has_street: bool) -> tuple[str, str] | None:
    """(what stands before it, the landmark) in one piece of an address. "Near" is
    dropped. Any other side ("opposite", "ke peeche") stays: the courier needs it.
    Until the street is known, a piece with a number may hold both."""
    p = _patterns()
    for pattern, comes_first, keep in (
        (p.side, True, True),
        (p.by_it, True, True),
        (p.near_it, True, False),
        (p.beside, True, False),
        (p.by, False, True),
        (p.near, False, False),
    ):
        # Anchored where it can be: a search from every letter is slow on long texts.
        match = pattern.match(part) if comes_first else pattern.search(part)
        if not match or p.leads.fullmatch(match[1]) or _only_talk(match[1]):
            continue
        name = (part[match.start() : match.end()] if keep else match[1]).strip(" :.-")
        before = p.leads.sub("", part[: match.start()]).strip(" :.-")  # "landmark: opposite the bank"
        if comes_first and not has_street and re.search(r"\d", match[1]):
            # No comma: the street ends at its last street word or number.
            ends = [
                m.end()
                for m in p.street.finditer(match[1])
                if any(c.isalpha() for c in p.street.sub("", match[1][m.end() :]))
            ]
            if ends:
                before, name = name[: ends[-1]].strip(), name[ends[-1] :].strip(" :.-")
            elif keep:
                return None  # "12 Main Road opposite"
        while not keep and (lead := p.near.match(name)):
            name = lead[1].strip(" :.-")
        name = p.trailing_is.sub("", p.opening.sub("", name))
        if city and name.casefold().endswith(" " + city.casefold()):
            name = name[: -len(city)].strip()
        return before, name
    return None


def _address_only(text: str, city: str | None) -> str:
    """Drop phone numbers and whole sentences that carry no address ("the
    courier never called me", "ask him to call first"). A message that is all
    address comes back as it was."""
    p = _patterns()
    text = _SHORT.sub(r"\1 ", text)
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


def _one_pin(text: str) -> tuple[str, bool]:
    """The message without the PIN codes the customer takes back, and whether the
    code is now unsettled. "500085 is wrong, use 500081" and "411014 not 411015"
    name one code; "500085 or 500081" names none, so Relay asks."""
    p = _patterns()
    if len(set(PIN.findall(text))) < 2:
        for pattern in (p.pin_wrong, p.pin_no, p.pin_not):
            rejected = pattern.search(text)
            if rejected and (pattern is p.pin_wrong or not text[rejected.end():].strip(" .!,।")):
                return pattern.sub(" ", text), True
        return text, False
    settled = {code for pair in p.pin_right.findall(p.pin_not.sub(" ", p.pin_wrong.sub(" ", text))) for code in pair if code}
    if len(settled) == 1:
        text = re.sub(rf"(?<!\d)(?!{next(iter(settled))})[1-9]\d{{5}}(?!\d)", " ", text)
    for pattern in (p.pin_wrong, p.pin_not, p.pin_no):  # the plainest first
        for match in reversed(list(pattern.finditer(text))):
            rest = f"{text[: match.start()]} , {text[match.end() :]}"
            if PIN.search(rest) and len(set(PIN.findall(text))) > 1:
                text = rest
    if len(set(PIN.findall(text))) == 1:
        return text, False
    return PIN.sub(" ", text), True


def _city_before_pin(text: str) -> tuple[str, str]:
    """("... City Hospital 411014", "Pune") for "... City Hospital Pune 411014": the
    last word before the PIN code is the city when the code belongs to it."""
    pin = PIN.search(text)
    before = _patterns().pin_and_word.split(text, maxsplit=1)[0].rstrip(" ,.-:") if pin else ""
    words = before.split()
    for n in (2, 1):  # "New Delhi", "Pune"
        name = " ".join(words[-n:])
        if len(words) > n and pin[0][:3] in DISTRICTS.get(name.casefold(), ()):
            if words[-n - 1][-1] in ",;:" or words[-n - 1].casefold() in ("of", "hotel", "bank"):
                break  # a piece of its own, read with the others; "Bank of Baroda"
            return f"{' '.join(words[:-n])} {text[pin.start() :]}", name
    return text, ""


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
    text, unsettled = _one_pin(text)
    if unsettled:
        data.pop("pincode", None)
    pin = PIN.search(text)
    invalid = False
    text, named = _city_before_pin(_SAYS_SO.sub("", text))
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
            data["city"] = named = city_label[1].strip()
            continue
        if part.casefold() in CITIES:  # "..., Bengaluru 560034": they may have moved
            data["city"] = named = part
            continue
        if p.no_name.fullmatch(part) or (p.none.search(part) and _only_talk(part)):
            continue  # "opposite" and no name; "no landmark"
        found = _landmark(part, data.get("city", ""), has_street=bool(parts or data.get("line1")))
        if found:
            before, data["landmark"] = found
            if before and not p.aside.match(before):
                parts.append(before)
            continue
        if ":" in part:  # "address adhoora hai: Test Lane" keeps only the address
            part = part.rsplit(":", 1)[1].strip()
        part = p.trailing_is.sub("", part).strip()
        if part and not p.aside.match(part) and part.casefold() != data.get("city", "").casefold():
            parts.append(part)
    if named:
        data["city"] = named
    elif pin and city and data["city"] == city:
        data["city"] = city_for(pin.group(), city)
    line = ", ".join(parts)
    if _only_talk(line):
        line = ""  # "wrong address", "sure, one minute"
    elif line and previous.get("line1") and not (pin or previous.get("landmark") or p.house.search(line)) and data.get("landmark"):
        # Relay asked for the landmark: "gate no 4, SBI ke paas" is all of it.
        data["landmark"], line = f"{line}, {data['landmark']}", ""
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
