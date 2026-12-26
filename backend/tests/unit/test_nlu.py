"""Parser tests for the deterministic language layer (relay/conversation/nlu.py).

Every expected date is computed independently from the reference clock
(Friday 2027-01-08, 10:30 IST), never by calling the parser. Utterances are
synthetic; no pilot data or gold labels are used. Only the fields named in a
case are asserted.

Reference calendar: D(0)=Fri 8 Jan, D(1)=Sat 9 Jan, D(2)=Sun 10 Jan,
D(3)=Mon 11 Jan. Sundays and out-of-window dates are still *parsed*; rejecting
them is the policy layer's job.

Known limitations (deliberately not fixed here):
- "parso"/"day after tomorrow" just after midnight is not flagged ambiguous
  the way "kal"/"tomorrow" is; it resolves from the calendar date.
- A weekday equal to today ("Friday" on a Friday) resolves to today, not next
  week; the confirmation step shows the absolute date so the customer can
  correct it.
- Bare "8 baje"/"8 o'clock" is reported as ambiguous rather than guessed.
- Numbers written as words are read from one to twelve.
- Clock times use assumed slot hours (morning 9-12, afternoon 12-16,
  evening 16-20); the TMS only names the slots.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from relay.conversation.nlu import detect_language, parse
from relay.core.clock import IST

REF = datetime(2027, 1, 8, 10, 30, tzinfo=IST)
MIDNIGHT = datetime(2027, 1, 8, 0, 20, tzinfo=IST)
TODAY = date(2027, 1, 8)


def D(n: int) -> date:
    return TODAY + timedelta(days=n)


def c(text: str, **expected):
    return pytest.param(text, expected, id=text)


EN = [
    c("tomorrow morning", date=D(1), slot="morning", language="en"),
    c("Tomorrow evening please", date=D(1), slot="evening", language="en"),
    c("day after tomorrow, afternoon", date=D(2), slot="afternoon"),
    c("today evening is fine", date=D(0), slot="evening"),
    c("can you come on monday", date=D(3), slot=None, language="en"),
    c("Saturday afternoon", date=D(1), slot="afternoon", language="en"),
    c("next friday", date=D(7)),
    c("9 jan evening", date=D(1), slot="evening"),
    c("jan 11 morning", date=D(3), slot="morning"),
    c("9/1 at 2pm", date=D(1), slot="afternoon"),
    c("10 am tomorrow", date=D(1), slot="morning"),
    c("10:30 am on monday", date=D(3), slot="morning"),
    c("around 6 pm", date=None, slot="evening"),
    c("4:30 pm", slot="evening"),
    c("11 pm", slot=None, slot_unavailable=True),
    c("8 pm", slot=None, slot_unavailable=True),
    c("at night after 9", slot=None, slot_unavailable=True),
    c("8 o'clock", slot=None, hour_ambiguous=True),
    c("change evening to morning", slot="morning", language="en"),
    c("not tomorrow, monday evening", date=D(3), slot="evening"),
    c("not tomorrow", date=None, date_negated=True),
    c("sunday works", date=D(2)),
    c("in 4 days", date=D(4)),
    c("next week", date=D(7)),
    c("tmrw mrng", date=D(1), slot="morning"),
    c("tommorow evng", date=D(1), slot="evening"),
    c("yes, but evening instead", yes=True, slot="evening"),
    c("yes", yes=True, no=False, language=None),
    c("ok", yes=True, language=None),
    c("no problem", yes=True, no=False),
    c("no", no=True, yes=False),
    c("nope, wrong date", no=True, yes=False),
    c("STOP", stop=True),
    c("stop messaging me", stop=True),
    c("please stop", stop=True),
    c("unsubscribe", stop=True),
    c("near the bus stop", stop=False),
    c("metro stop is the landmark", stop=False),
]

HINGLISH = [
    c("kal subah", date=D(1), slot="morning", language="hinglish"),
    c("kal shaam ko", date=D(1), slot="evening", language="hinglish"),
    c("parso dopahar", date=D(2), slot="afternoon", language="hinglish"),
    c("aaj shaam 6 baje", date=D(0), slot="evening"),
    c("kl subha", date=D(1), slot="morning"),
    c("kal subah 10 baje", date=D(1), slot="morning"),
    c("shaam ko 5 baje", slot="evening"),
    c("6 baje", slot="evening", date=None),
    c("dopahar 2 baje", slot="afternoon"),
    c("11 baje", slot="morning"),
    c("raat 10 baje", slot=None, slot_unavailable=True),
    c("somvar ko", date=D(3)),
    c("shanivar shaam", date=D(1), slot="evening"),
    c("9 tarikh ko", date=D(1)),
    c("kal nahi, parso shaam", date=D(2), slot="evening", no=True),
    c("kal nahi", date=None, date_negated=True, no=True),
    c("shaam nahi subah", slot="morning"),
    c("evening nahi morning", slot="morning"),
    c("shaam ko mat aana, subah aana", slot="morning"),
    c("4 din baad", date=D(4)),
    c("do din baad", date=D(2)),
    c("agle hafte", date=D(7)),
    c("sunday ko", date=D(2), language="hinglish"),
    c("bhai kal shaam ko de dena", date=D(1), slot="evening"),
    c("haan", yes=True, language="hinglish"),
    c("haan kal subah", yes=True, date=D(1), slot="morning"),
    c("haan kar do na", yes=True, no=False),
    c("theek hai", yes=True, no=False),
    c("koi baat nahi", yes=True, no=False),
    c("nahi", no=True, yes=False),
    c("nahi chahiye", no=True, yes=False),
    c("band karo", stop=True),
    c("message mat bhejo", stop=True),
    c("msg mat karo", stop=True),
    c("bus stop ke paas", stop=False, language="hinglish"),
]

HINDI = [
    c("कल सुबह", date=D(1), slot="morning", language="hi"),
    c("कल शाम को", date=D(1), slot="evening", language="hi"),
    c("परसों दोपहर", date=D(2), slot="afternoon"),
    c("आज शाम", date=D(0), slot="evening"),
    c("शाम 6 बजे", slot="evening"),
    c("कल सुबह 10 बजे", date=D(1), slot="morning"),
    c("रात 9 बजे", slot=None, slot_unavailable=True),
    c("सोमवार को", date=D(3)),
    c("शनिवार शाम", date=D(1), slot="evening"),
    c("९ जनवरी शाम", date=D(1), slot="evening"),
    c("11 जनवरी", date=D(3)),
    c("९ तारीख को", date=D(1)),
    c("नहीं, परसों शाम", date=D(2), slot="evening", no=True),
    c("कल नहीं", date=None, date_negated=True, no=True),
    c("कल नहीं, परसों", date=D(2)),
    c("शाम नहीं, सुबह", slot="morning"),
    c("रविवार को", date=D(2)),
    c("अगले हफ्ते", date=D(7)),
    c("4 दिन बाद", date=D(4)),
    c("दो दिन बाद", date=D(2)),
    c("हाँ", yes=True, language="hi"),
    c("हाँ जी", yes=True, no=False),
    c("हां ठीक है", yes=True, no=False),
    c("जी", yes=True),
    c("कल सुबह कर दो", yes=True, date=D(1), slot="morning"),
    c("नहीं", no=True, yes=False),
    c("बंद करो", stop=True),
    c("मैसेज मत भेजो", stop=True),
    c("स्टॉप", stop=True),
    c("बस स्टॉप के पास", stop=False),
]

TAMIL = [
    c("நாளை காலை", date=D(1), slot="morning", language="ta"),
    c("நாளைக்கு மாலை", date=D(1), slot="evening", language="ta"),
    c("நாளை மறுநாள் மதியம்", date=D(2), slot="afternoon"),
    c("இன்று மாலை", date=D(0), slot="evening"),
    c("இன்னைக்கு சாயங்காலம்", date=D(0), slot="evening"),
    c("மாலை 5 மணி", slot="evening"),
    c("காலை 10 மணிக்கு", slot="morning"),
    c("இரவு 9 மணி", slot=None, slot_unavailable=True),
    c("திங்கள்கிழமை", date=D(3)),
    c("சனிக்கிழமை மாலை", date=D(1), slot="evening"),
    c("ஞாயிற்றுக்கிழமை", date=D(2)),
    c("9 ஜனவரி மாலை", date=D(1), slot="evening"),
    c("௯ ஜனவரி", date=D(1)),
    c("9ஆம் தேதி", date=D(1)),
    c("4 நாள் கழித்து", date=D(4)),
    c("நாளை வேண்டாம், நாளை மறுநாள் மாலை", date=D(2), slot="evening", no=True),
    c("நாளை வேண்டாம்", date=None, date_negated=True, no=True),
    c("மாலை வேண்டாம், காலை", slot="morning"),
    c("அடுத்த வாரம்", date=D(7)),
    c("சரி", yes=True, language="ta"),
    c("ஆமா", yes=True, no=False),
    c("ஆம், நாளை காலை", yes=True, date=D(1), slot="morning"),
    c("வேண்டாம்", no=True, yes=False),
    c("இல்லை", no=True, yes=False),
    c("மெசேஜ் அனுப்ப வேண்டாம்", stop=True),
    c("நிறுத்துங்க", stop=True),
    c("ஸ்டாப்", stop=True),
    c("பஸ் ஸ்டாப் அருகில்", stop=False),
    c("பேருந்து நிறுத்தம் அருகில்", stop=False),
]

MIDNIGHT_CASES = [
    c("kal subah", date=None, date_ambiguous=True, slot="morning"),
    c("tomorrow evening", date=None, date_ambiguous=True, slot="evening"),
    c("कल सुबह", date=None, date_ambiguous=True),
    c("நாளை காலை", date=None, date_ambiguous=True),
    c("aaj shaam", date=D(0), date_ambiguous=False, slot="evening"),
    c("kal nahi", date_ambiguous=False, no=True),
]


# The day or slot a customer rules out is never the one Relay proposes.
RULED_OUT = [
    c("please don't come tomorrow", date=None, slot=None),
    c("don\u2019t deliver tomorrow", date=None),  # curly apostrophe, as phones type it
    c("I won't be home tomorrow", date=None),
    c("I will not be at home tomorrow, come on monday", date=D(3)),
    c("not available tomorrow", date=None),
    c("tomorrow is not possible", date=None),
    c("tomorrow won't work, monday morning is fine", date=D(3), slot="morning"),
    c("I can't take it tomorrow morning, evening is ok", date=D(1), slot="evening"),
    c("don't come in the morning, come in the evening", date=None, slot="evening"),
    c("come tomorrow, not today", date=D(1)),
    c("kal mat aana", date=None),
    c("kal ghar pe nahi hoon", date=None),
    c("kal nahi hoon, parso aana", date=D(2)),
    c("kal main ghar par nahi rahunga, monday ko bhejo", date=D(3)),
    c("aaj nahi kal", date=D(1)),
    c("na kal na parso", date=None),
    c("kal subah mat aana shaam ko aana", date=D(1), slot="evening"),
    c("कल मत आना", date=None),
    c("कल मैं घर पर नहीं हूँ", date=None),
    c("कल घर पर नहीं रहूँगा, सोमवार को भेजो", date=D(3)),
    c("कल सुबह नहीं हो पाएगा, शाम को आइए", date=D(1), slot="evening"),
    c("நாளை வர வேண்டாம்", date=None),
    c("நாளைக்கு வீட்டில் இருக்க மாட்டேன்", date=None),
    c("நாளை வீட்டில் இல்லை, திங்கள் வாங்க", date=D(3)),
    c("இன்று இல்லை, நாளை வாங்க", date=D(1)),
]
# A "not" about something else leaves the day alone.
STILL_WANTED = [
    c("come tomorrow, no problem", date=D(1)),
    c("nobody called me, come tomorrow", date=D(1)),
    c("I was not home today, come tomorrow morning", date=D(1), slot="morning"),
    c("courier did not come today. send tomorrow", date=D(1)),
    c("koi call nahi aaya, kal bhej do", date=D(1)),
    c("kal bhej do, koi call nahi aaya tha", date=D(1)),
    c("phone nahi utha paya kal subah bhej do", date=D(1), slot="morning"),
    c("I did not get any call tomorrow is fine", date=D(1)),
    c("I won't be home tomorrow but my father will, you can come", date=D(1)),
    c("same address, tomorrow", date=D(1)),
    c("kal aana na", date=D(1)),  # "na" softens a request
]
TIMES = [
    c("after 5", slot="evening"),
    c("5 baje ke baad", slot="evening"),
    c("before 11", slot="morning"),
    c("not before 5", slot="evening"),
    c("between 2 and 4", slot="afternoon"),
    c("tomorrow 10-12", date=D(1), slot="morning"),
    c("office till 5, uske baad aana", slot="evening"),
    c("subah se wait kar raha hoon", slot=None),
    c("kal saadhe paanch baje", date=D(1), slot="evening"),
    c("tomorrow night", date=D(1), slot=None, slot_unavailable=True),
    c("any time tomorrow", date=D(1), slot=None, slot_any=True),
    c("good morning", date=None, slot=None),
    c("5th cross road, 3rd floor", date=None, slot=None),
    c("no cash at home right now, send me the link", date=None),
    c("abhi bhej do", date=D(0)),
]
# A question is not an answer, and "yes, change it" is not a plain yes.
ANSWERS = [
    c("is it confirmed?", yes=False),
    c("are you sure?", yes=False),
    c("kya confirm ho gaya?", yes=False),
    c("confirm", yes=True),
    c("yes, change it", yes=True, changes=True),
    c("address change kar do", yes=False, changes=True),
    c("don't book it", yes=False, no=True),
]


def _check(text: str, expected: dict, now: datetime) -> None:
    parsed = parse(text, now)
    for field, value in expected.items():
        actual = getattr(parsed, field)
        assert actual == value, f"{text!r}: {field} expected {value!r}, got {actual!r}"


@pytest.mark.parametrize("text,expected", EN)
def test_english(text, expected):
    _check(text, expected, REF)


@pytest.mark.parametrize("text,expected", HINGLISH)
def test_hinglish(text, expected):
    _check(text, expected, REF)


@pytest.mark.parametrize("text,expected", HINDI)
def test_hindi_script(text, expected):
    _check(text, expected, REF)


@pytest.mark.parametrize("text,expected", TAMIL)
def test_tamil_script(text, expected):
    _check(text, expected, REF)


@pytest.mark.parametrize("text,expected", RULED_OUT)
def test_a_day_that_is_ruled_out_is_not_proposed(text, expected):
    _check(text, expected, REF)


@pytest.mark.parametrize("text,expected", STILL_WANTED)
def test_a_not_about_something_else_keeps_the_day(text, expected):
    _check(text, expected, REF)


@pytest.mark.parametrize("text,expected", TIMES)
def test_clock_times(text, expected):
    _check(text, expected, REF)


@pytest.mark.parametrize("text,expected", ANSWERS)
def test_only_a_plain_yes_is_a_yes(text, expected):
    _check(text, expected, REF)


@pytest.mark.parametrize("text,expected", MIDNIGHT_CASES)
def test_kal_just_after_midnight_is_ambiguous(text, expected):
    _check(text, expected, MIDNIGHT)


@pytest.mark.parametrize(
    "text,language",
    [
        ("ok", None),
        ("yes", None),
        ("12/1", None),
        ("haan", "hinglish"),
        ("kal", "hinglish"),
        ("Tomorrow", "en"),
        ("Please deliver it tomorrow", "en"),
        ("हाँ", "hi"),
        ("சரி", "ta"),
        ("ok நாளை", "ta"),
    ],
)
def test_language_detection(text, language):
    assert detect_language(text) == language


def test_stop_wins_over_everything_else():
    parsed = parse("haan kal subah, but STOP messaging me", REF)
    assert parsed.stop is True
    assert parsed.date is None and parsed.slot is None and parsed.yes is False


def test_has_fields():
    assert parse("kal", REF).has_fields
    assert parse("shaam", REF).has_fields
    assert not parse("haan", REF).has_fields


@pytest.mark.parametrize("text", ["", "   ", "👍", "?!?!", "a" * 2000, "12345678901234", "kal " * 300])
def test_never_raises_on_odd_input(text):
    parse(text, REF)


def test_thumbs_up_counts_as_yes():
    assert parse("👍", REF).yes is True


# STOP must work in every major Indian language, even ones Relay does not
# converse in yet. Synthetic phrases written for this test.
@pytest.mark.parametrize(
    "text",
    [
        "বন্ধ করুন", "আর মেসেজ পাঠাবেন না",  # Bengali
        "বন্ধ কৰক",  # Assamese
        "मेसेज पाठवू नका", "थांबवा",  # Marathi
        "બંધ કરો", "મેસેજ ન મોકલો",  # Gujarati
        "ఆపండి", "దయచేసి మెసేజ్ చేయవద్దు", "స్టాప్",  # Telugu
        "ನಿಲ್ಲಿಸಿ", "ಮೆಸೇಜ್ ಕಳುಹಿಸಬೇಡಿ",  # Kannada
        "നിർത്തൂ", "നിര\u0d4d\u200dത്തൂ", "മെസേജ് അയക്കരുത്",  # Malayalam (atomic and ZWJ chillu)
        "ବନ୍ଦ କରନ୍ତୁ", "ମେସେଜ ପଠାନ୍ତୁ ନାହିଁ",  # Odia
        "ਬੰਦ ਕਰੋ", "ਮੈਸੇਜ ਨਾ ਭੇਜੋ",  # Punjabi
        "بند کرو", "بند كريں", "میسج مت بھیجو",  # Urdu (Urdu and Arabic-keyboard letters)
    ],
)
def test_stop_in_other_indian_languages(text):
    assert parse(text, REF).stop is True


@pytest.mark.parametrize(
    "text",
    [
        "বাস স্টপ এর কাছে",  # Bengali: near the bus stop
        "బస్ స్టాప్ దగ్గర",  # Telugu: near the bus stop
        "দোকান বন্ধ করে দিয়েছি",  # Bengali: we closed the shop (not "stop messaging")
        "ବନ୍ଦ କରି ଦେଇଛି",  # Odia: have closed
    ],
)
def test_landmarks_and_past_tense_are_not_stop(text):
    assert parse(text, REF).stop is False


@pytest.mark.parametrize(
    "text,code",
    [
        ("నేను రేపు ఇంట్లో ఉంటాను", "te"),
        ("মই কাইলৈ ঘৰত থাকিম", "as"),
        ("मी उद्या घरी असेन", "mr"),
        ("আমি কাল বাড়িতে থাকব", "bn"),
        ("ನಾನು ನಾಳೆ ಮನೆಯಲ್ಲಿ ಇರುತ್ತೇನೆ", "kn"),
        ("ഞാൻ നാളെ വീട്ടിൽ ഉണ്ടാകും", "ml"),
        ("હું કાલે ઘરે હોઈશ", "gu"),
        ("ਮੈਂ ਕੱਲ੍ਹ ਘਰ ਹੋਵਾਂਗਾ", "pa"),
        ("ମୁଁ କାଲି ଘରେ ରହିବି", "or"),
        ("میں کل گھر پر ہوں گا", "ur"),
        ("मैं कल घर पर रहूँगा", "hi"),
        ("நாளை வீட்டில் இருப்பேன்", "ta"),
    ],
)
def test_the_script_and_the_words_name_the_language(text, code):
    parsed = parse(text, REF)
    assert (parsed.language, parsed.unsupported, parsed.date) == (code, None, D(1))


@pytest.mark.parametrize(
    "text,code",
    [
        ("म भोलि घरमा हुन्छु", "ne"),
        ("मान्छे घरमा छैनन्, भोलि आउनुहोस्", "ne"),
        ("مان سڀاڻي گهر ۾ هوندس", "sd"),
        ("ᱜᱟᱯᱟ ᱚᱲᱟᱜ ᱨᱮ ᱛᱟᱦᱮᱸᱱᱟ", "sat"),
        ("ꯍꯌꯦꯡ ꯌꯨꯝꯗ ꯂꯩꯒꯅꯤ", "mni"),
        ("kal subah", None),
        ("कल सुबह", None),
        ("tomorrow morning, धन्यवाद छ", None),  # mostly a supported language
    ],
)
def test_languages_relay_cannot_answer_in_are_recognised(text, code):
    assert parse(text, REF).unsupported == code


@pytest.mark.parametrize("hint", ["en", "hi", "mr"])
def test_a_word_both_languages_use_stays_in_the_conversations_language(hint):
    assert parse("ठीक", REF, hint).language == ("mr" if hint == "mr" else "hi")


def test_assamese_is_told_from_bengali():
    """One script: ৰ and ৱ, or words only Assamese has, make the difference."""
    assert parse("কাইলৈ পুৱা আহিব", REF).language == "as"
    assert parse("কাল সকালে আসবেন", REF).language == "bn"
    # Bengali keyboards write র where Assamese has ৰ: still understood.
    assert parse("সোমবারে আহিব", REF, "as").date == D(3)


@pytest.mark.parametrize("language", ["ur", "ta", "hinglish", "en"])
def test_the_word_stop_does_not_change_the_language(language):
    assert parse("STOP", REF, language).language in (None, language)


@pytest.mark.parametrize("hint", ["hi", "ta", "te", "mr", "hinglish"])
@pytest.mark.parametrize("address", [
    "Flat 12B, MG Road, near the lake, Hyderabad 500034",
    "12 Gandhi Street, opposite the bus stand, Chennai 600041",
    "House no 4, next to the post office, 3rd floor",
    "behind the big temple",
])
def test_an_address_in_english_letters_keeps_the_customers_language(address, hint):
    assert detect_language(address, hint) is None


@pytest.mark.parametrize("text", ["yes, flat no 14", "yes, h.no 14", "yes, house no. 14", "haan, flat no B-12", "yes, door no 5", "yes, my flat no is 14", "yes, order no 4521"])
def test_the_no_of_a_house_number_is_no_refusal(text):
    parsed = parse(text, REF, "en")
    assert (parsed.yes, parsed.no) == (True, False)


@pytest.mark.parametrize("text", ["no, flat 14", "no 14", "yes, no", "flat 14, no", "no no 14", "not flat no 14"])
def test_a_no_beside_a_house_number_stays_a_no(text):
    assert parse(text, REF, "en").no


@pytest.mark.parametrize("hint", ["en", "ta", "hinglish"])
@pytest.mark.parametrize("address", [
    "H.No 14, Rose Lane, near SBI bank, Pune 411014", "H No 14, Rose Lane, Pune 411014", "h.no. 5-9-22, Rose Lane, Pune 411014", "H 14, Sector 9, near SBI bank, Pune 411014", "H-14, Sector 9, Pune 411014",
    "H.No 14", "h no 14/2", "h.no.14",
    "14 Rose Lane, near Apna Bazaar, Pune 411014", "12, Mera Ghar Society, near SBI, Pune 411014", "Flat 5, Aap Ki Pasand building, Pune 411014", "12 Naya Bazaar, near Chai Wala, Pune 411014",
    "Flat 3, Om Sai Residency, Kal Bhairav Road, Pune 411014", "B-4, Subah Apartments, near SBI, Pune 411014", "12 Rose Lane, near Ghar Ka Khana, Pune 411014", "A-12, Ghar Ghar Apartments, Pune 411014",
    "12 Rose Lane, near Bhai Bhai Sweets, Pune 411014", "opposite Apna Bazaar", "near Ghar Sansar", "next to Bade Bhaiya Sweets", "near apna bazaar",
    "12 Shaniwar Peth, near Shaniwar Wada, Pune 411030", "Flat 4, 233 Somwar Peth, Pune 411011", "101 Raviwar Peth", "Apna Bazaar", "12 Budhwar Peth, near the temple", "12 Rose Lane, near Kal Bhairav Mandir, Pune 411014",
    "12 Nai Sarak, Pune 411014", "H.No 14, Gali No 3, Nai Abadi, Pune 411014", "flat 5, apna ghar society, near sbi, pune 411014", "12 ROSE LANE, NEAR APNA BAZAAR, PUNE 411014", "Mera Ghar Society",
])  # fmt: skip
def test_names_in_an_address_say_nothing_about_the_language(address, hint):
    assert detect_language(address, hint) is None


@pytest.mark.parametrize("text", [
    "H.No 14, Rose Lane, SBI bank ke paas, Pune 411014", "mera ghar H.No 14, Rose Lane hai, 411014", "Mera ghar 12 Rose Lane hai", "naya pata 12 Rose Lane, Pune 411014 hai", "theek h", "ghar pe koi nahi h",
    "12 Rose Lane me bhej do, 411014", "Apna Bazaar ke samne", "12 Naya Bazaar, chai wale ke paas, Pune 411014", "kal shaam ko", "GHAR PE KOI NAHI HAI", "Kal Shaam Ko Bhej Do",
    "mera address 12 Rose Lane", "mera naya address 12 Rose Lane, Pune 411014", "mera ghar 12 Rose Lane, near SBI, Pune 411014", "Mera Ghar 12 Rose Lane", "MERA GHAR 12 ROSE LANE 411014",
    "kal 12 Rose Lane, Pune 411014", "mera flat no 12", "mera flat", "main kal ghar", "main bahar", "aaj market ja raha hu", "aaj shop band hai", "mera pin 411014", "pin 411014 sahi", "411014 sahi hai",
    "12 Rose Lane, SBI Ke Paas, Pune 411014", "12 rose lane mera ghar", "aap kal market", "kal 5 baje", "Kal 5 baje aana",
])
def test_the_words_around_an_address_still_show_hinglish(text):
    assert detect_language(text, "en") == "hinglish"


@pytest.mark.parametrize("text", ["My new address is Flat 12B, near the lake, 500034", "leave it at the door", "deliver near the school tomorrow",
                                  "The address is H.No 14, Rose Lane, near Apna Bazaar, 411014", "please send it to 12 Naya Bazaar tomorrow",
                                  "the h.no is wrong, it is 14/2 not 14", "my hno is 14"])
def test_a_sentence_around_an_address_is_still_english(text):
    assert detect_language(text, "hi") == "en"


@pytest.mark.parametrize("hint", ["hinglish", "en", "ta"])
@pytest.mark.parametrize(
    "text",
    [
        "online pay karunga", "main online pay karungi", "pay karunga", "gpay karunga", "phonepe karunga", "card se pay karunga", "nahi lunga", "kal lunga", "paise de dunga",
        "sham ko milunga", "ghar pe rahunga", "link bhejo, pay karunga", "kal shaam ko lenge",
    ],
)  # fmt: skip
def test_the_hindi_i_will_is_not_read_as_tamil(text, hint):
    """"karunga" and "milunga" end like the Tamil "please" of "vaanga" and "sollunga"."""
    assert parse(text, REF, hint).language == "hinglish"


@pytest.mark.parametrize("hint", ["hinglish", "en", "ta"])
@pytest.mark.parametrize("text", ["naalaikku vaanga", "kondu vaanga", "anupunga", "cancel pannunga", "pay pannunga", "eduthutu vaanga", "sollunga", "online pay panniduren"])
def test_the_tamil_please_stays_tamil(text, hint):
    assert parse(text, REF, hint).language == "ta"
