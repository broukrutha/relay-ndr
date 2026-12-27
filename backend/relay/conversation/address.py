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
from functools import cache, lru_cache

from relay.conversation.cities import CITIES, DISTRICTS, city_for
from relay.conversation.languages import packs
from relay.conversation.lexicon import CORE
from relay.conversation.ordinary import WORD, ordinary
from relay.conversation.scripts import normalise
from relay.conversation.vocabulary import Tokens, matcher
from relay.core.text import canonical

PIN = re.compile(r"(?<!\d)[1-9][0-9]{5}(?!\d)")
# Sentence ends: danda, ! or ?, or ". " before a letter: not "No. 12"
_SENTENCE = re.compile(r"[।!?]+\s*|(?<!\b[A-Za-z])\.\s+(?=[^\W\d_])|(?<=[a-z]{5})\.\s+(?=\d)(?![1-9]\d{5}(?!\d))")  # nor "M. G. Road"
_CLAUSE = re.compile(rf"[,;\n]|{_SENTENCE.pattern}")
_EDGE = r"-\s,.;:।!?()/"  # what may stand next to a word
_IN, _OUT = rf"(?<![^{_EDGE}])", rf"(?![^{_EDGE}])"
_OWN = "my|our|the|mera|meri|hamara|hamari|मेरा|मेरी|हमारा|हमारी|என்|என்னோட|எங்க|எங்கள்"
_IS = "is|are|hai|है"
_HOME = frozenset("home ghar veedu veetu घर வீடு".split())  # "ghar 45" is a label
_AWAY = re.compile(r"\bout of (?:station|town|city|the city|country|india)\b", re.I)  # no railway station
_I_AM = re.compile(r"\b(?:(?:ab|abhi|toh?)\s+main|main\s+(?:ab|abhi|toh?|yahan|idhar))\b", re.I)  # Hinglish "main", not a main road
_POST = "par|pe|mein|me|mai|ko|पर|पे|में|मे|को"  # "MG Road par", on MG Road
# "in" and "to" are endings in Tamil: "காந்தி ரோடுல இருக்கேன்", I live in Gandhi Road.
_TAMIL_STREETS = {
    "ரோடு": "ரோடுல ரோட்ல ரோட்டுல ரோட்டில் ரோடில் ரோடுக்கு ரோட்டுக்கு", "தெரு": "தெருல தெருவுல தெருவில் தெருவிலே தெருவுக்கு",
    "நகர்": "நகர்ல நகருல நகரில் நகர்க்கு நகருக்கு", "லேன்": "லேன்ல லேனில் லேனுக்கு", "சாலை": "சாலைல சாலையில சாலையில் சாலைக்கு",
    "காலனி": "காலனில காலனியில காலனியில் காலனிக்கு", "அபார்ட்மெண்ட்": "அபார்ட்மெண்ட்ல அபார்ட்மெண்டில் அபார்ட்மெண்ட்டில் அபார்ட்மெண்ட்டுக்கு",
}  # fmt: skip
_TAMIL_IN = {form: street for street, forms in _TAMIL_STREETS.items() for form in forms.split()}


