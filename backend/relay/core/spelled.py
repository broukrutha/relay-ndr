"""Numbers people spell out: "nine eight seven six ...", "nau aath saat chhe ...".

A phone number, an OTP or a card number written in words is as private as one
in digits. The rules read such words as an hour or a day ("two o'clock"), so
only a row of them is hidden: four or more, or three beside "OTP" or "CVV".
"""

from __future__ import annotations

import re

from relay.core.text import canonical

_DIGITS = """
zero oh naught nought one two three four five six seven eight nine double triple
ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fourty fifty sixty seventy eighty ninety hundred
shunya sunya sifar ek do teen tin char chaar paanch panch pach chhe che chhah chah chhai saat sat aath ath aat nau
शून्य ज़ीरो जीरो सिफर एक दो तीन चार पांच पाँच पाच छह छः छे छ सहा सात आठ नौ नऊ दोन डबल ट्रिपल वन टू थ्री फोर फाइव सिक्स सेवन एट नाइन दुई
poojiyam ondru irandu moondru naangu aindhu onbadhu onnu rendu moonu naalu nalu anju aaru ezhu yezhu ettu onbathu ombathu ombodhu poojyam
பூஜ்யம் பூஜ்ஜியம் ஜீரோ ஒன்று ஒண்ணு இரண்டு ரெண்டு மூன்று மூணு நான்கு நாலு ஐந்து அஞ்சு ஆறு ஏழு எட்டு ஒன்பது ஒம்பது டபுள் ஒன் டூ த்ரீ ஃபோர் ஃபைவ் சிக்ஸ் செவன் எயிட் நைன்
sunna okati moodu mudu nalugu naalugu aidu ayidu aidhu edu yedu enimidi tommidi thommidi
సున్నా ఒకటి రెండు మూడు నాలుగు ఐదు అయిదు ఆరు ఏడు ఎనిమిది తొమ్మిది జీరో వన్ టూ త్రీ ఫోర్ ఫైవ్ సిక్స్ సెవెన్ ఎయిట్ నైన్ డబుల్
sonne ondu eradu mooru nalku naalku elu entu ombattu
ಸೊನ್ನೆ ಒಂದು ಎರಡು ಮೂರು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು ಜೀರೋ ಒನ್ ಟೂ ತ್ರೀ ಫೋರ್ ಫೈವ್ ಸಿಕ್ಸ್ ಸೆವೆನ್ ಎಯ್ಟ್ ನೈನ್ ಡಬಲ್
randu moonnu anchu onpathu
പൂജ്യം ഒന്ന് രണ്ട് മൂന്ന് നാല് അഞ്ച് ആറ് ഏഴ് എട്ട് ഒമ്പത് ഒൻപത് സീറോ വൺ ടു ത്രീ ഫോർ ഫൈവ് സിക്സ് സെവൻ എയ്റ്റ് നയൻ ഡബിൾ
don saha nav be tran chha dui choy chhoy noy ikk tinn panj satt atth naun
શૂન્ય એક બે ત્રણ ચાર પાંચ છ સાત આઠ નવ ઝીરો ડબલ
শূন্য এক দুই তিন তিনি চার চাৰি পাঁচ ছয় সাত আট আঠ নয় ন জিরো ডাবল
ਸਿਫ਼ਰ ਜ਼ੀਰੋ ਇੱਕ ਇਕ ਦੋ ਤਿੰਨ ਚਾਰ ਪੰਜ ਛੇ ਸੱਤ ਅੱਠ ਨੌਂ ਨੌ ਡਬਲ
ଶୂନ ଶୂନ୍ୟ ଏକ ଦୁଇ ତିନି ଚାରି ପାଞ୍ଚ ଛଅ ସାତ ଆଠ ନଅ
صفر زیرو ایک دو تین چار پانچ چھ چھے سات آٹھ نو ڈبل
"""
DIGIT_WORDS = frozenset(canonical(word) for word in _DIGITS.split())
_WORD = "(?:" + "|".join(re.escape(word) for word in sorted(DIGIT_WORDS, key=len, reverse=True)) + ")"
# Whole words only: no letter and no Indian vowel sign on either side.
_ONE = rf"(?<![^\W_])(?<![\u0900-\u0dff]){_WORD}(?![^\W_]|[\u0900-\u0dff])"
_GAP = r"[\s,.\-]+"
ROW = re.compile(rf"(?i){_ONE}(?:{_GAP}{_ONE}){{3,}}")
_SHORT_ROW = rf"{_ONE}(?:{_GAP}{_ONE}){{2,}}"


def short_row_after(before: str) -> re.Pattern[str]:
    """Three or more spelled digits that follow `before`: "my OTP is four five six seven"."""
    return re.compile(rf"(?i)(?P<before>{before})(?P<secret>{_SHORT_ROW})")


def spelled(words: list[str]) -> set[int]:
    """The places of a spelled-out number in a list of words, or nothing."""
    places = [i for i, word in enumerate(words) if word in DIGIT_WORDS]
    row = any(b - a == 1 and c - b == 1 for a, b, c in zip(places, places[1:], places[2:], strict=False))
    return set(places) if row or len(places) >= 4 else set()
