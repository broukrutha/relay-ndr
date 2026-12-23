"""Spelling variants, folded to one form before any word list is consulted.

People type "tmrw", "nhi", "msg", "dont". `respell` maps each variant to the
spelling used in the word lists, so a list holds every word once. The words
that decide a day or a slot are found in three more ways:

- shortened: "aftrnn", "wdnsdy", "syntrm" keep every consonant in order;
- mistyped: "tomorow", "wensday", "evning" are one or two slips away;
- spelled by ear: "saayanthram", "madyaanam" sound like the listed word.

Only the matching form changes; the message is stored as it was typed.
"""

from __future__ import annotations

import re
from functools import lru_cache

_VARIANTS: dict[str, str] = {
    # English
    "don't": "dont donot do'nt dnt dun't",
    "can't": "cant cannot cnt",
    "won't": "wont woudnt wouldn't wouldnt",
    "didn't": "didnt didint",
    "wasn't": "wasnt",
    "isn't": "isnt aint ain't",
    "doesn't": "doesnt dosent doesn",
    "haven't": "havent",
    "hasn't": "hasnt",
    "couldn't": "couldnt",
    "shouldn't": "shouldnt",
    "weren't": "werent",
    "where": "whr wher",
    "what's": "whats wats whts",
    "where's": "wheres whrs",
    "who's": "whos whoz",
    "what": "wht wat",
    "when": "whn",
    "why": "wy whyy",
    "how": "hw",
    "order": "ordr oder odr ordar aarder",
    "please": "pls plz plzz plss pleasee plse plese pl",
    "you": "u",
    "your": "ur",
    "are": "r",
    "message": "msg mesage messege massage mssg mesg messg",
    "messages": "msgs mesages messeges massages mssgs",
    "whatsapp": "watsapp whatsap wtsapp",
    "tomorrow": "tmrw tmr tmrrw tmro tmoro tommorow tmw tmrow tomo tomrw tomrow tomm tmrrow 2moro 2mrw 2morrow 2mro tom tomorrows",
    "today": "tdy tody tdoay 2day tday todays todayy toady todya",
    "good": "gd gud gudd",
    "morning": "mrng morn mng mornings mrnin mrnng mornng",
    "afternoon": "aftrnoon afternun noon midday afternoons aftnoon aftrn aftn aft aftnn aftnon",
    "evening": "evng eve evenings evn evenin",
    "night": "nite nights midnight nyt",
    "monday": "mon mondays",
    "tuesday": "tue tues tuesdays",
    "wednesday": "wed weds wednesdays",
    "thursday": "thu thur thurs thursdays",
    "friday": "fri fridays",
    "saturday": "sat saturdays",
    "sunday": "sun sundays",
    "yes": "yess yeah yea yep yup yess yaa yah yess yus",
    "ok": "okay okk okie okey okays okayy kk oky",
    "no": "noo nope nah nop",
    "available": "availble avilable avaliable availabe",
    "delivery": "delivary dilivery delivry delevery deliveri dlvry",
    "deliver": "delivr diliver delever",
    "parcel": "prcl percel parcal parsel parsal parcle",
    "address": "adress addres addrss adres",
    "before": "b4 befor bfr bfore",
    "after": "aftr",
    "because": "bcoz coz cuz becoz bcz",
    # Hinglish
    "nahi": "nahin nai nhi nahii nehi nhin nahee nahiin",
    "mat": "mt matt",
    "kal": "kl kaal kall",
    "aaj": "aj aaaj aajj",
    "parso": "parson parsoon parsooon parsoo parsu",
    "subah": "subha subeh sube subhe subaha suba subh",
    "savere": "savera sawere sabere",
    "shaam": "sham shm saam shaamm",
    "dopahar": "dopehar dupahar dopaher dophar dupeher duphar dupahr dopher dopahr dupehar",
    "raat": "rat raatt",
    "karo": "kro krro kare karen karein karey",
    "karna": "krna karana",
    "kar": "kr",
    "kardo": "krdo kardoo",
    "kardena": "krdena",
    "kijiye": "kijie kijiyega kijiega kariye kariyega",
    "bhejo": "bhejoo bhjo bejo beejo",
    "bhejna": "bhjna bejna",
    "bhejiye": "bhejie bhejiyega bhejiega bhejein bhejen bheje",
    "dijiye": "dijie dijiyega dijiega",
    "chahiye": "chaiye chahie chahye chaahiye chahiy chaheye chaiyea chiye",
    "aaiye": "aaiyega aiye aaiega aiyega aayiye",
    "aana": "ana aanaa",
    "aao": "aaoo ao",
    "aaja": "aajao aajaao ajao aja",
    "aajana": "ajana",
    "aajaiye": "aajaiyega ajaiye",
    "hoon": "hun hu hoo huun",
    "hai": "h he haii",
    "hain": "haie",
    "theek": "thik tik theekh thk teek",
    "achha": "acha accha achaa acchha",
    "haan": "han haa haaan ha hn haanji haanjee hanji hnji hanjii",
    "bhai": "bhaiya bhaiyya bhayya",
    "mein": "mei mai",
    "pehle": "pahle phle pehele pahele",
    "baad": "baadme baadmein",
    "baje": "bje bajey bajay bajhe baj",
    "band": "bandh bund",
    "bilkul": "bilkool",
    "galat": "glat",
    "somvar": "somwar somvaar somwaar",
    "mangalvar": "mangalwar mangalvaar mangalwaar",
    "budhvar": "budhwar budhvaar budhwaar",
    "guruvar": "guruwar guruvaar guruwaar veervar brihaspativar",
    "shukravar": "shukrawar shukrwar shukrvar sukrawar shukarvar shukarwar shukravaar shukrawaar jumma",
    "shanivar": "shaniwar shanivaar shaniwaar sanichar",
    "ravivar": "raviwar ravivaar raviwaar itwar itvar itwaar itvaar etwar",
    "tarikh": "tareekh tariq tarik tarekh",
    "mangwaya": "mangaya mangvaya mngaya mngwaya",
    "wapas": "vapas vaapas waapas wapis vapis",
    "dobara": "dubara dobaara",
    "courier": "couriar curier kurier",
    "between": "btwn betwn btween",
    # Hindi
    "सोमवार": "सोमवर",
    "मंगलवार": "मंगलवर",
    "बुधवार": "बुधवर",
    "गुरुवार": "गुरुवर गुरूवार",
    "शुक्रवार": "शुक्रवर",
    "शनिवार": "शनिवर",
    "रविवार": "रविवर",
    "ठीक": "ठिक ठीख",
    "नहीं": "नही नहि नई",
    "मैसेज": "मेसेज मेसज मैसज मेसेजेस मैसेजेस",
    "डिलीवरी": "डिलिवरी डेलिवरी डिलेवरी",
    "ऑर्डर": "आर्डर ओर्डर",
    "भेजिए": "भेजिये भेजिएगा भेजियेगा भेजें",
    "दीजिए": "दीजिये दीजिएगा दें",
    "कीजिए": "कीजिये कीजिएगा करिए करिये करें",
    "आइए": "आइये आइएगा आइयेगा आएं",
    "चाहिए": "चाहिये",
    "परसों": "परसो",
    "फोन": "फ़ोन",
    "हां": "हाँ हा हाँजी हांजी",
    "मैं": "मै",
    # Tamil
    "வேண்டாம்": "வேணாம் வேணாங்க வேண்டாங்க வேண்டா வேணா",
    "இல்லை": "இல்ல இல்லீங்க இல்லைங்க இல்லங்க",
    "மெசேஜ்": "மெசேஜ மேசேஜ் மெஸேஜ் மெசஜ் மேசேஜ மெசேஜஸ் மெசேஜுகள் மெசேஜ்கள்",
    "naalai": "nalai naalaikku nalaikku naalaiku nalaiku naalaki nalaki naalaikki nalaikki naliku naalaikke nalaike",
    "innaikku": "innaiku inniku innikku innaikki inaiku indru inru innaiki",
    "kaalai": "kalai kaalaila kalaila kaalaiyil kaalaiyila kalaiyila",
    "maalai": "malai maalaila malaila saayangalam sayangalam sayantharam saayandharam sayandram",
    "mathiyam": "madhiyam mathiyanam madhiyaanam mathiyaanam mathyanam",
    "vendam": "venam vendaam venaam",
    "illa": "illai ille illainga",
    "pannatheenga": "pannadheenga pannadinga pannathinga pannadhinga pannathenga pannaatheenga pannaadheenga",
    "anuppatheenga": "anuppadheenga anupadheenga anupatheenga anuppathinga anupathinga anuppadhinga anuppaadheenga anupadhinga anupaadhinga anupaadheenga anupaatheenga",
    "varatheenga": "varadheenga varathinga varadhinga varaadheenga varaatheenga",
    "போன்": "ஃபோன் பஃோன்",
    # Other languages in Roman letters
    "repu": "repuu reppu raepu",
    "udayam": "vudayam udayaam",
    "madhyanam": "madyanam madhyaanam madyaanam madhyannam madhanam",
    "sayantram": "sayantranm saintram saayantrm sayamtram",
    "avunu": "avnu avunuu awunu avununu",
    "vaikunneram": "vykunneram vaikuneram",
    "naale": "naalee",
    "naaku": "naku",
    "ekkada": "ekada yekkada ekkadaa",
    "enduku": "endhuku yenduku endku",
    "eppudu": "epudu yeppudu epdu eppdu",
    "entha": "yentha enthaa",
}
# Typing slips are forgiven only in long words that decide a date or slot.
_LONG = (
    "tomorrow", "morning", "afternoon", "evening", "dopahar", "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday", "sunday",
)


