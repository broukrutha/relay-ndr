"""Spelling variants, folded to one form before any word list is consulted.

People type "tmrw", "nhi", "msg", "dont". `respell` maps each variant to the
spelling used in the word lists, so a list holds every word once. The words
that decide a day or a slot are found in three more ways:

- shortened: "aftrnn", "wdnsdy", "syntrm" keep every consonant in order;
- mistyped: "tomorow", "wensday", "evning" are one or two slips away;
- spelled by ear: "saayanthram", "madyaanam" sound like the listed word.

The words that say what a customer wants ("delivery", "cancel", "address") are
found when they are shortened or mistyped too, unless the word as typed is on
any list, in any language.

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
    "aren't": "arent",
    "where": "whr wher",
    "what's": "whats wats whts",
    "where's": "wheres whrs",
    "who's": "whos whoz",
    "what": "wht wat wt",
    "when": "whn wen",
    "why": "wy whyy",
    "will": "wil wll",
    "want": "wnt wantt",
    "how": "hw",
    "order": "ordr oder odr ordar aarder",
    "please": "pls plz plzz plss pleasee plse plese pl",
    "you": "u",
    "your": "ur",
    "are": "r",
    "call": "cal caal",
    "message": "msg mesage messege massage mssg mesg messg",
    "messages": "msgs mesages messeges massages mssgs",
    "whatsapp": "watsapp whatsap wtsapp",
    "already": "alrdy alredy alrady allready alrdi aldready olredy",
    "friend": "frnd frend freind frnds frds",
    "house": "hous hosue",
    "nobody": "nobdy nobudy",
    "asking": "askng askin",
    "again": "agn agian agen",
    "tomorrow": "tmrw tmr tmrrw tmro tmoro 2mrow 2morow tommorow tmw tmrow tomo tomrw tomrow tomm tmrrow 2moro 2mrw 2morrow 2mro tom tomorrows",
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
    "much": "mch muc muchh",
    "have": "hve hav haev",
    "home": "hom hoem hme",
    "cash": "csh cassh",
    "next": "nxt nex nect",
    "this": "ths thiss",
    "that": "tht thatt",
    "price": "pric prize",
    "card": "crad",
    "phone": "phon fone phne",
    "wrong": "wrng rong worng wrog wrg",
    "called": "caled cald calld",
    "coming": "cmng comming cming comin",
    "human": "humn humen",
    "asap": "asp assap",
    "urgent": "urgnt urjent urgant argent arjent",
    "fast": "fsat fst fasst",
    "soon": "soonn sooon",
    "money": "mony",
    "stop": "stp sotp stpo",
    "which": "wich whch whih",
    "come": "cum cme",
    "give": "giv gve",
    "send": "snd sned",
    "locked": "lockd",
    "there": "ther",
    "messaging": "msging msgng mesaging messeging",
    "messaged": "msged mesaged",
    "unsubscribe": "unsubscrbe unsubscrib unsubcribe unsuscribe unsubscibe",
    # Hinglish
    "nahi": "nahin nai nhi nahii nehi nhin nahee nahiin",
    "mat": "mt matt",
    "kal": "kl kaal kall",
    "jaldi": "jldi jaldii jaldee jldii",
    "aaj": "aj aaaj aajj",
    "parso": "parson parsoon parsooon parsoo parsu prso prsu",
    "kab": "kb kbb",
    "raha": "rha rhaa",
    "rahi": "rhi",
    "rahe": "rhe",
    "naha": "nha",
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
    "maalai": "malai maalaila malaila saayangalam sayangalam saayangaalam sayangaalam saayankalam sayankalam saayankaalam sayankaalam sayantharam saayandharam saayandram sayandram",
    "mathiyam": "madhiyam mathiyanam madhiyaanam mathiyaanam mathyanam",
    "vendam": "venam vendaam venaam",
    "illa": "illai ille illainga",
    "pannatheenga": "pannadheenga pannadinga pannathinga pannadhinga pannathenga pannaatheenga pannaadheenga",
    "anuppatheenga": "anuppadheenga anupadheenga anupatheenga anuppathinga anupathinga anuppadhinga anuppaadheenga anupadhinga anupaadhinga anupaadheenga anupaatheenga",
    "varatheenga": "varadheenga varathinga varadhinga varaadheenga varaatheenga",
    "போன்": "ஃபோன் பஃோன்",
    # Other languages in Roman letters
    "kavali": "kaavali kaavaali kavaali kawali kavalli",
    "chahida": "chaida chahda chahidaa",
    "chahidi": "chaidi chahdi chahidii",
    "darkar": "dorkar darakar darkaar",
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
# English words as people say them inside every Indian language, in the letters
# speech recognition (and many customers) write them with: "టుమారో మార్నింగ్", "யெஸ்".
_ENGLISH_IN_SCRIPT: dict[str, str] = {
    "yes": "यस येस यैस யெஸ் யஸ் యెస్ యస్ ಯೆಸ್ ಯಸ್ യെസ് യസ് ইয়েস ইয়েছ ইয়াছ યસ યેસ ਯੈੱਸ ਯੈਸ ਯੱਸ ਯੇਸ ୟେସ୍ ଇୟେସ୍ یس ییس",
    "ok": "ओके ஓகே ஓக்கே ఓకే ఓకె ಓಕೆ ಓಕೇ ഓക്കേ ഓകെ ഓക്കെ ഓകേ ওকে ઓકે ਓਕੇ ଓକେ اوکے",
    "today": "टुडे டுடே டுடேய் టుడే టుడె ಟುಡೇ ಟುಡೆ ടുഡേ ടുഡെ টুডে ટુડે ਟੁਡੇ ଟୁଡେ ٹوڈے",
    "tomorrow": "टुमारो टुमॉरो टुमोरो டுமாரோ டுமாரோவ் டுமாரொ టుమారో టుమారొ టుమోరో ಟುಮಾರೋ ಟುಮಾರೊ ಟುಮೊರೊ ടുമാറോ ടുമോറോ ടുമാരോ "
    "টুমরো টুমোরো টুমারো ટુમોરો ટુમારો ਟੁਮਾਰੋ ਟੂਮੋਰੋ ਟੁਮੋਰੋ ଟୁମୋରୋ ଟୁମାରୋ ٹومارو ٹمارو ٹومورو",
    "morning": "मॉर्निंग मोर्निंग मार्निंग மார்னிங் மோர்னிங் మార్నింగ్ మోర్నింగ్ ಮಾರ್ನಿಂಗ್ ಮೋರ್ನಿಂಗ್ മോണിംഗ് മോണിങ് മോർണിംഗ് മോർണിങ് মর্নিং মর্ণিং "
    "મોર્નિંગ મૉર્નિંગ ਮੌਰਨਿੰਗ ਮਾਰਨਿੰਗ ਮੋਰਨਿੰਗ ମର୍ଣ୍ଣିଂ ମର୍ନିଂ ମୋର୍ନିଂ مارننگ",
    "afternoon": "आफ्टरनून आफ़्टरनून आफ्टर्नून ஆஃப்டர்நூன் ஆப்டர்நூன் அஃப்டர்நூன் ఆఫ్టర్నూన్ ఆఫ్టర్‌నూన్ ಆಫ್ಟರ್ನೂನ್ ಆಫ್ಟರ್‌ನೂನ್ ആഫ്റ്റർനൂൺ ആഫ്റ്റർനൂൻ "
    "আফটারনুন আফটারনূন આફ્ટરનૂન આફ્ટરનુન ਆਫਟਰਨੂਨ ਆਫ਼ਟਰਨੂਨ ଆଫ୍ଟରନୁନ୍ ଆଫଟରନୁନ آفٹرنون",
    "evening": "ईवनिंग इवनिंग इव्हनिंग इव्हिनिंग ईव्हिनिंग ஈவினிங் ஈவ்னிங் ఈవినింగ్ ఈవ్నింగ్ ಈವ್ನಿಂಗ್ ಈವಿನಿಂಗ್ ಈವನಿಂಗ್ ഈവനിംഗ് ഈവനിങ് ഈവ്നിംഗ് "
    "ইভনিং ইভিনিং ઇવનિંગ ઈવનિંગ ਈਵਨਿੰਗ ਇਵਨਿੰਗ ଇଭିନିଂ ଇଭନିଂ ଇଭେନିଂ ایوننگ",
    "monday": "मंडे मन्डे மண்டே மன்டே మండే ಮಂಡೇ ಮಂಡೆ മൺഡേ മണ്ടേ মানডে મન્ડે મંડે ਮੰਡੇ ମଣ୍ଡେ ମନଡେ منڈے",
    "tuesday": "ट्यूसडे ट्यूज़डे ट्यूजडे டியூஸ்டே ட்யூஸ்டே ట్యూస్డే ట్యూస్‌డే ಟ್ಯೂಸ್ಡೇ ಟ್ಯೂಸ್‌ಡೇ ട്യൂസ്ഡേ টিউসডে টুইসডে ટ્યુઝડે ટ્યૂસડે ਟਿਊਸਡੇ ଟୁଇସଡେ ٹیوزڈے",
    "wednesday": "वेडनेसडे वेन्सडे वेडनसडे வெட்னஸ்டே வெனஸ்டே వెడ్నెస్‌డే వెడ్నస్డే వెన్స్‌డే ವೆಡ್ನೆಸ್‌ಡೇ ವೆನ್ಸ್‌ಡೇ വെനസ്ഡേ വെഡ്നസ്ഡേ ওয়েডনেসডে વેડનસડે વેન્સડે ਵੈੱਡਨੈੱਸਡੇ ਵੈਡਨਸਡੇ ୱେଡନେସଡେ وینزڈے",
    "thursday": "थर्सडे थर्स्डे தர்ஸ்டே థర్స్‌డే థర్స్డే ಥರ್ಸ್‌ಡೇ ಥರ್ಸ್ಡೇ തേഴ്സ്ഡേ থার্সডে થર્સડે ਥਰਸਡੇ ଥର୍ସଡେ تھرسڈے",
    "friday": "फ्राइडे फ्रायडे ஃப்ரைடே ப்ரைடே ஃபிரைடே ఫ్రైడే ಫ್ರೈಡೇ ಫ್ರೈಡೆ ഫ്രൈഡേ ഫ്രൈഡെ ফ্রাইডে ફ્રાઇડે ફ્રાઈડે ਫਰਾਈਡੇ ਫ੍ਰਾਈਡੇ ଫ୍ରାଇଡେ فرائیڈے",
    "saturday": "सैटरडे सॅटर्डे सैटर्डे சாட்டர்டே சாட்டர்டேய் சட்டர்டே సాటర్‌డే సాటర్డే శాటర్‌డే శాటర్డే ಸಾಟರ್‌ಡೇ ಸ್ಯಾಟರ್ಡೇ ಸ್ಯಾಟರ್‌ಡೇ സാറ്റർഡേ സാറ്റർഡെ স্যাটারডে સેટરડે સેટર્ડે ਸੈਟਰਡੇ ସାଟରଡେ سیٹرڈے",
    "sunday": "संडे सन्डे சண்டே சன்டே సండే ಸಂಡೇ ಸಂಡೆ സൺഡേ সানডে સન્ડે સંડે ਸੰਡੇ ସଣ୍ଡେ سنڈے",
}
# Typing slips are forgiven only in long words that decide a date or slot.
_LONG = (
    "tomorrow", "morning", "afternoon", "evening", "dopahar", "monday", "tuesday", "wednesday", "thursday",
    "friday", "saturday", "sunday",
)

# The words that say what the customer wants. Forgiven in the same way, but only
# when the word as typed is no word of its own ("older", "changa").
_MEANT = tuple(
    "delivery delivered deliver delivering order ordered cancel cancelled cancellation return returned refund parcel package product address "
    "change payment online prepaid courier number person agent support customer connect manager receive received reschedule please".split()
)
# And why they missed it or what they ask about. One slip only: many real words are near these.
_TOLD = tuple(
    "office discount switched sleeping meeting hospital travelling neighbour security available station function postpone exchange replace "
    "damaged broken colour quantity instead".split()
)
_NO_MISTAKE = frozenset(
    "tracy pearson parson chang changs changa changi cancer orden ondine argent odder parsley agenda manage manages manger produce predict retired "
    "retarded retained retried retune relieved reserved revived recited recessed conclude concluded concealed customs custom customary sport supports "
    "connects pleas pleases pleased courtier insisted stain slipping broker sweeping melting satin descent slapping dismount stitched instituted "
    "snitched quantify".split()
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


_VENAM = re.compile(r"\bvenam\b", re.I)
_MALAYALAM = re.compile(r"\b(?:enik|enikk|enikku|enikke|njan|njangalkk|njangalkku|ente)\b", re.I)


def settle_venam(text: str, language: str | None = None) -> str:
    """"venam" refuses in Tamil and asks for something in Malayalam. In a
    Malayalam message it is written "venum", which both languages read as "want"."""
    return _VENAM.sub("venum", text) if language == "ml" or _MALAYALAM.search(text) else text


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
    return next((word for word in _ROMAN_SLOTS if _shortened(token, word)), None) or _meant(token) or token


def _meant(token: str) -> str | None:
    """"delivey" is "delivery". Nothing here is a yes, a no or a STOP, so a slip never becomes one."""
    from relay.conversation.ordinary import ALSO_NAMES, ordinary

    if token in _NO_MISTAKE or token in ALSO_NAMES or ordinary(token):
        return None
    near = [word for word in _MEANT if token[0] == word[0] and len(token) >= 5 and _slips(token, word, 2 if len(word) >= 8 else 1)]
    near += [word for word in _TOLD if token[0] == word[0] and len(token) >= 5 and _slips(token, word, 1)]
    near.sort(key=lambda word: (not _slips(token, word, 1), abs(len(word) - len(token))))
    return next(iter(near), None) or next((word for word in (*_MEANT, *_TOLD) if _shortened(token, word)), None)


def _build() -> tuple[dict[str, str], frozenset[str]]:
    from relay.conversation.scripts import fold

    table: dict[str, str] = {}
    for words in (_VARIANTS, _ENGLISH_IN_SCRIPT):
        for word, variants in words.items():
            for variant in variants.split():
                table[fold(variant)] = fold(word)
    # English words one slip away from a day or slot word.
    known = frozenset({*map(fold, _VARIANTS), "moving", "mourning", "sundry", "someday"})
    return table, known


_TABLE, _KNOWN = _build()
