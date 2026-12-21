"""Word lists for the deterministic language layer.

Latin-script and Devanagari entries match whole tokens. Tamil entries match
token prefixes, because Tamil attaches case suffixes (நாளைக்கு, காலையில்).
"""

from __future__ import annotations

HINGLISH_MARKERS = {
    "haan", "han", "haa", "haanji", "hanji", "nahi", "nahin", "nai", "kal", "aaj", "aj", "parso", "parson",
    "parsoon", "subah", "subha", "subeh", "sube", "savere", "shaam", "sham", "dopahar", "dopehar", "dupahar",
    "dopaher", "karo", "kardo", "kar", "dena", "dijiye", "chahiye", "hai", "hain", "theek", "thik", "accha",
    "acha", "achha", "ji", "bhai", "bhaiya", "mat", "mujhe", "mera", "meri", "ghar", "baje", "bje", "wala",
    "wali", "abhi", "kab", "kya", "bilkul", "sahi", "tak", "raat", "somvar", "somwar", "mangalvar",
    "mangalwar", "budhvar", "budhwar", "guruvar", "guruwar", "shukravar", "shukrawar", "shanivar",
    "shaniwar", "ravivar", "raviwar", "itwar", "itvar", "agle", "hafte", "din", "baad", "bhejo", "chalega",
    "kijiye", "karna", "karein", "nhi", "tarikh", "ko", "mein", "ke", "ki", "ka", "paas", "aana",
    "aao", "aaiye", "chahte", "chahta", "chahti", "sakte", "sakta", "hoga", "hogi", "raha", "rahi", "rahe",
    "hum", "aap", "aapka", "hamara", "hamare", "wapas", "dobara", "bhi", "koi", "baat", "sirf", "phir",
}
ENGLISH_STRONG = {
    "tomorrow", "today", "morning", "afternoon", "evening", "please", "deliver", "delivery", "monday",
    "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "slot", "the", "can", "will",
    "want", "after", "day", "instead", "available", "home",
}

TODAY = {"today", "aaj", "aj", "आज"}
TODAY_TA = ("இன்று", "இன்னைக்கு", "இன்றைக்கு", "இண்ணைக்கு")
TOMORROW = {"tomorrow", "tmrw", "tmr", "tomorow", "tommorow", "tommorrow", "tomorroww", "kal", "kl", "कल"}
TOMORROW_TA = ("நாளை", "நாளைக்கு", "நாளக்கி", "நாளைக்கி")
DAY_AFTER_PHRASES = ("day after tomorrow", "day after tmrw", "day after")
DAY_AFTER = {"parso", "parson", "parsoon", "parsooon", "परसों", "परसो"}
DAY_AFTER_TA = ("நாளை மறுநாள்", "நாளமறுநாள்", "நாளை மறு நாள்")

WEEKDAYS: dict[str, int] = {}
for idx, names in enumerate(
    [
        ("monday", "mon", "somvar", "somwar", "सोमवार"),
        ("tuesday", "tue", "tues", "mangalvar", "mangalwar", "mangal", "मंगलवार"),
        ("wednesday", "wed", "budhvar", "budhwar", "budh", "बुधवार"),
        ("thursday", "thu", "thur", "thurs", "guruvar", "guruwar", "veervar", "brihaspativar", "गुरुवार", "बृहस्पतिवार", "वीरवार"),
        ("friday", "fri", "shukravar", "shukrawar", "shukra", "शुक्रवार"),
        ("saturday", "sat", "shanivar", "shaniwar", "shani", "शनिवार"),
        ("sunday", "sun", "ravivar", "raviwar", "itwar", "itvar", "etwar", "रविवार", "इतवार"),
    ]
):
    for name in names:
        WEEKDAYS[name] = idx
WEEKDAYS_TA = {
    "திங்கள": 0, "செவ்வாய": 1, "புதன": 2, "வியாழ": 3, "வெள்ளி": 4, "சனி": 5, "ஞாயிறு": 6, "ஞாயிற்று": 6,
}
NEXT_WORDS = {"next", "agle", "agla", "अगले", "अगला"}
NEXT_WEEK_PHRASES = ("next week", "agle hafte", "agle week", "agle hafta", "अगले हफ्ते", "अगले सप्ताह", "அடுத்த வாரம்")