def _any(name: str, *, endings: bool = False, but: str = "", least: int = 1) -> str:
    """Regex for any word of one list, in every language, `but` one and the ones with
    fewer than `least` letters. `endings` picks the entries that are glued to the word
    before them ("*जवळ": बेकरीजवळ)."""
    words = {
        canonical(word).lower()
        for source in (CORE, *(p.understand for p in packs().values()), *(p.roman for p in packs().values()))
        for word in source.get(name, ())
        if word.startswith("*") == endings and word != but and len(word) >= least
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
        self.leads = compiled(rf"(?:^|\s+)(?:(?:{near}|{by}|is|{copula}|which|that|and|jo|aur|जो|और)[\s:=-]*)+$")
        self.no_name = compiled(rf"(?:(?:{near}|{by}|{beside}|{sides}|{copula})\s*)+")
        self.opening = compiled(rf"^(?:(?:{_any('place_aside')}){_OUT}\s*)+(?=\S)")  # "haan temple ke saamne"
        self.street = compiled(rf"{_IN}(?:(?:{_any('place_street')})|[^\W\d_]?-?\d+[^\s,]*){_OUT}")
        self.place = compiled(rf"(?:{_IN}(?:{_any('place_words')})|(?:{glued})){_OUT}")
        self.house = compiled(rf"{_IN}(?:{house})\b\D{{0,12}}\d")
        self.home = compiled(rf"{_IN}(?:{_any('place_home')}){_OUT}")
        self.house_word = compiled(rf"(?:{house})")
        # "no 14", "ghar ka number 9": the label stays with its number
        self.numbered = compiled(rf"(?:(?:{house}|ghar|घर|veetu|veedu|வீடு)\s+(?:(?:ka|ke|का|के)\s+)?)?(?:{number})\s*[.:-]?\s*[A-Za-z]?-?\d")
        # Payment, timing and courier talk: never part of an address.
        self.other_talk = compiled(rf"{_IN}(?:{_any('place_not')}){_OUT}")
        self.aside = compiled(rf"^(?:(?:{_any('place_aside')})\s*)+$")
        self.trailing_is = compiled(rf"\s+(?:{_any('place_is')})$")
        self.wrong = compiled(rf"{_IN}(?:{_any('place_wrong')})")
        self.none = compiled(rf"{_IN}(?:{_any('no')}){_OUT}")
        self.pin_word = compiled(rf"{_IN}(?:{pin})")
        self.fault = compiled(rf"{_IN}(?:{_any('pin_is_wrong')}|missing){_OUT}")
        self.landmark_word = compiled(rf"{_IN}(?:{_any('place_landmark')})")
        self.house_label = compiled(rf"{_IN}(?:{house}|ghar|घर)\s*(?:(?:{_any('place_is')}|ka|ke|का|के|दा|ದ|ന്റെ)\s+)?(?:{number}){_OUT}")
        self.street_word = compiled(rf"{_IN}(?:{_any('place_street')}){_OUT}")
        # "302, not 203", "203 ki jagah 302": which of two numbers is the old one
        self.not_this = compiled(rf"{_IN}(?:{_any('pin_not_this')})\s+(?:(?:{house})\s+(?:(?:{number})\s+)?)?$")
        self.not_that = compiled(rf"\s*(?:{_any('place_is')}\s+)?(?:{_any('pin_is_wrong')}|{_any('pin_is_not')}){_OUT}")
        self.pin_number = compiled(rf"{_IN}(?:{pin})\D*\d+|(?:^|[, ])\d{{5,}}\s*[.]?$")
        # The PIN code with its label: "and my pin code is 411014", "411014 is my pin code".
        ahead = rf"{_IN}(?:(?:and|with|aur|और|{_OWN})\s+)*(?:{pin})(?:\s*(?:number|num|no\.?|{_IS}){_OUT}|\s*[:=-])*\s*"
        behind = rf"(?:\s+(?:{_IS}|{_OWN}){_OUT})*\s+(?:{pin}){_OUT}(?:\s*(?:{_any('place_is')}){_OUT})?"
        self.pin_and_word = compiled(rf"(?:{ahead})?(?<!\d)[1-9][0-9]{{5}}(?!\d)(?:{behind})?")
        # "My house number is 9": the label stays, for the courier, and the "is" goes.
        self.house_is = compiled(rf"({_IN}(?:{house})\s*(?:{number})?)\s*(?:(?:{_IS}){_OUT}|[:=])\s*(?=[A-Za-z]{{0,2}}-?\d)")
        # "ghar number 17 hai Ram Nagar me"
        self.number_is = compiled(rf"({_IN}(?:{house}|ghar|घर)\s*(?:{number})?\s*[A-Za-z]{{0,2}}-?\d[^\s,]*)\s+(?:hai|है)\s+(?=[^\W\d_])")
        self.leads_on = compiled(rf"(?:{_any('place_leads')}|{_any('place_aside')})")
        self.when = compiled(rf"{_IN}(?:{_any('place_when')}){_OUT}")
        self.announces = compiled(rf"(?:{_any('place_address')}|{_any('place_announces')})")
        self.says, self.speaks = compiled(rf"(?:{_any('place_says')})"), compiled(rf"(?:{_any('place_speaks')})")
        self.address_word = compiled(rf"{_IN}(?:{_any('place_address')}){_OUT}")
        # what is left of "the PIN is not 500085, it is 500081" without its numbers
        about_pin = "|".join(_any(name) for name in ("pin_is_not", "pin_not_this", "pin_is_right", "place_is"))
        self.pin_talk = compiled(rf"(?:(?:{pin}|{number}|{_IS}|{_OWN}|{about_pin}|it|it's|its|that|this|code){_OUT}[\s:=-]*)+")
        self.lives = compiled(rf"(?:\s+(?:mein|me|में|मे|par|pe|पर))?\s+(?:{_any('place_lives')})(?:\s+(?:hain|hai|hu|hun|hoon|हैं|है|हूँ|हूं))?$")
        self.sight = compiled(rf"{_IN}(?:{_any('place_sights')}){_OUT}")
        # "Gandhi Road par bhej do": what they ask for, behind the street
        self.requests = compiled(rf"{_IN}(?:{_any('deliver_verbs')}|{_any('place_asks')}|{_any('place_announces')}|{_any('place_lives')}|please|plz|pls|only|thanks|thank you|okay|ok|there|here){_OUT}")
        self.behind = compiled(rf"\s+(?:{_POST}){_OUT}")
        self.old = compiled(rf"{_IN}(?:{_any('place_before')}){_OUT}")
        no = rf"(?:(?:{house})\s+)?(?:{number}){_OUT}"
        self.both_numbers = compiled(rf"{_IN}(?:old|பழைய|पुराना)\s+{no}.{{1,40}}?{_IN}(?:new|புதிய|புது|नया)\s+{no}|{_IN}(?:new|புதிய|புது|नया)\s+{no}.{{1,40}}?{_IN}(?:old|பழைய|पुराना)\s+{no}")
        # "14/2 not 14", "not 12 but 21", "flat 203 nahi 302": the number a customer takes back
        label = rf"(?:{house}|{_any('place_unit')})\s*(?:(?:{number})\s*)?"
        one = rf"(?:{label})?{_NUMBER.pattern}"
        # what follows is another number or nothing: "12 Nai Sarak" and "12 Kadu Road" are streets
        not_it = rf"(?:\s+(?:hai|है))?\s+(?:{_any('place_not_it')}){_OUT}(?:\s+(?:hai|है){_OUT})?(?=\s*(?:$|[,;.।!?]|{one}))"
        self.label = compiled(rf"{_IN}{label}$")
        self.denied = compiled(rf"{_IN}(?:{_any('pin_not_this')})\s+(?:{label})?$")
        self.not_it = compiled(not_it)
        self.taken_back = compiled(rf"(?<=[^\s,;])\s+(?:(?:and|aur|और)\s+)?(?=(?:not|instead of|rather than)\s+{one}|{one}{not_it})")
        self.instead = compiled(rf"({_IN}not\s+{one})\s*,?\s+(?:but|it is|it's|its|use)\s+|({one}{not_it})\s*,?\s+(?=\S)")
        self.unless = compiled(rf"{_IN}(?:provided|assuming|unless|if){_OUT}")
        self.sight_last = compiled(rf"{_IN}(?:{_any('place_sights')})(?:\s+(?:{number})?\s*[A-Za-z]?-?\d{{1,3}}[A-Za-z]?)?$")
        self.talks = compiled(rf"{_IN}(?:{_any('place_talks')}){_OUT}")
        # A school or a road, whatever else is said. "Main" is also "I" in Hinglish.
        self.firm = compiled(rf"{_IN}(?:{_any('place_sights')}|{_any('place_street', but='main')}){_OUT}")
        # "hum Sharma Sweets ke paas rehte hain", "mera ghar mandir ke paas hai"
        self.owner = compiled(rf"^(?:(?:{_OWN.replace('the|', '')}|hum|ham|i|we|हम|मैं|நான்|நாங்க|நாங்கள்|naan|nanga)\s+)+(?:(?:ghar|घर|veedu|வீடு)\s+)?(?=\S)")
        self.person = compiled(rf"(?:me|us|{_any('place_chats')}){_OUT}")
        self.near_me = compiled(rf"{_IN}(?:near (?:me|us)|mere pa?as|hamare pa?as|मेरे पास|हमारे पास){_OUT}")
        self.there_is = compiled(r"^(?:there(?:'s|\s+is)\s+)?(?:(?:a|an|ek|one|एक|ஒரு|oru)\s+)?")
        time = r"\d{1,2}(?:[:.]\d\d)?"  # "5 pm", "till 6"
        till = rf"{_IN}(?:till|until|after|before)\s+"
        self.hour = compiled(rf"(?:{till})?(?<!\d){time}\s*(?:am|pm|a\.m|p\.m|{_any('hour_words', least=3)}){_OUT}|{till}{time}(?![\d/-])|{_IN}(?:at|by|around)\s+(?:\d|1[0-2])(?:[:.]\d\d)?\s*$")
        self.chats = compiled(rf"{_IN}(?:{_any('place_chats')}|[^{_EDGE}\d]{{2,}}(?:{_any('place_chats', endings=True)})){_OUT}")
        # Long numbers are phone or order numbers, unless they are typed as the PIN.
        self.long_digits = compiled(rf"({_IN}(?:{pin})\D{{0,3}}\d{{7,}})|(?<!\d)\d{{7,}}(?!\d)")
        # "Pune 41101, opposite the temple": a digit too few or too many, and not at the end
        cities = "|".join(re.escape(name).replace(r"\ ", r"\s+") for name in sorted(CITIES, key=lambda name: (-len(name), name)))
        self.odd_pin = compiled(rf"({_IN}(?:{cities})[\s.:-]*)(?:\d{{4,5}}|\d{{7,8}})(?!\d)(?![/-]\d)|(,\s*)(?:\d{{5}}|\d{{7,8}})\s*(?=,)")
        # "tomorrow evening at my new address: 14, Rose Lane": the house number at the end of the talk
        number_last = r"(#?\d{1,4}\s?[A-Za-z]?(?:[-/]\d+[A-Za-z]?)?)\s*$"
        self.then_number = compiled(rf"(?:(?<!\d):\s*|{_IN}(?:{_any('place_address')})\s+(?:(?:is|hai|है)\s+)?){number_last}|(?<=\s)(?!(?:\d|1[0-2])\s*$){number_last}")
        self.bad_pin = compiled(rf"(?:{_IN}(?:{pin})\s*[:=-]?\s*)?\d{{5,}}(?!\d)")
        # Two PIN codes, one of them taken back: "500085 is wrong, use 500081".
        between = rf"(?:\s*(?:is|was|hai|tha|the|pin|code|pincode|a|an|my|mera|meri|it's|its|है|था|मेरा|मेरी|पिन|कोड|பின்|కోడ్|పిన్)(?![^{_EDGE}]))*"
        self.pin_wrong = compiled(rf"(?<!\d)[1-9]\d{{5}}(?!\d){between}[\s,:-]*(?:{_any('pin_is_wrong')}){_OUT}(?!\s+(?:address|pata|पता)(?![^{_EDGE}]))(?:\s*(?:{_any('place_is')}){_OUT})?")
        self.pin_no = compiled(rf"(?<!\d)[1-9]\d{{5}}(?!\d){between}[\s,:-]*(?:{_any('pin_is_not')}){_OUT}(?:\s*(?:{_any('place_is')}){_OUT})?")
        self.pin_not = compiled(rf"{_IN}(?:{_any('pin_not_this')}){_OUT}(?:\s+(?:pin|code|pincode|was|is|the|i|gave|said|typed)(?![^{_EDGE}]))*[\s:-]*[1-9]\d{{5}}(?!\d)")
        right, link = _any("pin_is_right"), rf"(?:{_any('place_is')}|hona chahiye|होना चाहिए)"
        # The only PIN code, and it is denied: "411014 is not my pin", "411014 सही नहीं है".
        self.pin_denied = compiled(
            rf"(?<!\d)[1-9]\d{{5}}(?!\d){between}(?:[\s,:-]*(?:{right}){_OUT})?(?:\s*{link}{_OUT})?[\s,:-]*(?:not|isn't|{_any('pin_is_not')}){_OUT}"
            rf"(?:\s*(?:{link}|{right}|my|the|mera|meri|मेरा|मेरी|என்|என்னோட|{pin}){_OUT})*"
        )
        pin_code = r"(?:\s+(?:pin|code|pincode|is|one|hai|the|पिन|कोड|है|பின்|కోడ్|పిన్))*"
        self.pin_right = compiled(rf"{_IN}(?:{right}){_OUT}{pin_code}[\s:-]*([1-9]\d{{5}})(?!\d)|(?<!\d)([1-9]\d{{5}})(?!\d){between}\s+(?:{right}){_OUT}")
        # A phone number, with its "my number is", is never part of an address.
        self.phone = compiled(
            rf"(?:{_IN}(?:{phone}){_OUT}[\s.:-]*){{0,6}}(?:\+?91[\s-]?)?(?<!\d)[6-9]\d{{4}}[\s-]?\d{{5}}(?!\d)"
            rf"(?:\s*(?:{_any('place_is')}){_OUT})?"
        )


# A house number: "302", "B-12", "12/4", "9A". "5th floor" is none.
_NUMBER = re.compile(r"(?<![\w/-])[A-Za-z]?-?\d{1,5}[A-Za-z]?(?:[/-]\w+)*(?![\w])")

# "opp. Star Bakery": the point ends no sentence.
_SHORT = re.compile(r"\b(opp|nr|no|apt|bldg|adj)\.\s*(?=\w)", re.I)

# "my new address: flat 9", "flat 3, it's in Baner": only what follows is the place.
_SAYS_SO = re.compile(r"^(?:[^\d,;\n]*?address:|(?:[^\d,;\n]*?\s)?(?:it is|it's|its)\s+(?:in\s|at\s)?)\s*", re.I)

# The name of a field in front of its value: "street: MG Road", "my building name is Rose Villa".
_FIELD = r"street|road|building|bldg|society|apartment|area|locality|colony|village|सड़क|गली|बिल्डिंग|सोसाइटी|इलाका|தெரு|ஏரியா|கட்டிடம்"
_NAME = r"name|ka naam|ka nam|का नाम|பெயர்|பேர்"
_LABEL = re.compile(
    rf"^(?:(?:{_OWN})\s+)?(?:{_FIELD})(?:\s+(?:{_NAME}))?\s*(?:(?:{_IS})\s+|[:=]\s*)+(?=[^\W\d_])|"
    rf"^(?:(?:{_OWN})\s+)?(?:{_FIELD})\s+(?:{_NAME})\s+(?=[^\W\d_])",
    re.I,
)
_CITY = r"city|town|शहर|நகரம்|ஊர்|నగరం"
_CITY_LABEL = re.compile(rf"(?:(?:{_OWN})\s+)?(?:{_CITY})(?:\s+(?:{_NAME}))?\s*(?:[:=-]|(?:{_IS})\s)\s*([^\d:;=]{{1,70}})", re.I)
# Said after the city. The TMS has no field for it, and the PIN code says it.
_STATES = (
    r"andhra pradesh|arunachal pradesh|assam|bihar|chhattisgarh|gujarat|haryana|himachal pradesh|jharkhand|karnataka|kerala|madhya pradesh|maharashtra|"
    r"manipur|meghalaya|mizoram|nagaland|odisha|orissa|punjab|rajasthan|sikkim|tamil ?nadu|telangana|tripura|uttar pradesh|uttarakhand|west bengal|"
    r"महाराष्ट्र|कर्नाटक|उत्तर प्रदेश|मध्य प्रदेश|राजस्थान|गुजरात|बिहार|हरियाणा|पंजाब|तमिलनाडु|தமிழ் ?நாடு|india|bharat|भारत|இந்தியா"
)
_STATE = re.compile(rf"(\S+)\s*[,\s-]\s*(?:{_STATES})(?![^\W\d_])[\s.]*(?=[-,\s]*(?:(?<!\d)[1-9]\d{{5}}(?!\d)|$))", re.I)

@lru_cache(maxsize=1)
def _patterns() -> _Patterns:
    return _Patterns()


def _not_address(clause: str) -> bool:
    p = _patterns()
    asks = clause.rstrip().endswith("?") and not PIN.search(clause)  # "can you bring it to 12 Rose Lane, Pune 411014?"
    talk = p.other_talk.search(p.sight.sub(" ", clause)) or asks  # "कॉल*" is no part of "कॉलेज"
    return bool(talk and not p.place.search(p.near_me.sub(" ", clause)))  # "the ATM near me had no cash"


def _only_talk(line: str) -> bool:
    """"My address is wrong", "one minute": ordinary words that name no place.
    A line with a number is always kept."""
    p = _patterns()
    words = WORD.findall(line.casefold())
    if not words or any(c.isdigit() for c in line) or not all(ordinary(w) for w in words):
        return False
    if p.wrong.search(line) or p.none.search(line) or not {"wrong", "incorrect"}.isdisjoint(words):
        return True  # "the address is wrong", "there is no landmark"
    line = p.landmark_word.sub(" ", line)  # "which landmark?" names none
    return not p.firm.search(line) or bool(p.talks.search(line))


def _own_home(text: str) -> bool:
    """"my house", "घर": no landmark for the courier."""
    p = _patterns()
    own = p.home.search(text) or p.house_word.search(text) or p.speaks.search(text)
    return bool(own) and not any(c.isdigit() for c in text) and not _words(_without(text, "place_house", "place_home", "place_speaks"))


def _landmark(part: str, city: str, *, has_street: bool) -> tuple[str, str] | None:
    """(what stands before it, the landmark) in one piece of an address. "Near" is
    dropped. Any other side ("opposite", "ke peeche") stays: the courier needs it.
    Until the street is known, a piece with a number may hold both."""
    p = _patterns()
    part = p.owner.sub("", part)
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
        if not match or p.leads.fullmatch(match[1]):
            continue
        if _own_home(match[1]):  # "school near my house", "घर के बगल में राशन की दुकान है"
            other = p.there_is.sub("", p.trailing_is.sub("", part[match.end() :] if comes_first else part[: match.start()]).strip(" :.-"))
            if WORD.search(other) and not _only_talk(other) and not _talks(other):
                return "", other
            continue
        if _only_talk(match[1]) or (p.person.match(match[1]) and not p.firm.search(match[1]) and not _is_name(match[1])):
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
    text = _SHORT.sub(r"\1 ", _AWAY.sub("away", text))
    text = p.long_digits.sub(lambda m: m[1] or " ", p.phone.sub(" ", text))
    text = re.sub(r"([.।!?])[\s,;]+", r"\1 ", text).strip(" ,;")  # "me. , I'm at" -> "me. I'm at"
    sentences = [part.strip(" ,;") for part in _SENTENCE.split(text) if part.strip(" ,;")]
    if len(sentences) >= 2:
        kept = [
            part
            for part in sentences
            if re.search(r"\d", part)
            or p.place.search(part)
            or (p.near_it.match(part) and not _only_talk(part))  # "SBI bank is nearby"
            or p.home.search(part)
            or (city and city.casefold() in part.casefold())
        ]
        if kept and len(kept) < len(sentences):
            text = ", ".join(kept)
    # Then clause by clause: "Flat 3, deliver kal subah" keeps "Flat 3".
    clauses = [c for c in re.split(r"[,;\n]", text) if c.strip(" .")]
    kept = []
    for i, clause in enumerate(clauses):
        if not _not_address(clause):
            kept.append(clause)
        elif i + 1 < len(clauses) and (number := p.then_number.search(clause.strip())) and (number[1] or p.street_word.search(clauses[i + 1])):
            kept.append(number[1] or number[2])
    return text if kept == clauses else ",".join(kept).strip(" ,")


def _one_pin(text: str) -> tuple[str, bool]:
    """The message without the PIN codes the customer takes back, and whether the
    code is now unsettled. "500085 is wrong, use 500081" and "411014 not 411015"
    name one code; "500085 or 500081" names none, so Relay asks."""
    p = _patterns()
    if len(set(PIN.findall(text))) < 2:
        for pattern in (p.pin_wrong, p.pin_denied, p.pin_not):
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


_ABOUT_A_NUMBER = (
    "place_house", "place_home", "place_number", "place_only", "place_rest", "place_says", "place_speaks", "place_address", "place_put_right", "place_aside",
    "pin_is_not", "pin_not_this", "pin_is_right", "pin_is_wrong", "yes", "no", "change",
)  # fmt: skip


_JOINERS = frozenset("ka ke ki ko का के की को of and but aur और just only bas sirf keval बस सिर्फ सिर्फ़ केवल மட்டும் mattum".split())


def _words(text: str) -> list[str]:
    """The words of a text without its numbers."""
    return [w for w in WORD.findall(text.casefold()) if w not in _JOINERS and not any(c.isdigit() for c in w)]


def _only_number(line: str) -> bool:
    """"flat 302", "it's 302, not 203": a house number, and no street. "Free after 6"
    says something else, although every word in it is an ordinary one."""
    if len(line) > 200 or not any(c.isdigit() for c in line):  # longer than any way to say one number
        return False
    return not _patterns().hour.search(line) and not _words(_without(line, *_ABOUT_A_NUMBER))


def _is_name(text: str) -> bool:
    """"I Care Opticals", "New Town": a name by its capitals."""
    words = [w for w in WORD.findall(text) if len(w) > 2 and w[0].isalpha()]
    return len(words) > 1 and not text.isupper() and all(w[0].isupper() for w in words)


def _talks(part: str) -> bool:
    """A sentence and no place: "ok I'm thinking", "soch ke batata hu", "free after 6".
    A place in it ("you will see a big temple"), a house number or the capitals of a
    name say otherwise."""
    p = _patterns()
    firm = p.firm.search(part)
    if _is_name(part) or (firm and not p.hour.search(part)):
        return False
    chats = p.chats.search(part)
    if not any(c.isdigit() for c in part):
        return bool(chats) and not firm
    if p.house.search(part) or _only_number(part):
        return False
    rest = p.chats.sub(" ", p.hour.sub(" ", part))
    unknown = [w for w in _words(rest) if w != "m" and not (ordinary(w) or all(ordinary(x) for x in normalise(w).split()))]
    if chats or rest != part:
        return len(unknown) < (2 if chats else 1)
    # "50 rupees less", but not "makaan 7" or "12th main": a label has one word
    return not unknown and not p.street_word.search(part) and len(_words(_without(part, *_ABOUT_A_NUMBER))) > 1


_AFTERTHOUGHT = re.compile(r"[\s,]+(?:actually|sorry|correction|oops|i mean|matlab|मतलब)\W*$", re.I)  # "14-B actually"


def _renumbered(line: str, said: str) -> str | None:
    """The street line with the house number the customer corrects: "302, not 203".
    Empty when it is not clear which number is the new one, None when there is none."""
    p = _patterns()
    said = _AFTERTHOUGHT.sub("", said)
    numbers = list(_NUMBER.finditer(said))
    near = 60  # characters on either side of a number that say it is the old one
    old, new = [], []
    for n in numbers:
        is_old = p.not_this.search(said[max(0, n.start() - near) : n.start()]) or p.not_that.match(said[n.end() : n.end() + near])
        (old if is_old else new).append(n)
        if len(new) > 1:
            return ""
    if not new:
        return None
    in_line = list(_NUMBER.finditer(line))
    house = p.house.search(line)
    place = (
        next((m for m in in_line if m[0].casefold() in {n[0].casefold() for n in old}), None)
        or next((m for m in in_line if house and m.end() >= house.end()), None)
        or next((m for m in in_line if not p.street_word.search(line[: m.start()].rsplit(",", 1)[-1])), None)
    )
    number = new[0][0]
    return f"{line[: place.start()]}{number}{line[place.end() :]}" if place else f"{number}, {line}"


@cache
def _listed(name: str) -> re.Pattern[str]:
    """One word list of all languages, as nlu.py reads it: with "~", and typing mistakes forgiven."""
    return matcher(w for source in (CORE, *(part for pack in packs().values() for part in (pack.understand, pack.roman))) for w in source.get(name, ()))


def _without(text: str, *names: str) -> str:
    """The text without the phrases of these lists; the rest stays as it was typed."""
    words, read = [], {}  # a word that comes again is normalised once: a message may repeat one 2,000 times
    for m in re.finditer(r"[^\s,;:.।!?؟()]+|[,;:.।!?؟()]", text):
        if m[0] not in read:
            read[m[0]] = normalise(m[0]).split() or [","]
        words += [(token, m.start(), m.end()) for token in read[m[0]]]
    tokens = Tokens(" ".join(word for word, _, _ in words))
    polite, gone = tokens.covered(_listed("place_polite")), set()
    for name in names:
        for start, end in tokens.spans(_listed(name)):
            while end in polite:
                end += 1
            gone.update(range(start, end))
    for i in sorted(gone, reverse=True):
        text = f"{text[: words[i][1]]} {text[words[i][2] :]}"
    return text


_STOREY = frozenset(canonical(word) for word in "floor block मंजिल मजला ब्लॉक மாடி".split())


def address_in(text: str, *, sent: bool = False) -> str:
    """The house and street to deliver to, whatever is said around it: "send it to 14 Rose Lane, near SBI bank, Pune 411014".
    A PIN code alone names an area: a house number or a street has to stand beside it. Without a PIN code
    only a house number in a street counts, and only when the parcel is `sent` there: "2nd floor" is a note."""
    whole = bool(PIN.search(canonical(text)))
    if not (whole or sent):
        return ""
    p, fields = _patterns(), address_fields(text, {}, None)[0]
    line = fields.get("line1") or fields.get("street") or ""
    if not whole:
        streets = {canonical(street.group()).lower() for street in p.street_word.finditer(line)} - _STOREY
        return line if "line1" in fields and streets and not _only_number(line) and not p.sight_last.search(line) else ""
    named = re.match(r"\W*\d+[-/]?\w?\b", line) and any(not ordinary(w) for w in _words(line))  # "5B Rose Villa"
    known = named or p.house.search(line) or p.street_word.search(line) or p.firm.search(line)
    return line if fields.get("pincode") and not _only_number(line) and known else ""


def kept_fields(text: str, known: dict, order: dict, keeps: set[str], *, begun: bool, moved: bool) -> dict | None:
    """The address on the order with only what this message changes in it: "the rest is
    right, the PIN is 411014". {} when all of it stands, None when the message keeps
    nothing of it and is read as an address of its own.

    `keeps`: what they call right, from intents.keeps_address(). `known`: what they gave
    before. `begun`: the chat is about the address already. `moved`: they speak of a new
    place. A part that is given or called wrong by its name corrects that part alone."""
    p = _patterns()
    plain = _without(canonical(text), "place_stands", "place_no_fault", "place_rest", "place_pin_stands")
    said = _without(plain, "place_only", "place_add")
    new = address_fields(said, {}, order["city"])[0]
    before = {part: known[part] for part in ("line1", "street", "landmark", "pincode") if known.get(part)}
    given = {part: new[part] for part in ("line1", "landmark", "pincode") if new.get(part)}
    named = {part for part, word in (("line1", p.house_label), ("landmark", p.landmark_word), ("pincode", p.pin_word)) if word.search(plain)}
    number = "line1" in given and _only_number(given["line1"])
    if number and not (line := _renumbered(before.get("line1") or order["line1"], given.pop("line1"))):
        named.add("line1")
    elif number:
        given["line1"] = line
    before = {part: value for part, value in before.items() if part not in given}  # what is said now counts
    # What only repeats the order corrects nothing.
    before, given, again = (
        {part: value for part, value in parts.items() if (value.casefold() == str(order.get(part, "")).casefold()) is same}
        for parts, same in ((before, False), (given, False), ({**before, **given}, True))
    )
    named -= set(again)
    by_name = not moved and (not begun or (not known and bool(p.fault.search(plain))))
    if by_name and set(given) <= named and ("line1" not in given or number) and (given or p.fault.search(plain)):
        keeps = {*keeps, "rest"}
    if not (given or named or before):
        return {} if "all" in keeps or ("rest" in keeps and again) or (not begun and not moved and set(new) & set(again)) else None
    if "all" in keeps and "rest" not in keeps:
        if ("line1" in given and not number) or "line1" in before:
            return None  # "the address is right: Flat 9, Rose Villa, ..." is read as it stands
        keeps = {"rest"}
    if "rest" in keeps:
        fields = {part: order[part] for part in ("line1", "landmark", "city", "pincode") if order.get(part)}
        for part in named - set(given):  # "only the PIN code is wrong": asked for next
            gone = fields.pop(part, None)
            if part == "line1" and gone:
                fields["street"] = ", ".join(piece.strip() for piece in gone.split(",") if not p.house.search(piece))
        fields |= {**before, **given, **({"digipin": known["digipin"]} if known.get("digipin") else {})}
        if "pincode" in {**before, **given}:
            fields["city"] = new["city"] if "pincode" in given else known.get("city", order["city"])
        return fields
    if "pin" in keeps and "pincode" not in {**before, **given}:
        return {**address_fields(said, known, order["city"])[0], "pincode": order["pincode"]}
    return None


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


def _only_tells(line: str) -> bool:
    """"I shifted house", "पता बदल गया": said before the address, and no part of it."""
    p = _patterns()
    if p.street_word.search(line):
        return False
    rest = _without(line, "place_new", "change", "place_address")
    return bool(p.address_word.search(line)) or all(ordinary(w) for w in WORD.findall(rest.casefold()))


def _led_in(text: str) -> str:
    """The text from its house number on: "my new place is flat 9". Not from the
    number in "not flat 9"."""
    p = _patterns()
    lead = p.lead_in.match(text)
    return text[lead.end() :] if lead and not p.not_this.search(lead[0]) else text


def _known(word: str) -> bool:
    return ordinary(word) or all(ordinary(part) for part in normalise(word).split())


def _from_the_number(text: str) -> str:
    """"Change it to 12 Rose Lane", "I'm at 12, Rose Lane": the everyday words in front of a
    house number go. A place has to follow it, so "after 6" and "2 hours" stay what they are."""
    p = _patterns()
    breaks = [(m.start(), m.end()) for m in _CLAUSE.finditer(text)]
    kept, start = [], 0
    for i, (end, after) in enumerate([*breaks, (len(text), len(text))]):
        clause, number = text[start:end], _NUMBER.search(text, start, end)
        if number and _leads_to_a_number(text[start : number.start()]):
            behind = text[number.end() : end]
            street = behind if behind.strip(" .:-") else text[after : breaks[i + 1][0] if i + 1 < len(breaks) else len(text)]
            at_an_hour = p.hour.match(text, number.start()) or (p.hour.search(text, start, number.end()) and text[start : number.start()].split()[-1].lower() != "at")
            if _names_a_place(street) and not at_an_hour:
                clause = text[number.start() : end]
                kept[-1:] = [", " if b.strip() == "." else b for b in kept[-1:]]  # "You have the wrong one. It is 12 Rose Lane"
        kept += [clause, text[end:after]]
        start = after
    return "".join(kept)


def _leads_to_a_number(lead: str) -> bool:
    """"send it to", "bhai ye lo". The last word decides: "room", "pocket" or "quarter" is a label."""
    p, lead = _patterns(), _I_AM.sub("ab", lead)
    last = next((w for w in reversed(WORD.findall(lead.casefold())) if w.strip("-–#")), "")
    leads = p.says.fullmatch(last) or p.speaks.fullmatch(last) or p.announces.fullmatch(last) or p.leads_on.fullmatch(last)
    return bool(leads) and last not in _HOME and _only_speaks(lead)


def _only_speaks(lead: str) -> bool:
    """Ordinary words that belong to no address."""
    p = _patterns()
    words = [w for w in WORD.findall(lead.casefold()) if w.strip("-–#")]
    if not words or any(c.isdigit() for c in lead) or _is_name(lead) or p.old.search(lead) or p.address_word.search(lead):
        return False  # _announced() reads "my new address is"
    label = p.firm.search(lead) or p.place.search(lead) or p.house_word.search(lead) or p.landmark_word.search(lead) or p.pin_word.search(lead)
    if label or p.near.search(f"{lead} x") or p.by.search(f"{lead} x") or p.numbered.search(f"{lead} 1") or p.not_this.search(lead):
        return False
    return all(_known(w) or any(kind.fullmatch(w) for kind in (p.says, p.speaks, p.announces, p.leads_on)) for w in words)


def _without_request(part: str) -> str:
    """"Gandhi Road par bhej do", "MG Road please deliver there": the street alone."""
    p = _patterns()
    ends = [m.start() for m in p.behind.finditer(part)] + [m.end() for m in p.firm.finditer(part)]
    for end in sorted(e for e in ends if e):
        talk = part[end:]
        words = WORD.findall(talk.casefold())
        if words and p.requests.search(talk) and not p.firm.search(talk) and not any(c.isdigit() for c in talk) and all(_known(w) for w in words):
            return part[:end]
    return part


def _of_the_new_home(text: str) -> str:
    """"12 MG Road is wrong, it is 21 MG Road", "my old address was 12 MG Road, now 21, Rose Lane",
    "flat 203 nahi 302": the new one counts. "Old No 5, New No 7" are two numbers of one house, and
    "Old Airport Road" is a name."""
    p = _patterns()
    if p.both_numbers.search(text):
        return text
    whole = text
    if len(_NUMBER.findall(PIN.sub(" ", text))) > 1:

        def apart(m: re.Match[str]) -> str:
            before = re.split(r"[,;\n]", m.string[max(0, m.start() - 60) : m.start()])[-1]
            return m[0] if p.label.search(before) and not _NUMBER.search(before) else ", "  # "Building not 5 but 6"

        text = p.instead.sub(lambda m: f"{m[1] or m[2]}, ", p.taken_back.sub(apart, text))
    breaks = [(m.start(), m.end()) for m in _CLAUSE.finditer(text)]
    pieces, start = [], 0
    for end, after in [*breaks, (len(text), len(text))]:
        clause, number = text[start:end], _NUMBER.search(text, start, end)
        before, behind = text[start : number.start()] if number else "", text[number.end() : end] if number else ""
        over = bool(number and (p.fault.search(clause) or p.old.search(clause) or p.denied.search(before) or p.not_it.match(behind)))
        pieces.append((text[start:after], before, bool(number), over))
        start = after
    if not any(over for *_, over in pieces) or not any(number and not over for *_, number, over in pieces):
        return whole
    kept, label = [], ""
    for piece, before, number, over in pieces:
        if over:
            named = p.label.search(before) or p.label.search(p.denied.sub("", before))  # "Building not 5 but 6"
            label = label or (named[0].strip() if named else "")
            continue
        if number and label and not p.label.search(before):  # "flat 203 nahi, 302 hai": flat 302
            piece = f"{before.rstrip()} {label} {piece[len(before) :]}"
        label = "" if number else label
        kept.append(piece)
    return "".join(kept)


def _names_a_place(text: str) -> bool:
    """"Rose Lane", "Shanti Nagar", and no landmark or second number."""
    p = _patterns()
    if any(c.isdigit() for c in text) or p.near.search(text) or p.by.search(text):
        return False
    return bool(p.firm.search(text) or p.place.search(text)) or _is_name(text) or any(not _known(w) for w in _words(text))


def _announced(text: str) -> str:
    """The place without the words that announce it: "my new address is 12 MG Road",
    "bhai mera ghar B-14 Shanti Nagar". A name may begin with an ordinary word ("Good
    Luck Apartments"), so only what announces goes."""
    p = _patterns()
    if _CITY_LABEL.match(text) or _LABEL.match(text):
        return text  # "city: New Town": the label is read with the piece it belongs to
    cut = 0
    announced, only_speaks = False, True
    for m in re.finditer(r"[^\s,;:]+|[,;:]", text):
        word = m[0].casefold().strip(".-–")
        says, speaks = p.says.fullmatch(word), p.speaks.fullmatch(word)
        letter = not says and not speaks and re.match(r"[^\W\d_][^\w\s]?\s+\d", text[m.start() :])  # "B 204"
        if letter or any(c.isdigit() for c in word) or p.house_word.fullmatch(word) or p.numbered.match(text, m.start()):
            cut = m.start() if only_speaks else cut
            break
        if word == ":":
            cut, announced, only_speaks = m.end(), True, True
        elif not word or word in ",;":
            if not only_speaks:
                break
            cut = m.end()
        elif p.landmark_word.match(word) or p.pin_word.match(word):
            break
        elif p.announces.fullmatch(word) or (not only_speaks and (word == "is" or p.trailing_is.search(f" {word}"))):
            cut, announced, only_speaks = m.end(), True, True
        elif announced and (says or p.fault.fullmatch(word)):
            cut = m.end()
        elif speaks or (says and only_speaks):
            continue
        elif announced or not ordinary(word) or p.place.fullmatch(word):
            break
        else:
            only_speaks = False
    return text[cut:].strip(" ,;:-–") or text


def _to_the_point(text: str) -> str:
    """The text without the state, and without the talk behind the PIN code: "...
    Pune, Maharashtra 411014 please deliver here"."""
    p = _patterns()
    while (state := _STATE.search(text)) and ("," in state[0] or state[1].casefold().strip(".,") in CITIES):
        text = text[: state.end(1)] + text[state.end() :]
    pins = list(PIN.finditer(text))
    if len(pins) != 1 or p.pin_denied.search(text):
        return text
    end = pins[0].end()
    talk = text[end:]
    if not re.match(r"[\s,;.]", talk) or re.search(r"\d", talk) or any(_is_name(part) for part in re.split(r"[,;.\n]", talk)):
        return text  # "411014, Green Park"
    of_the_address = (p.pin_word, p.landmark_word, p.fault, p.none, p.place, p.home, p.by, p.near)
    if any(word.search(talk) for word in of_the_address):
        return text
    ordinary_talk = p.other_talk.search(talk) or all(ordinary(w) for w in WORD.findall(talk.casefold()))
    return text[:end] if ordinary_talk else text


def address_fields(text: str, previous: dict, city: str | None) -> tuple[dict, str | None]:
    """Merge a partial correction into `previous`. Returns the fields and the
    template key of what is still missing (None when the address is complete)."""
    p = _patterns()
    data = dict(previous)
    if city:
        data.setdefault("city", city)
    text = re.sub(r"[^\s,.;]+", lambda word: _TAMIL_IN.get(word[0], word[0]), canonical(text))
    text = _to_the_point(re.sub(r"[()\[\]{}]", ",", text))
    corrected = _renumbered(data["line1"], text) if data.get("line1") and _only_number(text) else None  # "302, not 203"
    text = _from_the_number(_of_the_new_home(text))
    text = _address_only(text, city or data.get("city"))
    text, unsettled = _one_pin(text)
    if unsettled:
        data.pop("pincode", None)
    pin = PIN.search(text)
    if p.wrong.search(text):  # "the address is wrong. It is Flat 9, ..."
        text = re.sub(r"^.*?(?:[।.]\s+(?:it is |it's |its )?|address:\s*)", "", text, count=1, flags=re.I)
        if pin and not PIN.search(text):  # "the PIN code is wrong, it is 411014. Flat 9, ..."
            text = f"{text}, {pin.group()}"
    invalid = False
    text, named = _city_before_pin(_SAYS_SO.sub("", text))
    if pin:
        data["pincode"] = pin.group()
    elif p.pin_number.search(text):
        data.pop("pincode", None)
        invalid = True
        text = p.bad_pin.sub("", text)
    elif p.odd_pin.search(text):
        data.pop("pincode", None)
        invalid = True
        text = p.odd_pin.sub(lambda m: m[1] or m[2], text)
    cleaned = p.house_is.sub(r"\1 ", p.pin_and_word.sub("", text))
    if invalid:
        cleaned = re.sub(r"[,;]\s*[^,;]*\d{5,}[^,;]*$", "", cleaned)
    cleaned = _announced(_led_in(cleaned.strip()).strip(" ,.-"))
    parts = []
    for part in re.split(rf"[,;\n]|{_SENTENCE.pattern}", cleaned):
        if p.unless.search(part) and _talks(part):
            continue  # "provided it is the blue one"
        part = _SAYS_SO.sub("", part.strip(" :.-"))
        if not parts:  # "We have moved. My new address is 27, Gandhi Road"
            part = _announced(_led_in(part))
        if not part or (invalid and p.pin_word.match(part)):
            continue
        # A labelled city is unambiguous. Never infer it from a bare locality
        # or from street names such as "City Road".
        city_label = _CITY_LABEL.fullmatch(part)
        if city_label and any(c.isalpha() for c in city_label[1]):
            data["city"] = named = city_label[1].strip()
            continue
        if p.pin_talk.fullmatch(part):
            continue
        part = _LABEL.sub("", part)
        if re.fullmatch(rf"(?:(?:{_OWN})\s+)?(?:{_CITY})(?:\s+(?:{_IS}))?", part, re.I) and named:
            continue  # "city Pune 411014": the name was read with the PIN code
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
        if ":" in part and not p.hour.search(part):  # "address adhoora hai: Test Lane" keeps only the address
            part = re.split(r":(?!\d\d(?!\d))", part)[-1].strip()
        part = _without_request(p.lives.sub("", part))
        if _talks(part):
            continue
        part = p.number_is.sub(r"\1 ", p.trailing_is.sub("", part).strip())
        part = re.sub(r"\s+(?:mein|me|में|मे)$", "", part, flags=re.I)  # "Rose Villa mein hai"
        if part and not p.aside.match(part) and part.casefold() != data.get("city", "").casefold():
            parts.append(part)
    first = next((i for i, part in enumerate(parts) if any(c.isdigit() for c in part)), 0)
    parts = [part for i, part in enumerate(parts) if i >= first or not (p.when.search(part) and _only_speaks(part))]  # "last week, 21 Rose Lane"
    if named:
        data["city"] = named
    elif pin and city and data["city"] == city:
        data["city"] = city_for(pin.group(), city)
    line = re.sub(r"\s+", " ", ", ".join(parts))
    if _only_talk(line):
        line = ""  # "wrong address", "sure, one minute"
    elif line and previous.get("line1") and not (pin or previous.get("landmark") or p.house.search(line)) and data.get("landmark"):
        # Relay asked for the landmark: "gate no 4, SBI ke paas" is all of it, and
        # "44 Lake View Road, near the water tank" is a street line with its landmark.
        if not (_NUMBER.match(line) and p.street_word.search(line)):
            data["landmark"], line = f"{line}, {data['landmark']}", ""
    elif line and previous.get("line1") and not (pin or data.get("landmark") or p.house.search(line)) and p.sight_last.search(line):
        data["landmark"], line = line, ""  # "gate 2", "1 MG Road signal"
    if _only_number(previous.get("line1") or ""):  # "Flat 12B", and the street in a message of its own
        with_it, asked = data.get("landmark") != previous.get("landmark"), previous.get("landmark") or ""
        if line and _names_a_place(line):  # after "Which landmark?" a name is the landmark
            if p.firm.search(line) or p.place.search(line) if pin else (with_it or not previous.get("pincode")):
                data["line1"], line = f"{previous['line1']}, {line}", ""
        elif not line and with_it and p.street_word.search(asked) and not p.none.search(text):
            data["line1"] = f"{previous['line1']}, {asked}"  # the street was the answer, and here comes the landmark
    if pin and previous.get("line1") and not re.search(r"\d", line):
        line = ""
    if not data.get("city") and data.get("line1") and line and not pin and not re.search(r"\d", line):
        data["city"] = line  # the answer to "which city?"
    elif re.search(r"\d", line) and not re.search(r"\d{9,}", line):
        street = data.pop("street", "")
        # A house number sent after the street completes it; the street is kept. A line
        # with a name of its own needs nothing but a real street from before.
        named_itself = not all(ordinary(w) or any(c.isdigit() for c in w) for w in WORD.findall(line.casefold()))
        if street and street.casefold() not in line.casefold() and (not named_itself or p.street_word.search(street)):
            data["line1"] = f"{line}, {street}"
        else:
            known = data.get("line1")
            numbered = corrected or (_renumbered(known or "", line) if _only_number(line) else "")
            if numbered is not None:  # "not 5" names no house
                data["line1"] = known and numbered or line
    elif data.get("line1") and not pin and not data.get("landmark") and line:
        data["landmark"] = line
    elif not data.get("line1") and line and not _only_tells(line):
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
