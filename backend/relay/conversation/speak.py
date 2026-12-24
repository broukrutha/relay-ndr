"""\"Speak Telugu", "Hindi mein bolo", "தமிழில் பேசுங்க": the language a customer asks for.

The chat changes its language by itself when the customer writes in another
one. This is for those who ask by name, often in the language they do not want.
"""

from __future__ import annotations

import re
from functools import lru_cache

from relay.conversation.vocabulary import Tokens, matcher

NAMES = {
    "en": [
        "english*", "inglish*", "angrezi*", "angreji*", "aangilam*", "aanglam*", "anglam*", "इंग्लिश*", "अंग्रेजी*", "अंग्रेज़ी*", "इंग्रजी*",
        "ஆங்கில*", "இங்கிலீஷ்*", "ఇంగ్లీష్*", "ఇంగ్లిష్*", "ఆంగ్ల*", "ಇಂಗ್ಲಿಷ್*", "ಇಂಗ್ಲೀಷ್*", "ആംഗലേയ*", "ഇംഗ്ലീഷ്*", "ഇംഗ്ലിഷ്*", "ইংরেজি*",
        "ইংলিশ*", "ইংৰাজী*", "অংগ্ৰেজী*", "અંગ્રેજી*", "ઇંગ્લિશ*", "ਅੰਗਰੇਜ਼ੀ*", "ਇੰਗਲਿਸ਼*", "ଇଂରାଜୀ*", "انگریزی", "انگلش",
    ],
    "hinglish": ["hinglish*"],
    "hi": ["hindi*", "हिंदी*", "हिन्दी*", "இந்தி*", "ஹிந்தி*", "హిందీ*", "ಹಿಂದಿ*", "ഹിന്ദി*", "হিন্দি*", "হিন্দী*", "હિન્દી*", "હિંદી*", "ਹਿੰਦੀ*", "ହିନ୍ଦୀ*", "ہندی"],
    "ta": ["tamil*", "tamizh*", "thamizh*", "thamil*", "தமிழ்*", "தமிழி*", "தமிழு*", "तमिल*", "తమిళ*", "ತಮಿಳ*", "തമിഴ്*", "തമിഴി*", "تمل"],
    "te": ["telugu*", "telgu*", "telegu*", "తెలుగు*", "तेलुगु*", "तेलुगू*", "தெலுங்கு*", "தெலுங்கி*", "ತೆಲುಗು*", "ತೆಲುಗಿ*", "തെലുങ്ക്*", "تیلگو"],
    "kn": ["kannada*", "ಕನ್ನಡ*", "कन्नड़*", "कन्नड*", "கன்னட*", "కన్నడ*", "കന്നഡ*"],
    "ml": ["malayalam*", "മലയാള*", "मलयालम*", "மலையாள*", "మలయాళ*", "ಮಲಯಾಳ*"],
    "mr": ["marathi*", "मराठी*", "मराठि*", "మరాఠీ*", "மராத்தி*", "ಮರಾಠಿ*", "મરાઠી*"],
    "gu": ["gujarati*", "gujrati*", "ગુજરાતી*", "गुजराती*"],
    "bn": ["bengali*", "bangla*", "বাংলা*", "বাংলায়", "बंगाली*", "बांग्ला*"],
    "pa": ["punjabi*", "panjabi*", "ਪੰਜਾਬੀ*", "पंजाबी*"],
    "or": ["odia*", "oriya*", "ଓଡ଼ିଆ*", "ଓଡିଆ*", "ओड़िया*", "उड़िया*"],
    "as": ["assamese*", "asamiya*", "axomiya*", "অসমীয়া*", "असमिया*"],
    "ur": ["urdu*", "اردو", "उर्दू*"],
}
# "in Telugu", "Telugu lo", "Hindi mein": the word beside the name
IN_IT = [
    "in", "into", "to", "me", "mein", "mai", "lo", "loo", "la", "le", "alli", "il", "madhe", "madhye", "ma", "maa", "te", "re", "ot", "vich", "only", "please",
    "language", "bhasha", "bhasa", "में", "मे", "मध्ये", "मधे", "లో", "ல", "ಅಲ್ಲಿ", "ல்", "માં", "এ", "তে", "ਵਿੱਚ", "ਵਿਚ", "ରେ", "ত", "میں",
    "भाषा*", "భాష*", "மொழி*", "ಭಾಷೆ*", "ഭാഷ*", "ભાષા*", "ভাষা*", "ਭਾਸ਼ਾ*", "ଭାଷା*", "زبان",
]
SPEAK = [
    "speak", "speaking", "talk", "talking", "reply", "answer", "write", "chat", "say", "tell", "explain", "message", "text", "type", "respond",
    "switch", "change", "know", "understand", "use", "continue",
    "bolo", "bol", "bolie", "boliye", "bolna", "baat", "bat", "batao", "bataiye", "bataye", "likho", "likhiye", "samjhao", "aati", "aata", "sakte",
    "cheppu*", "chepp*", "chepand*", "chepu*", "matlad*", "maatlad*", "telusa", "vacha", "vachha", "rayandi",
    "pesu*", "pesa*", "sollu*", "solla", "theriyuma", "ezhuthu*",
    "helu*", "heli", "matad*", "mathad*", "maatad*", "maathad*", "gotta",
    "parayu*", "parayoo", "para", "samsarik*", "ariyumo", "ariyamo",
    "bola", "sanga", "saanga", "bolta", "kaho", "vaat", "vat", "lakho", "bolun", "bolben", "kotha", "likhun", "dasso", "gal", "gall",
    "kuha*", "katha", "kowk", "koba", "kobo",
    "बोलो", "बोलिए", "बोलिये", "बोलना", "बात", "बताओ", "बताइए", "लिखो", "लिखिए", "समझाओ", "आती", "बोला", "सांगा", "बोलता",
    "చెప్ప*", "మాట్లాడ*", "రాయ*", "తెలుసా", "వచ్చా", "பேசு*", "பேச*", "சொல்லு*", "சொல்ல*", "எழுது*", "தெரியுமா",
    "ಹೇಳ*", "ಮಾತಾಡ*", "ಮಾತನಾಡ*", "ಗೊತ್ತಾ", "പറയ*", "പറയൂ*", "സംസാരി*", "അറിയാമോ", "બોલો", "કહો", "વાત", "લખો", "જણાવો",
    "বলুন", "বলো", "কথা", "লিখুন", "ਬੋਲੋ", "ਦੱਸੋ", "ਗੱਲ", "ਲਿਖੋ", "କୁହ*", "କଥା", "ଲେଖ*", "কওক", "ক'ব", "লিখক", "بولو", "بولیں", "بات", "بتائیں", "لکھیں",
]


