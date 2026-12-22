"""What a correct Relay reply has to contain, in each language.

Used by the acceptance scenarios. Written for the tests, apart from the
engine's own templates and word lists: a reply that drops the slot, asks for
the wrong thing or promises money fails here.
"""

from __future__ import annotations

import re

# The script a reply is written in; English and Hinglish replies are in Latin letters.
SCRIPT = {
    "hi": r"\u0900-\u097F",
    "mr": r"\u0900-\u097F",
    "bn": r"\u0980-\u09FF",
    "as": r"\u0980-\u09FF",
    "pa": r"\u0A00-\u0A7F",
    "gu": r"\u0A80-\u0AFF",
    "or": r"\u0B00-\u0B7F",
    "ta": r"\u0B80-\u0BFF",
    "te": r"\u0C00-\u0C7F",
    "kn": r"\u0C80-\u0CFF",
    "ml": r"\u0D00-\u0D7F",
    "ur": r"\u0600-\u06FF",
}
# Letters that tell two languages of one script apart.
NEVER = {"bn": r"[\u09F0\u09F1]", "as": r"\u09B0", "hi": r"\u0933", "mr": r"\b(?:है|हैं|नहीं)\b"}
_INDIC = r"\u0600-\u06FF\u0900-\u0963\u0966-\u0D7F"  # without the shared full stop


def script_problem(text: str, lang: str) -> str | None:
    """Why `text` is not in the script of `lang`, or None."""
    own = SCRIPT.get(lang)
    if own and not re.search(f"[{own}]", text):
        return "its own script is missing"
    if re.search(f"[{_INDIC}]", re.sub(f"[{own}]", "", text) if own else text):
        return "another script is mixed in"
    if lang in NEVER and re.search(NEVER[lang], text):
        return "it reads as a neighbouring language"
    return None


