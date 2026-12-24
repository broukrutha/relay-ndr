""""I want my delivery" and "I don't want it", in all fourteen languages, are read
by rule. No model is asked, so no day and no time is made up."""

from datetime import date, datetime

import pytest

from relay.conversation import intents
from relay.conversation.nlu import parse
from relay.core.clock import IST

NOW = datetime(2026, 12, 24, 10, 30, tzinfo=IST)  # a Thursday
FRIDAY = date(2026, 12, 25)

WANTED = {
    "en": [
        "I want my delivery", "i need delivery", "I want delivery", "need my parcel", "I want the parcel",
        "please deliver it", "deliver my order", "i want my order delivered", "I need this delivery", "want delivery",
        "please send my parcel", "i still want it", "I want it", "delivery please", "I want redelivery",
        "redeliver please", "deliver again", "i want to receive it",
    ],
    "hinglish": [
        "mujhe delivery chahiye", "delivery chahiye", "mujhe parcel chahiye", "meri delivery chahiye",
        "delivery karwa do", "parcel bhej do", "mujhe apna order chahiye", "dobara bhej do", "mujhe chahiye",
        "delivery chaiye",
    ],
    "hi": [
        "मुझे डिलीवरी चाहिए", "डिलीवरी चाहिए", "मुझे मेरा पार्सल चाहिए", "पार्सल भेज दो", "मुझे चाहिए",
    ],
    "ta": [
        "எனக்கு டெலிவரி வேண்டும்", "டெலிவரி வேணும்", "பார்சல் வேண்டும்", "enaku delivery venum", "delivery venum",
        "enakku parcel venum", "parcel anupunga",
    ],
    "te": [
        "Naaku delivery Kavali", "naku delivery kavali", "delivery kavali", "నాకు డెలివరీ కావాలి",
        "నా పార్సిల్ కావాలి", "డెలివరీ కావాలి", "naa parcel kavali", "delivery cheyandi", "parcel pampandi",
        "naku kavali", "నాకు కావాలి", "naku order kaavali", "delivery kaavali", "నాకు డెలివరీ కావాలి అండి",
        "delivery kavalandi",
    ],
    "kn": [
        "nanage delivery beku", "delivery beku", "ನನಗೆ ಡೆಲಿವರಿ ಬೇಕು", "ಡೆಲಿವರಿ ಬೇಕು", "nanna parcel beku",
        "delivery madi", "nanage beku",
    ],
    "ml": [
        "enikku delivery venam", "delivery venam", "എനിക്ക് ഡെലിവറി വേണം", "ഡെലിവറി വേണം", "enikku parcel venam",
        "enikk delivery venam", "enikku venam", "delivery cheyyu",
    ],
    "mr": [
        "mala delivery havi", "delivery havi aahe", "delivery pahije", "मला डिलिव्हरी हवी आहे", "डिलिव्हरी पाहिजे",
        "mala parcel pahije", "मला पार्सल पाहिजे",
    ],
    "gu": [
        "mane delivery joie", "delivery joie che", "મને ડિલિવરી જોઈએ છે", "ડિલિવરી જોઈએ", "mane parcel joie che",
        "મારે પાર્સલ જોઈએ છે",
    ],
    "bn": [
        "amar delivery chai", "delivery chai", "আমার ডেলিভারি চাই", "ডেলিভারি চাই", "amar parcel chai",
        "ami delivery chai", "আমার পার্সেলটা লাগবে", "delivery lagbe",
    ],
    "pa": [
        "mainu delivery chahidi", "delivery chahidi hai", "ਮੈਨੂੰ ਡਿਲੀਵਰੀ ਚਾਹੀਦੀ ਹੈ", "ਡਿਲੀਵਰੀ ਚਾਹੀਦੀ",
        "mainu parcel chahida hai",
    ],
    "or": [
        "mote delivery darkar", "delivery darkar", "ମୋତେ ଡେଲିଭରି ଦରକାର", "ଡେଲିଭରି ଦରକାର", "mo parcel darkar",
    ],
    "as": [
        "mok delivery lage", "delivery lage", "মোক ডেলিভাৰী লাগে", "ডেলিভাৰী লাগে", "mor parcel lage",
    ],
    "ur": [
        "مجھے ڈیلیوری چاہیے", "ڈیلیوری چاہیے", "مجھے پارسل چاہیے",
    ],
}