@lru_cache(maxsize=1)
def _patterns() -> tuple[dict[str, re.Pattern[str]], re.Pattern[str], re.Pattern[str]]:
    return {code: matcher(words) for code, words in NAMES.items()}, matcher(IN_IT), matcher(SPEAK)


def wanted(tokens: Tokens, passing: set[int], refused: set[int]) -> str | None:
    """Code of the language asked for. `passing`: words that say nothing here
    (please, bhai); `refused`: every "not" ("I don't know Hindi")."""
    names, beside, verbs = _patterns()
    if not any(pattern.search(tokens.norm) for pattern in names.values()):
        return None
    named = {i: code for code, pattern in names.items() for i in tokens.covered(pattern)}
    small, speak = tokens.covered(beside) | passing, tokens.covered(verbs)
    found = set()
    for index, code in named.items():
        clause = _clause(tokens.words, index)
        if refused & set(clause):
            continue
        rest = [i for i in clause if i > index and i not in small]
        lead = [i for i in clause if i < index and i not in small]
        # The name ends its phrase, or a word for speaking follows: not "a Telugu book".
        ends = not rest or rest[0] in speak or rest[0] in named
        if ends and (not (rest or lead) or speak & set(rest) or speak & set(lead)):
            found.add(code)
    return found.pop() if len(found) == 1 else None


def _clause(words: list[str], index: int) -> range:
    start = end = index
    while start > 0 and words[start - 1] != ",":
        start -= 1
    while end < len(words) and words[end] != ",":
        end += 1
    return range(start, end)