MONTHS: dict[str, int] = {}
for idx, names in enumerate(
    [
        ("jan", "january", "जनवरी", "ஜனவரி"),
        ("feb", "february", "फरवरी", "फ़रवरी", "பிப்ரவரி"),
        ("mar", "march", "मार्च", "மார்ச்"),
        ("apr", "april", "अप्रैल", "ஏப்ரல்"),
        ("may", "मई", "மே"),
        ("jun", "june", "जून", "ஜூன்"),
        ("jul", "july", "जुलाई", "ஜூலை"),
        ("aug", "august", "अगस्त", "ஆகஸ்ட்"),
        ("sep", "sept", "september", "सितंबर", "सितम्बर", "செப்டம்பர்"),
        ("oct", "october", "अक्टूबर", "अक्तूबर", "அக்டோபர்"),
        ("nov", "november", "नवंबर", "नवम्बर", "நவம்பர்"),
        ("dec", "december", "दिसंबर", "दिसम्बर", "டிசம்பர்"),
    ],
    start=1,
):
    for name in names:
        MONTHS[name] = idx
DATE_DAY_WORDS = {"tarikh", "tareekh", "तारीख", "तारीख़", "தேதி"}
HI_NUMBER_WORDS = {"एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5}

SLOT_WORDS = {
    "morning": {"morning", "mrng", "morn", "subah", "subha", "subeh", "sube", "savere", "savera", "सुबह", "सवेरे"},
    "afternoon": {"afternoon", "noon", "dopahar", "dopehar", "dupahar", "dopaher", "dophar", "दोपहर"},
    "evening": {"evening", "eve", "evng", "shaam", "sham", "शाम"},
}
SLOT_TA = {"morning": ("காலை",), "afternoon": ("மதிய", "பகல்"), "evening": ("மாலை", "சாயங்கால")}
NIGHT = {"night", "raat", "रात", "midnight"}
NIGHT_TA = ("இரவு", "ராத்திரி")

YES = {
    "yes", "yess", "yeah", "yea", "yep", "yup", "ok", "okay", "okk", "okie", "k", "sure", "confirm", "confirmed",
    "correct", "right", "done", "fine", "perfect", "haan", "han", "haa", "ha", "haanji", "hanji", "ji", "jee",
    "thik", "theek", "sahi", "bilkul", "achha", "acha", "accha", "chalega", "हाँ", "हां", "हा", "जी", "ठीक",
    "सही", "बिल्कुल", "हाँजी", "हांजी", "ओके", "👍", "👌", "✅", "🙏",
}
YES_TA = ("ஆமா", "ஆம்", "சரி", "ஓகே", "உறுதி", "பண்ணுங்க")
YES_PHRASES = ("no problem", "koi baat nahi", "koi baat nahin", "kar do", "kardo", "book karo", "book kar do", "कर दो", "कर दीजिए")
NO = {
    "no", "nope", "not", "dont", "don't", "cancel", "wrong", "galat", "nahi", "nahin", "nai", "nhi", "mat",
    "नहीं", "नही", "मत", "गलत",
}
NO_TA = ("இல்லை", "இல்ல", "வேண்டாம்", "வேணாம்", "தவறு")
NO_STANDALONE = {"na", "nah", "ना", "n"}

STOP_PATTERNS_LATIN = (
    r"\bunsubscribe\b", r"\bopt[\s-]?out\b", r"\bband\s*(karo|kar\s*do|kijiye|kro)\b",
    r"\bbandh\s*(karo|kar\s*do|kijiye|kro)\b", r"\b(message|msg|messages|sms)\s*(mat|na)\s*(karo|bhejo|kro|bhejna)\b",
    r"\bmat\s*bhejo\b", r"\b(do\s*not|don'?t|dont)\s*(message|msg|text|contact)\b", r"\bno\s*more\s*messages\b",
)
STOP_PATTERNS_NATIVE = ("बंद करो", "बंद कीजिए", "बंद करें", "मैसेज मत", "संदेश मत", "मत भेजो", "मत भेजिए",
                        "நிறுத்து", "அனுப்ப வேண்டாம்", "மெசேஜ் வேண்டாம்")
# Transliterated "stop" words get the same landmark check as Latin "stop".
STOP_WORDS_NATIVE = ("स्टॉप", "स्टाप", "ஸ்டாப்")
STOP_NOT_PRECEDED_BY = ("bus", "metro", "tempo", "auto", "petrol", "school", "last",
                        "बस", "मेट्रो", "ऑटो", "पेट्रोल", "பஸ்", "மெட்ரோ", "ஆட்டோ")