REFUSED = {
    "en": [
        "I don't want the delivery", "i dont want delivery", "no delivery needed", "don't deliver it",
        "I don't need the parcel", "i don't want it",
    ],
    "hinglish": [
        "mujhe delivery nahi chahiye", "delivery nahi chahiye", "parcel nahi chahiye",
    ],
    "hi": [
        "मुझे डिलीवरी नहीं चाहिए", "पार्सल नहीं चाहिए",
    ],
    "ta": [
        "delivery vendam", "enaku delivery vendam", "enakku venam", "parcel venam", "delivery venaam",
        "எனக்கு டெலிவரி வேண்டாம்", "டெலிவரி வேணாம்",
    ],
    "te": [
        "delivery vaddu", "naku delivery vaddu", "నాకు డెలివరీ వద్దు", "parcel vaddu", "naku delivery akkarledu",
    ],
    "kn": [
        "delivery beda", "nanage delivery beda", "ನನಗೆ ಡೆಲಿವರಿ ಬೇಡ",
    ],
    "ml": [
        "delivery venda", "enikku delivery venda", "എനിക്ക് ഡെലിവറി വേണ്ട",
    ],
    "mr": [
        "delivery nako", "मला डिलिव्हरी नको",
    ],
    "gu": [
        "delivery nathi joiti", "ડિલિવરી નથી જોઈતી",
    ],
    "bn": [
        "delivery chai na", "delivery lagbe na", "ডেলিভারি চাই না",
    ],
    "pa": [
        "delivery nahi chahidi", "ਡਿਲੀਵਰੀ ਨਹੀਂ ਚਾਹੀਦੀ",
    ],
    "or": [
        "delivery darkar nahi", "ଡେଲିଭରି ଦରକାର ନାହିଁ",
    ],
    "as": [
        "delivery nalage", "ডেলিভাৰী নালাগে",
    ],
    "ur": [
        "ڈیلیوری نہیں چاہیے",
    ],
}


def pairs(said):
    return [(language, text) for language, texts in said.items() for text in texts]


@pytest.mark.parametrize(("language", "text"), pairs(WANTED))
def test_the_parcel_is_wanted(language, text):
    read = parse(text, NOW, language)
    assert intents.intent(read) == "recognised"
    assert not (read.no or read.has_fields or read.slot_any or read.day_any)


@pytest.mark.parametrize(("language", "text"), pairs(REFUSED))
def test_the_parcel_is_not_wanted(language, text):
    assert intents.intent(parse(text, NOW, language)) == "rto"


@pytest.mark.parametrize("text", ["Naaku delivery Kavali", "mujhe delivery chahiye", "enaku delivery venum", "enikku delivery venam",
                                  "nanage delivery beku", "mala delivery havi", "mainu delivery chahidi"])
def test_it_is_understood_in_an_english_chat_too(text):
    assert intents.intent(parse(text, NOW, "en")) == "recognised"


def test_one_word_means_yes_in_malayalam_and_no_in_tamil():
    assert intents.intent(parse("delivery venam", NOW, "ml")) == "recognised"
    assert intents.intent(parse("delivery venam", NOW, "ta")) == "rto"


@pytest.mark.parametrize(("language", "text", "meant"), [
    ("en", "I want my delivery at a different address", "address"),
    ("hinglish", "delivery chahiye lekin address galat hai", "address"),
    ("te", "naku delivery kavali kani address marindi", "address"),
    ("en", "i want my order cancelled", "rto"),
    ("en", "I want to return my parcel", "rto"),
    ("en", "need delivery boy number", "handoff"),
    ("hinglish", "mujhe refund chahiye", "no_promise"),
])
def test_what_else_the_sentence_says_comes_first(language, text, meant):
    assert intents.intent(parse(text, NOW, language)) == meant


@pytest.mark.parametrize(("language", "text", "day"), [
    ("te", "naku delivery kavali repu", FRIDAY),
    ("te", "ఈరోజు డెలివరీ వద్దు, రేపు కావాలి", FRIDAY),
    ("bn", "ajke delivery chai na, kal chai", FRIDAY),
    ("kn", "ivattu delivery beda naale beku", FRIDAY),
    ("hinglish", "kal delivery nahi chahiye", None),
    ("hi", "आज डिलीवरी नहीं चाहिए", None),
    ("te", "repu delivery vaddu", None),
])
def test_a_day_that_does_not_suit_is_no_return(language, text, day):
    read = parse(text, NOW, language)
    assert intents.intent(read) != "rto" and read.date == day
