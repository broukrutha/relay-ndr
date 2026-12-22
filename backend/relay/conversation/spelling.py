"""Spelling variants, folded to one form before any word list is consulted.

People type "tmrw", "nhi", "msg", "dont". `respell` maps each variant to the
spelling used in the word lists, so a list holds every word once. Long English
day and slot words also survive a typo ("tomorow", "wensday", "evning").
Only the matching form changes; the message is stored as it was typed.
"""

from __future__ import annotations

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
    "please": "pls plz plzz plss pleasee plse plese pl",
    "you": "u",
    "your": "ur",
    "are": "r",
    "message": "msg mesage messege massage mssg mesg messg",
    "messages": "msgs mesages messeges massages mssgs",
    "whatsapp": "watsapp whatsap wtsapp",
    "tomorrow": "tmrw tmr tmrrw tmw tmrow tomo tomrw tomrow 2moro 2mrw 2morrow 2mro tom tomorrows",
    "today": "tdy 2day tday todays todayy toady todya",
    "morning": "mrng morn mng mornings",
    "afternoon": "aftrnoon afternun noon midday afternoons aftnoon",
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
    "parcel": "parcal parsel parsal parcle",
    "address": "adress addres addrss adres",
    "before": "b4 befor",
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
    "shaam": "sham saam shaamm",
    "dopahar": "dopehar dupahar dopaher dophar dupeher duphar dopher dopahr dupehar",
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
    "bhai": "bhaiya bhaiyya bhayya bro",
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
    "shukravar": "shukrawar shukravaar shukrawaar jumma",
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
    "mathiyam": "madhiyam mathiyanam madhyanam madhiyaanam mathiyaanam",
    "vendam": "venam vendaam venaam",
    "illa": "illai ille illainga",
    "pannatheenga": "pannadheenga pannadinga pannathinga pannadhinga pannathenga pannaatheenga pannaadheenga",
    "anuppatheenga": "anuppadheenga anupadheenga anupatheenga anuppathinga anupathinga anuppadhinga anuppaadheenga",
    "varatheenga": "varadheenga varathinga varadhinga varaadheenga varaatheenga",
    "போன்": "ஃபோன் பஃோன்",
}
# Typing slips are forgiven only in long words that decide a date or slot.
_LONG = (
    "tomorrow", "morning", "afternoon", "evening", "dopahar", "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday", "sunday",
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


@lru_cache(maxsize=8192)
def respell(token: str) -> str:
    if token in _TABLE:
        return _TABLE[token]
    if token.isascii() and token.isalpha() and len(token) >= 6 and token not in _KNOWN:
        for word in _LONG:
            # A weekday keeps its "-day" ending: Sundar and Mondal are names.
            if word.endswith("day") and not {"d", "y"} <= set(token[-3:]):
                continue
            if token[0] == word[0] and _slips(token, word, 2 if len(word) >= 8 else 1):
                return word
    return token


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
