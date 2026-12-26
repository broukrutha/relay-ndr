"""A phone number or an OTP written in words is as private as one in digits."""

from __future__ import annotations

import logging

import pytest

from relay.conversation.model import shareable
from relay.core.privacy import RedactingFilter, mask_payment_data, redact

PHONE = {
    "en": "nine eight seven six five four three two one zero",
    "en-pairs": "ninety eight seventy six fifty four thirty two ten",
    "en-double": "nine double eight seven triple five four three",
    "hinglish": "nau aath saat chhe paanch char teen do ek shunya",
    "hi": "नौ आठ सात छह पांच चार तीन दो एक शून्य",
    "hi-english": "नाइन एट सेवन सिक्स फाइव फोर थ्री टू वन जीरो",
    "ta": "ஒன்பது எட்டு ஏழு ஆறு ஐந்து நான்கு மூன்று இரண்டு ஒன்று பூஜ்யம்",
    "ta-roman": "onbathu ettu ezhu aaru anju naalu moonu rendu onnu",
    "te": "తొమ్మిది ఎనిమిది ఏడు ఆరు ఐదు నాలుగు మూడు రెండు ఒకటి సున్నా",
    "te-roman": "tommidi enimidi edu aaru aidu naalugu moodu rendu okati sunna",
    "kn": "ಒಂಬತ್ತು ಎಂಟು ಏಳು ಆರು ಐದು ನಾಲ್ಕು ಮೂರು ಎರಡು ಒಂದು ಸೊನ್ನೆ",
    "ml": "ഒമ്പത് എട്ട് ഏഴ് ആറ് അഞ്ച് നാല് മൂന്ന് രണ്ട് ഒന്ന് പൂജ്യം",
    "mr": "नऊ आठ सात सहा पाच चार तीन दोन एक शून्य",
    "gu": "નવ આઠ સાત છ પાંચ ચાર ત્રણ બે એક શૂન્ય",
    "bn": "নয় আট সাত ছয় পাঁচ চার তিন দুই এক শূন্য",
    "as": "ন আঠ সাত ছয় পাঁচ চাৰি তিনি দুই এক শূন্য",
    "pa": "ਨੌਂ ਅੱਠ ਸੱਤ ਛੇ ਪੰਜ ਚਾਰ ਤਿੰਨ ਦੋ ਇੱਕ ਸਿਫ਼ਰ",
    "or": "ନଅ ଆଠ ସାତ ଛଅ ପାଞ୍ଚ ଚାରି ତିନି ଦୁଇ ଏକ ଶୂନ",
    "ur": "نو آٹھ سات چھ پانچ چار تین دو ایک صفر",
}


@pytest.mark.parametrize("number", PHONE.values(), ids=PHONE)
def test_the_model_never_sees_a_spelled_out_number(number):
    seen = shareable(f"please understand me i am very angry today because the parcel did not come and my new number is {number}")
    assert seen is None or not set(number.split()) & set(seen.split())


@pytest.mark.parametrize("number", PHONE.values(), ids=PHONE)
def test_a_log_line_never_shows_a_spelled_out_number(number):
    assert redact(f"call {number} now") == "call <digits> now"


@pytest.mark.parametrize("text", ["one or two days", "after three or four o'clock", "do din baad teen baje", "no one was there", "two of three parcels came"])
def test_ordinary_number_words_stay(text):
    assert redact(text) == text


def test_an_hour_in_words_still_reaches_the_model():
    assert "three" in shareable("can you come after three because i am in office")


@pytest.mark.parametrize(
    "text,shown",
    [
        ("my otp is four five six seven", "my otp is [removed]"),
        ("OTP: four, five, six, seven, eight, nine", "OTP: [removed]"),
        ("cvv one two three", "cvv [removed]"),
        ("ओटीपी चार पांच छह सात", "ओटीपी [removed]"),
        ("otp nalugu aidu aaru edu", "otp [removed]"),
        ("upi pin one two three four", "upi pin [removed]"),
    ],
)
def test_a_payment_secret_in_words_is_masked_before_it_is_stored(text, shown):
    assert mask_payment_data(text) == (shown, True)


@pytest.mark.parametrize("text", ["pin code five six zero zero three four", "near sbi atm, two streets on", "deliver at two or three", "I have no otp"])
def test_other_messages_are_left_as_they_were_typed(text):
    assert mask_payment_data(text) == (text, False)


def test_the_text_of_an_exception_is_redacted_too(caplog):
    record = None
    try:
        raise ValueError("bad row: phone 9876543210, 560034, asha@example.com, nine eight seven six five")
    except ValueError:
        record = logging.getLogger("x").makeRecord("x", logging.ERROR, __file__, 1, "failed for %s", ("9876543210",), __import__("sys").exc_info())
    RedactingFilter().filter(record)
    line = logging.Formatter().format(record)
    assert "ValueError" in line and "Traceback" in line
    for private in ("9876543210", "560034", "asha@example.com", "nine eight"):
        assert private not in line
