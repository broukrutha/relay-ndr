"""Which words are ordinary talk in any of the languages, and which may be a name.

Two parts of Relay need to tell them apart: only ordinary words are shown to a
language model (model.py), and a line of nothing but ordinary words is no
street (address.py)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import lru_cache

from relay.conversation import templates
from relay.conversation.everyday import COMMON
from relay.conversation.languages import packs
from relay.conversation.lexicon import CORE, ENGLISH_COMMON, ROMAN

WORD = re.compile(r"[^\s,.;:!?؟।()\"“”‘’*_~|/\\<>\[\]{}@#+=]+")
# Cities whose name on its own, between commas, can only be the city.
CITIES = frozenset(
    "agra|ahmedabad|aurangabad|bangalore|bengaluru|bhopal|bhubaneswar|chandigarh|chennai|coimbatore|cuttack|dehradun|delhi|new delhi|"
    "faridabad|ghaziabad|gurgaon|gurugram|guwahati|hubli|hyderabad|indore|jaipur|jammu|jamshedpur|jodhpur|kanpur|kochi|kolkata|"
    "kozhikode|lucknow|ludhiana|madurai|mangalore|mangaluru|mumbai|mysore|mysuru|nagpur|nashik|navi mumbai|noida|patna|pondicherry|"
    "puducherry|pune|raipur|rajkot|ranchi|salem|secunderabad|srinagar|surat|thane|thiruvananthapuram|tiruchirappalli|trivandrum|"
    "udaipur|vadodara|varanasi|vijayawada|visakhapatnam|vizag|warangal|"
    "दिल्ली|नई दिल्ली|मुंबई|पुणे|बेंगलुरु|हैदराबाद|चेन्नई|कोलकाता|जयपुर|लखनऊ|சென்னை|கோயம்புத்தூர்|மதுரை|பெங்களூரு|మైసూరు|హైదరాబాద్|విజయవాడ|"
    "విశాఖపట్నం|బెంగళూరు|ಬೆಂಗಳೂರು|ಮೈಸೂರು|കൊച്ചി|തിരുവനന്തപുരം|मुंबई|નાગપુર|અમદાવાદ|સુરત|কলকাতা|গুৱাহাটী|ଭୁବନେଶ୍ୱର|ਲੁਧਿਆਣਾ|دہلی|ممبئی|حیدرآباد".split("|")
)
# Words of the lists that are also people's or cities' names.
ALSO_NAMES = frozenset("karan nisha pooja ram sudha manish manikandan mani subhash dadar kondapur biju indu karuna manisha sandhya alagappan khushi anna anya avi reva bedi bhat das "
    "kotha kottha navin nidhan nidhana नवीन નવીન "
    "isha janya karnik karaikudi pathak sai sara veer andre ben jane karen kara shari sheri पूजा राम दिलीप मित्रा পূজা রবি পુજા પૂજા મણિ ବାବୁ ମାର୍କଣ୍ଡ ମଙ୍ଗଳ".split()) | CITIES


@lru_cache(maxsize=1)
def vocabulary() -> tuple[frozenset[str], frozenset[str]]:
    """Whole words, and the beginnings that the word lists name."""
    whole: set[str] = set(ENGLISH_COMMON) | COMMON
    begins: set[str] = set()

    def collect(entries: Iterable) -> None:
        for entry in entries:
            if not isinstance(entry, str):
                collect(entry)
                continue
            for word in entry.casefold().split():
                if word.endswith("*"):
                    begins.add(word[:-1])
                elif word.strip("*~"):
                    whole.add(word.strip("*~"))

    for source in [CORE, ROMAN, *(part for pack in packs().values() for part in (pack.understand, pack.roman))]:
        for name, entries in source.items():
            if not name.startswith("place"):
                collect(entries)
    for texts in [*templates._T.values(), *(pack.templates for pack in packs().values())]:
        for said in texts.values():
            whole.update(WORD.findall(re.sub(r"\{.*?\}", " ", said).casefold()))
    return frozenset(whole - ALSO_NAMES), frozenset(begins)


def ordinary(word: str) -> bool:
    """On a list as it is, or as a long enough beginning with a short ending:
    "deliver" + "ing", but not "kora" + "mangala"."""
    whole, begins = vocabulary()
    if word in whole:
        return True
    shortest = 5 if word.isascii() else 4
    return any(word[:n] in begins for n in range(max(shortest, len(word) - 4), len(word) + 1))