# Words of other languages that people shorten the same way.
_ROMAN_SLOTS = (
    "sayantram", "madhyanam", "madhyahnam", "udayam", "poddunne", "dopahar", "beligge", "vaikittu", "vaikunneram", "sandhyakali",
)
# Everyday English words that look like a shortened or mistyped day or slot.
_ENGLISH = frozenset(
    "even event events evident after afterwards morn mourn mourning moving money monkey many tomato tomatoes manday sundry someday "
    "friend friends friendly fried friar thirsty thirty tender founder under dinner deeper doppler sender".split()
)


def _slips(a: str, b: str, limit: int) -> bool:
    """Edit distance (insert, delete, replace, swap) of at most `limit`."""
    if abs(len(a) - len(b)) > limit:
        return False
    two: list[int] = []
    one = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            cost = min(one[j] + 1, row[j - 1] + 1, one[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, two[j - 2] + 1)
            row.append(cost)
        two, one = one, row
    return one[-1] <= limit


def _shortened(token: str, word: str) -> bool:
    """`token` is `word` with vowels left out: "aftrnn", "mrng", "wdnsday"."""
    if len(token) < 3 or token[0] != word[0] or _consonants(token) != _consonants(word) or len(_consonants(word)) < 3:
        return False
    if len(_consonants(word)) >= 5 and not word.endswith("day"):
        return True  # "aftrnun": the vowels no longer matter
    letters = iter(re.sub(r"(.)\1", r"\1", word))
    return all(letter in letters for letter in re.sub(r"(.)\1", r"\1", token))


def _consonants(word: str) -> str:
    return re.sub(r"(.)\1+", r"\1", word[0] + re.sub("[aeiou]", "", word[1:]))


# Roman spellings of one sound in the Indian languages.
_SOUNDS = tuple(
    (re.compile(pattern), letter)
    for pattern, letter in (
        ("ee|ii|iy", "i"), ("oo|uu", "u"), ("ou", "o"), ("(?<=[kgcjtdpbs])h", ""), ("(?<=[aeiou])h(?=[^aeiou]|$)", ""),
        ("w", "v"), ("z", "j"), (r"(.)\1+", r"\1"),
    )
)


def by_ear(word: str) -> str:
    for pattern, letter in _SOUNDS:
        word = pattern.sub(letter, word)
    return word


@lru_cache(maxsize=1)
def _spoken() -> tuple[dict[str, str], dict[str, str]]:
    """Day, slot and answer words of the other languages typed in Roman
    letters: by sound, and with every spelling a list already has."""
    from relay.conversation.languages import packs
    from relay.conversation.lexicon import CORE, ROMAN

    sounds: dict[str, str] = {}
    known: dict[str, str] = {}
    for source in (ROMAN, *(p.roman for p in packs().values()), CORE):
        for name in ("today", "tomorrow", "day_after", "morning", "afternoon", "evening", "yes", "no", "deliver_verbs"):
            for entry in source.get(name, ()):
                if entry.isascii() and entry.isalpha():
                    known[entry] = entry
                    if len(entry) >= 5:
                        sounds.setdefault(by_ear(entry), entry)
    return sounds, known


@lru_cache(maxsize=8192)
def respell(token: str) -> str:
    if token in _TABLE:
        return _TABLE[token]
    if not (token.isascii() and token.isalpha()) or len(token) < 4 or token in _KNOWN:
        return token
    if token in _ENGLISH:
        return token
    for word in _LONG:
        if _shortened(token, word):
            return word
        # A weekday keeps its "-day" ending: Sundar and Mondal are names.
        if len(token) < 6 or (word.endswith("day") and not {"d", "y"} <= set(token[-3:])):
            continue
        if token[0] == word[0] and _slips(token, word, 2 if len(word) >= 8 else 1):
            return word
    sounds, known = _spoken()
    if token in known:
        return token
    if len(token) >= 5 and (heard := sounds.get(by_ear(token))):
        return _TABLE.get(heard, heard)
    return next((word for word in _ROMAN_SLOTS if _shortened(token, word)), token)


def _build() -> tuple[dict[str, str], frozenset[str]]:
    from relay.conversation.scripts import fold

    table: dict[str, str] = {}
    for word, variants in _VARIANTS.items():
        for variant in variants.split():
            table[fold(variant)] = fold(word)
    # English words one slip away from a day or slot word.
    known = frozenset({*map(fold, _VARIANTS), "moving", "mourning", "sundry", "someday"})
    return table, known


_TABLE, _KNOWN = _build()