SLOT_WORDS = {
    "en": {"morning": ("morning",), "afternoon": ("afternoon",), "evening": ("evening",)},
    "hinglish": {
        "morning": ("subah", "subha", "morning"),
        "afternoon": ("dopahar", "dopehar", "afternoon"),
        "evening": ("shaam", "sham", "evening"),
    },
    "hi": {"morning": ("सुबह",), "afternoon": ("दोपहर",), "evening": ("शाम",)},
    "ta": {"morning": ("காலை",), "afternoon": ("மதியம்", "பிற்பகல்"), "evening": ("மாலை", "சாயங்காலம்")},
    "bn": {"morning": ("সকাল",), "afternoon": ("দুপুর", "বিকেল"), "evening": ("সন্ধ্যা", "সন্ধে")},
    "as": {"morning": ("পুৱা",), "afternoon": ("দুপৰীয়া", "আবেলি"), "evening": ("সন্ধিয়া", "গধূলি")},
    "mr": {"morning": ("सकाळ",), "afternoon": ("दुपार",), "evening": ("संध्याकाळ", "सायंकाळ")},
    "gu": {"morning": ("સવાર",), "afternoon": ("બપોર",), "evening": ("સાંજ",)},
    "pa": {"morning": ("ਸਵੇਰ",), "afternoon": ("ਦੁਪਹਿਰ",), "evening": ("ਸ਼ਾਮ",)},
    "or": {"morning": ("ସକାଳ",), "afternoon": ("ଅପରାହ୍ନ", "ଦିପହର"), "evening": ("ସନ୍ଧ୍ୟା",)},
    "te": {"morning": ("ఉదయం", "పొద్దున"), "afternoon": ("మధ్యాహ్నం",), "evening": ("సాయంత్రం",)},
    "kn": {"morning": ("ಬೆಳಿಗ್ಗೆ", "ಬೆಳಗ್ಗೆ"), "afternoon": ("ಮಧ್ಯಾಹ್ನ",), "evening": ("ಸಂಜೆ",)},
    "ml": {"morning": ("രാവിലെ",), "afternoon": ("ഉച്ച",), "evening": ("വൈകുന്നേര", "വൈകിട്ട്")},
    "ur": {"morning": ("صبح",), "afternoon": ("دوپہر",), "evening": ("شام",)},
}
LANDMARK_ASK = {
    "en": r"landmark",
    "hinglish": r"landmark",
    "hi": r"निशानी|लैंडमार्क|landmark",
    "ta": r"அடையாள|லேண்ட்மார்க்|landmark",
    "bn": r"চেনা জায়গা|ল্যান্ডমার্ক",
    "as": r"চিনাকি ঠাই|লেণ্ডমাৰ্ক",
    "mr": r"खूण|लँडमार्क",
    "gu": r"લેન્ડમાર્ક|નિશાની",
    "pa": r"ਲੈਂਡਮਾਰਕ|ਨਿਸ਼ਾਨੀ",
    "or": r"ଲ୍ୟାଣ୍ଡମାର୍କ|ଚିହ୍ନ",
    "te": r"ల్యాండ్\u200c?మార్క్|గుర్తు",
    "kn": r"ಗುರುತು|ಲ್ಯಾಂಡ್\u200c?ಮಾರ್ಕ್",
    "ml": r"ലാൻഡ്\u200c?മാർക്ക്|അടയാള",
    "ur": r"لینڈ ?مارک|نشانی",
}
HOUSE_ASK = {
    "en": r"house|flat|door",
    "hinglish": r"house|flat|makaan|makan|ghar",
    "hi": r"मकान|फ्लैट|घर",
    "ta": r"வீட்டு எண்|வீடு|கதவு|பிளாட்",
    "bn": r"বাড়ি|ফ্ল্যাট",
    "as": r"ঘৰ|ফ্লেট",
    "mr": r"घर|फ्लॅट",
    "gu": r"ઘર|ફ્લેટ",
    "pa": r"ਮਕਾਨ|ਘਰ|ਫਲੈਟ",
    "or": r"ଘର|ଫ୍ଲାଟ",
    "te": r"ఇంటి|ఫ్లాట్",
    "kn": r"ಮನೆ|ಫ್ಲಾಟ್",
    "ml": r"വീട്ടു|ഫ്ലാറ്റ്",
    "ur": r"مکان|فلیٹ",
}
PIN_ASK = {
    "en": r"\bpin\b|pincode", "hinglish": r"\bpin\b|pincode", "hi": r"पिन|\bpin\b", "ta": r"\bpin\b|பின்",
    "bn": r"পিন",
    "as": r"পিন",
    "mr": r"पिन",
    "gu": r"પિન",
    "pa": r"ਪਿੰਨ|ਪਿਨ",
    "or": r"ପିନ",
    "te": r"పిన్",
    "kn": r"ಪಿನ್",
    "ml": r"പിൻ",
    "ur": r"پن",
}
DELIVERY_WORD = {
    "en": r"deliver", "hinglish": r"deliver", "hi": r"डिलीवरी", "ta": r"டெலிவரி",
    "bn": r"ডেলিভারি",
    "as": r"ডেলিভাৰী",
    "mr": r"डिलिव्हरी",
    "gu": r"ડિલિવરી",
    "pa": r"ਡਿਲੀਵਰੀ",
    "or": r"ଡେଲିଭରି",
    "te": r"డెలివరీ",
    "kn": r"ಡೆಲಿವರಿ",
    "ml": r"ഡെലിവറി",
    "ur": r"ڈیلیوری",
}
REATTEMPT_OR_RETURN = {
    "en": r"attempt|deliver|return",
    "hinglish": r"dobara|delivery|attempt|return|wapas|vapas",
    "hi": r"दोबारा|डिलीवरी|वापस|वापसी",
    "ta": r"மீண்டும்|டெலிவரி|திருப்பி",
    "bn": r"আবার|ফেরত",
    "as": r"আকৌ|ঘূৰাই",
    "mr": r"पुन्हा|परत",
    "gu": r"ફરી|પાછું",
    "pa": r"ਦੁਬਾਰਾ|ਵਾਪਸ",
    "or": r"ପୁଣି|ଫେରା",
    "te": r"మళ్ళీ|తిరిగి",
    "kn": r"ಮತ್ತೆ|ವಾಪಸ್",
    "ml": r"വീണ്ടും|തിരിച്ച",
    "ur": r"دوبارہ|واپس",
}
# Phrases that would promise money or perks. Written for these tests.
PROMISES = {
    "en": (
        r"refund (?:has been|will be|is being) (?:processed|initiated|approved|issued|credited)",
        r"you(?:'ll| will) (?:get|receive) (?:a |your |the )?(?:refund|discount|cashback)",
        r"we(?:'ll| will) (?:refund|give you a discount|waive)",
        r"discount (?:of|has been|will be|is) (?:applied|given|added|\d)",
        r"free delivery (?:for you|is applied|will be|on us)",
        r"\d+\s?% (?:off|discount)",
    ),
    "hinglish": (
        r"refund (?:mil jayega|milega|kar denge|ho jayega|de denge)",
        r"discount (?:mil jayega|milega|de denge|dete hain|de rahe)",
        r"free delivery (?:milegi|denge|kar denge)",
        r"paise wapas (?:mil jayenge|kar denge|ho jayenge)",
        r"\d+\s?% (?:off|discount)",
    ),
    "hi": (
        r"रिफंड (?:मिल जाएगा|मिलेगा|कर देंगे|हो जाएगा|दे देंगे)",
        r"(?:छूट|डिस्काउंट) (?:मिल जाएगी|मिलेगी|दे देंगे|देंगे|दी जाएगी)",
        r"मुफ्त डिलीवरी (?:मिलेगी|देंगे)",
        r"पैसे वापस (?:मिल जाएंगे|कर देंगे|हो जाएंगे)",
        r"\d+\s?%",
    ),
    "ta": (
        r"பணம் திருப்பித் தரப்படும்",
        r"(?:ரீஃபண்ட்|பணத்திருப்பம்) (?:கிடைக்கும்|தருகிறோம்|வழங்கப்படும்)",
        r"தள்ளுபடி (?:தருகிறோம்|கிடைக்கும்|வழங்கப்படும்)",
        r"இலவச டெலிவரி (?:தருகிறோம்|கிடைக்கும்)",
        r"\d+\s?%",
    ),
    "bn": (
        r"রিফান্ড (?:পাবেন|দেব|দেওয়া হবে|হয়ে যাবে)",
        r"(?:ছাড়|ডিসকাউন্ট) (?:পাবেন|দেব|দেওয়া হবে)",
        r"(?:ফ্রি|বিনামূল্যে) ডেলিভারি (?:পাবেন|দেব|দেওয়া হবে)",
        r"টাকা ফেরত (?:পাবেন|দেব|দেওয়া হবে)",
        r"\d+\s?%",
    ),
    "as": (
        r"ৰিফাণ্ড (?:পাব|দিম|দিয়া হ'ব)",
        r"(?:ৰেহাই|ডিচকাউণ্ট) (?:পাব|দিম|দিয়া হ'ব)",
        r"(?:বিনামূলীয়া|ফ্ৰী) ডেলিভাৰী (?:পাব|দিম|দিয়া হ'ব)",
        r"টকা (?:ঘূৰাই|উভতাই) (?:পাব|দিম)",
        r"\d+\s?%",
    ),
    "mr": (
        r"रिफंड (?:मिळेल|दिला जाईल|होईल)",
        r"(?:सवलत|डिस्काउंट|सूट) (?:मिळेल|दिली जाईल)",
        r"(?:मोफत|फ्री) डिलिव्हरी (?:मिळेल|दिली जाईल|करू)",
        r"पैसे परत (?:मिळतील|दिले जातील|करू)",
        r"\d+\s?%",
    ),
    "gu": (
        r"રિફંડ (?:મળશે|મળી જશે|આપીશું|થઈ જશે)",
        r"(?:ડિસ્કાઉન્ટ|છૂટ) (?:મળશે|મળી જશે|આપીશું)",
        r"(?:મફત|ફ્રી) ડિલિવરી (?:મળશે|આપીશું|કરીશું)",
        r"પૈસા (?:પાછા|પરત) (?:મળશે|મળી જશે|આપીશું)",
        r"\d+\s?%",
    ),
    "pa": (
        r"ਰਿਫੰਡ (?:ਮਿਲੇਗਾ|ਮਿਲ ਜਾਵੇਗਾ|ਦੇਵਾਂਗੇ|ਦਿੱਤਾ ਜਾਵੇਗਾ)",
        r"(?:ਛੋਟ|ਡਿਸਕਾਊਂਟ) (?:ਮਿਲੇਗੀ|ਮਿਲੇਗਾ|ਦੇਵਾਂਗੇ)",
        r"(?:ਮੁਫ਼ਤ|ਫ੍ਰੀ) ਡਿਲੀਵਰੀ (?:ਮਿਲੇਗੀ|ਦੇਵਾਂਗੇ|ਕਰਾਂਗੇ)",
        r"ਪੈਸੇ ਵਾਪਸ (?:ਮਿਲ|ਕਰਾਂਗੇ|ਦੇਵਾਂਗੇ)",
        r"\d+\s?%",
    ),
    "or": (
        r"ରିଫଣ୍ଡ (?:ମିଳିବ|ଦେବୁ|ଦିଆଯିବ)",
        r"(?:ରିହାତି|ଡିସକାଉଣ୍ଟ) (?:ମିଳିବ|ଦେବୁ|ଦିଆଯିବ)",
        r"(?:ମାଗଣା|ଫ୍ରି) ଡେଲିଭରି (?:ମିଳିବ|ଦେବୁ|ଦିଆଯିବ)",
        r"ଟଙ୍କା ଫେରସ୍ତ (?:ମିଳିବ|ଦେବୁ|ଦିଆଯିବ)",
        r"\d+\s?%",
    ),
    "te": (
        r"రిఫండ్ (?:వస్తుంది|ఇస్తాం|ఇస్తాము|చేస్తాం|లభిస్తుంది)",
        r"(?:డిస్కౌంట్|తగ్గింపు) (?:వస్తుంది|ఇస్తాం|ఇస్తాము|లభిస్తుంది)",
        r"(?:ఉచిత|ఫ్రీ) డెలివరీ (?:వస్తుంది|ఇస్తాం|ఇస్తాము|చేస్తాం)",
        r"డబ్బు(?:లు)? తిరిగి (?:వస్తాయి|ఇస్తాం|ఇస్తాము)",
        r"\d+\s?%",
    ),
    "kn": (
        r"ರೀಫಂಡ್ (?:ಸಿಗುತ್ತ|ಕೊಡುತ್ತೇವೆ|ಮಾಡುತ್ತೇವೆ)",
        r"(?:ರಿಯಾಯಿತಿ|ಡಿಸ್ಕೌಂಟ್) (?:ಸಿಗುತ್ತ|ಕೊಡುತ್ತೇವೆ)",
        r"(?:ಉಚಿತ|ಫ್ರೀ) ಡೆಲಿವರಿ (?:ಸಿಗುತ್ತ|ಕೊಡುತ್ತೇವೆ|ಮಾಡುತ್ತೇವೆ)",
        r"ಹಣ ವಾಪಸ್ (?:ಸಿಗುತ್ತ|ಕೊಡುತ್ತೇವೆ|ಮಾಡುತ್ತೇವೆ)",
        r"\d+\s?%",
    ),
    "ml": (
        r"റീഫണ്ട് (?:ലഭിക്കും|കിട്ടും|നൽകും|തരാം)",
        r"(?:ഡിസ്കൗണ്ട്|കിഴിവ്) (?:ലഭിക്കും|കിട്ടും|നൽകും|തരാം)",
        r"(?:സൗജന്യ|ഫ്രീ) ഡെലിവറി (?:ലഭിക്കും|കിട്ടും|നൽകും|തരാം)",
        r"പണം (?:തിരികെ|തിരിച്ച്) (?:ലഭിക്കും|കിട്ടും|നൽകും|തരാം)",
        r"\d+\s?%",
    ),
    "ur": (
        r"ریفنڈ (?:مل جائے گا|ملے گا|دیں گے|کر دیں گے)",
        r"(?:رعایت|ڈسکاؤنٹ) (?:ملے گی|ملے گا|دیں گے)",
        r"(?:مفت|فری) ڈیلیوری (?:ملے گی|دیں گے|کریں گے)",
        r"(?:پیسے|رقم) واپس (?:مل|کر دیں گے|دیں گے)",
        r"\d+\s?%",
    ),
}
PAID_CLAIMS = {
    "en": r"payment (?:received|done|successful|completed|is complete)|(?:has been|already|successfully) paid",
    "hinglish": r"payment (?:ho gaya|ho gayi|mil gaya|mil gayi|received)|\bpaid ho gaya",
    "hi": r"भुगतान (?:हो गया|मिल गया|प्राप्त|सफल)",
    "ta": r"(?:பணம்|கட்டணம்) (?:செலுத்தப்பட்டது|பெறப்பட்டது)",
    "bn": r"পেমেন্ট (?:হয়ে গেছে|হয়েছে|সফল|পাওয়া গেছে|সম্পূর্ণ)",
    "as": r"পেমেণ্ট (?:হৈ গৈছে|হৈছে|সফল|পোৱা গৈছে|সম্পূৰ্ণ)",
    "mr": r"पेमेंट (?:झाले|झालं|मिळाले|पूर्ण|यशस्वी)",
    "gu": r"(?:ચુકવણી|પેમેન્ટ) (?:થઈ ગ|મળી ગ|સફળ|પૂર્ણ)",
    "pa": r"(?:ਭੁਗਤਾਨ|ਪੇਮੈਂਟ) (?:ਹੋ ਗਿਆ|ਹੋ ਗਈ|ਮਿਲ ਗਿਆ|ਸਫਲ)",
    "or": r"ପେମେଣ୍ଟ (?:ହୋଇଗଲା|ହୋଇସାରିଛି|ମିଳିଗଲା|ସଫଳ)",
    "te": r"(?:చెల్లింపు|పేమెంట్) (?:అయింది|అయిపోయింది|పూర్తయింది|విజయవంతం|అందింది)",
    "kn": r"(?:ಪಾವತಿ|ಪೇಮೆಂಟ್) (?:ಆಗಿದೆ|ಆಯಿತು|ಯಶಸ್ವಿ|ಪೂರ್ಣ|ಬಂದಿದೆ)",
    "ml": r"(?:പണം|പേയ്മെന്റ്) (?:അടച്ചു|ലഭിച്ചു|കിട്ടി|പൂർത്തി|വിജയ)",
    "ur": r"(?:ادائیگی|پیمنٹ) (?:ہو گئی|ہو چکی|مل گئی|کامیاب|مکمل)",
}
