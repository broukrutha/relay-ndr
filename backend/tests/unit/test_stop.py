"""STOP precision and recall.

A STOP is permanent and is written to the TMS. Missing one means messaging a
customer who opted out; inventing one cuts off a customer who only said "not
tomorrow". Both directions are tested, in every Indian language Relay reads.
All sentences are synthetic.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from relay.conversation.nlu import parse
from relay.core.clock import IST
from tests.unit import stop_phrases

NOW = datetime(2027, 1, 8, 10, 30, tzinfo=IST)  # a Friday

STOP = [
    "STOP!!", "stop it", "Stop karo yaar", "please stop messaging me", "stop sending messages", "stop texting", "unsubscribe me", "opt out",
    "OPTOUT", "do not contact me again", "Don\u2019t message me", "don't call or message me again", "don't text me",
    "dont send me messages", "don't send any more messages", "i dont want messages", "no more messages please", "no more texts",
    "remove me from this list", "remove my number from your list", "I'll block you",
    "mat bhejo", "msg mat bhejo", "message bhejo mat", "mujhe message mat bhejo", "ab mat bhejo message", "messages nahi chahiye",
    "band karo ye sab", "ye message band karo",
    "बंद करो", "मैसेज मत भेजो", "मुझे मैसेज मत भेजिए", "मुझे मैसेज नहीं चाहिए",
    "மெசேஜ் அனுப்ப வேண்டாம்", "இனிமே அனுப்ப வேண்டாம்", "மெசேஜ் பண்ணாதீங்க", "எனக்கு மெசேஜ் அனுப்பாதீங்க", "மெசேஜ் நிறுத்துங்க",
    "মেসেজ বন্ধ করুন", "আমাকে আর মেসেজ করবেন না", "আর পাঠাবেন না",
    "মেছেজ নপঠিয়াব", "মেছেজ নালাগে",
    "मला मेसेज नको", "मला आता मेसेज करू नका",
    "મને મેસેજ નથી જોઈતા", "હવે મેસેજ કરશો નહીં", "મેસેજ મોકલશો નહીં",
    "ਮੈਨੂੰ ਮੈਸੇਜ ਨਹੀਂ ਚਾਹੀਦੇ",
    "ଆଉ ମେସେଜ କରନ୍ତୁ ନାହିଁ", "ମେସେଜ୍ ପଠାନ୍ତୁ ନାହିଁ",
    "నాకు మెసేజ్ చేయకండి", "ఇక పంపకండి", "మెసేజ్\u200cలు వద్దు", "మెసేజ్ ఆపండి",
    "ನನಗೆ ಮೆಸೇಜ್ ಬೇಡ", "ಮೆಸೇಜ್ ನಿಲ್ಲಿಸಿ",
    "ഇനി മെസേജ് അയക്കരുത്", "മെസേജ് വേണ്ട",
    "مجھے میسج مت کرو", "پیغام نہ بھیجیں",
    "सन्देश नपठाउनुहोस्", "म्यासेज नपठाउनुहोस",  # Nepali, with and without the final mark
    "ميسيج نه موڪليو", "بند ڪريو",  # Sindhi
]

NOT_STOP = [
    # about a day or a slot
    "kal mat bhejo", "kal mat bhejo, parso bhejo", "abhi mat bhejo, monday ko bhejna", "subah mat bhejo shaam ko bhejo",
    "कल मत भेजो, परसों भेजो", "आज मत भेजिए, सोमवार को भेजिए", "நாளை அனுப்ப வேண்டாம்",
    "பார்சல் நாளை அனுப்ப வேண்டாம், திங்கள் அனுப்புங்க", "কাল পাঠাবেন না", "రేపు పంపకండి", "भोलि नपठाउनुहोस्", "سڀاڻي نه موڪليو",
    # a place, an idiom, a delivery instruction
    "the bus stop is near my house", "near metro stop, flat 12", "deliver at bus stop", "mera ghar stop ke paas hai",
    "please stop by tomorrow morning", "can you stop at the gate and call me", "don't stop, please deliver tomorrow",
    "బస్ స్టాప్ దగ్గర",
    # something else is closed or was off
    "shop kal band hai", "dukaan band karo mat, main aa raha hoon", "mera whatsapp band tha", "my phone was on dnd",
    "আমার ফোন বন্ধ ছিল", "আমার হোয়াটসঅ্যাপ বন্ধ ছিল", "फोन बंद होता", "મારો ફોન બંધ હતો", "ਫੋਨ ਬੰਦ ਸੀ", "واٹس ایپ بند تھا",
    # please do message, please do not stop
    "message karo", "message karo mat aana", "whatsapp pe message karo call mat karo", "message band mat karo",
    "મેસેજ કરો", "ਮੈਸੇਜ ਕਰੋ", "ମେସେଜ କରନ୍ତୁ", "మెసేజ్ చేయండి", "ಮೆಸೇಜ್ ಮಾಡಿ", "മെസേജ് അയക്കൂ", "میسج کرو",
    "মেসেজ বন্ধ করবেন না", "मेसेज बंद करू नका", "మెసేజ్ ఆపకండి", "ಮೆಸೇಜ್ ನಿಲ್ಲಿಸಬೇಡಿ", "മെസേജ് നിർത്തരുത്", "میسج بند مت کرو",
    "மெசேஜ் நிறுத்தாதீங்க",
]

# "don't send the parcel" refuses the delivery; Relay asks before it returns anything
REFUSES = [
    "parcel mat bhejo", "यह पार्सल मत भेजो", "stop the delivery", "don't deliver", "পার্সেল পাঠাবেন না", "পাৰ্চেল নপঠিয়াব",
    "पार्सल पाठवू नका", "પાર્સલ મોકલશો નહીં", "ਪਾਰਸਲ ਨਾ ਭੇਜੋ", "ପାର୍ସଲ ପଠାନ୍ତୁ ନାହିଁ", "పార్సెల్ పంపకండి", "ಪಾರ್ಸೆಲ್ ಕಳಿಸಬೇಡಿ",
    "പാഴ്സൽ അയക്കരുത്", "پارسل مت بھیجو",
]


@pytest.mark.parametrize("text", STOP)
def test_stop(text):
    assert parse(text, NOW).stop


@pytest.mark.parametrize("text", NOT_STOP)
def test_not_a_stop(text):
    assert not parse(text, NOW).stop


@pytest.mark.parametrize("text", REFUSES)
def test_refusing_the_parcel_is_not_a_stop(text):
    parsed = parse(text, NOW)
    assert not parsed.stop and parsed.refuses


@pytest.mark.parametrize("conversation", ["en", "hinglish", "hi", "ta"])
@pytest.mark.parametrize("text", ["stop", "মেসেজ পাঠাবেন না", "మెసేజ్ పంపకండి", "मेसेज पाठवू नका", "میسج مت بھیجو"])
def test_stop_works_whatever_language_the_conversation_is_in(text, conversation):
    assert parse(text, NOW, conversation).stop


def _by_meaning(table: dict[str, dict[str, str]]) -> list:
    return [pytest.param(lang, text, id=f"{meaning}-{lang}") for meaning, rows in table.items() for lang, text in rows.items()]


@pytest.mark.parametrize("lang,text", _by_meaning(stop_phrases.STOP))
def test_every_way_of_saying_stop_in_every_language(lang, text):
    assert parse(text, NOW, lang).stop


@pytest.mark.parametrize("lang,text", _by_meaning(stop_phrases.NOT_STOP))
def test_talking_about_messages_is_not_stop_in_any_language(lang, text):
    """"Don't forget to message me" once opted the customer out for good."""
    assert not parse(text, NOW, lang).stop


@pytest.mark.parametrize("lang,text", stop_phrases.STOP_AS_TYPED)
def test_stop_as_people_type_it(lang, text):
    assert parse(text, NOW, lang).stop


@pytest.mark.parametrize("lang,text", stop_phrases.NOT_STOP_AS_TYPED)
def test_another_day_in_roman_letters_is_not_stop(lang, text):
    assert not parse(text, NOW, lang).stop
