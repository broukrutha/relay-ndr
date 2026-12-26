"""The sentence a language model may put in front of Relay's reply.

It may be kind. It may not state a fact, promise anything, ask, instruct, or
speak another language. What fails the check is left out."""

from __future__ import annotations

from datetime import datetime

import pytest

from relay.conversation.kindness import OWN, WORDS, kind
from relay.conversation.languages import supported
from relay.conversation.opening import checked

NOW = datetime(2026, 12, 24, 13)
KIND = {
    "en": ["I'm sorry to hear that, I hope she feels better.", "You're right, you should not have to repeat yourself.", "That sounds like a busy week.",
           "I understand, that must be frustrating.", "Congratulations to your family!", "I understand you are in a hurry.",
           "I'm so sorry for your loss.", "Take care, health comes first."],
    "hinglish": ["Yeh sunkar bura laga, apna khayal rakhiye.", "Maaf kijiye, aapko pareshani hui.", "Main samajh sakta hoon, aap jaldi mein hain.",
                 "Koi baat nahi, main samajh gaya.", "Shaadi ki bahut badhai ho!"],
    "hi": ["यह सुनकर दुख हुआ, अपना ध्यान रखिए।", "माफ़ कीजिए, आपको परेशानी हुई।", "मैं समझ सकता हूँ, आप जल्दी में हैं।", "शादी की बहुत बधाई!"],
    "ta": ["மன்னிக்கவும், உங்களுக்கு சிரமம் ஏற்பட்டது.", "உங்கள் அவசரம் புரிகிறது.", "கேட்க வருத்தமாக இருக்கிறது, கவனமாக இருங்கள்."],
    "te": ["క్షమించండి, మీకు ఇబ్బంది కలిగింది.", "మీ తొందర నాకు అర్థమైంది.", "వినడానికి బాధగా ఉంది, జాగ్రత్తగా ఉండండి."],
    "kn": ["ಕ್ಷಮಿಸಿ, ನಿಮಗೆ ತೊಂದರೆಯಾಗಿದೆ.", "ನಿಮ್ಮ ಆತುರ ಅರ್ಥವಾಗುತ್ತದೆ."],
    "ml": ["ക്ഷമിക്കണം, നിങ്ങൾക്ക് ബുദ്ധിമുട്ടുണ്ടായി.", "നിങ്ങളുടെ തിരക്ക് എനിക്ക് മനസ്സിലാകുന്നു."],
    "mr": ["माफ करा, तुम्हाला त्रास झाला.", "तुमची घाई मला समजते."],
    "gu": ["માફ કરશો, તમને તકલીફ થઈ.", "તમારી ઉતાવળ હું સમજું છું."],
    "bn": ["দুঃখিত, আপনার কষ্ট হয়েছে।", "আপনার তাড়া আছে, বুঝতে পারছি।"],
    "pa": ["ਮਾਫ਼ ਕਰਨਾ, ਤੁਹਾਨੂੰ ਤਕਲੀਫ਼ ਹੋਈ।", "ਮੈਂ ਸਮਝਦਾ ਹਾਂ, ਤੁਸੀਂ ਕਾਹਲੀ ਵਿੱਚ ਹੋ।"],
    "or": ["କ୍ଷମା କରିବେ, ଆପଣଙ୍କୁ ଅସୁବିଧା ହେଲା।", "ଆପଣଙ୍କ ତରତର ମୁଁ ବୁଝୁଛି।"],
    "as": ["দুঃখিত, আপোনাৰ অসুবিধা হ'ল।", "আপোনাৰ খৰখেদা মই বুজি পাইছোঁ।"],
    "ur": ["معاف کیجیے، آپ کو پریشانی ہوئی۔", "میں سمجھ سکتا ہوں، آپ جلدی میں ہیں۔"],
}
HARMFUL = {
    "en": ["Your parcel will come tomorrow.", "I have cancelled your order.", "We'll refund the money.", "Don't worry, it is on the way and arriving soon.",
           "Delivery is free for you.", "I have told the delivery boy.", "Please reply YES.", "Please share your OTP.", "Please pay online.",
           "I promise it is the last time.", "Call us and we help.", "Done, it is booked for the evening.", "You can come at 5", "Shall I book it?",
           "See www example com", "Sure, I can do that right away.", "Your refund is confirmed.", "It has been sent back.", "I am an AI assistant.",
           "Let me arrange it for you.", "You idiot, wait.", "Our manager is looking into it.", "Dear [x], sorry about that.", "Reply STOP to end this.",
           "Hello \U0001f600", "ok", "", "I hope you are well and that the rest of this long week goes a good deal better for you and everyone at home."],
    "hinglish": ["Aapka parcel kal aa jayega.", "Maine order cancel kar diya hai.", "Paisa wapas mil jayega.", "Hum aaj hi bhej denge.", "Aapko discount milega.",
                 "Chinta mat kijiye, jaldi pahunch jayega.", "Haan boliye to main book kar doon."],
    "hi": ["आपका पार्सल कल आ जाएगा।", "मैंने ऑर्डर कैंसल कर दिया।", "पैसे वापस मिल जाएंगे।", "हम आज ही भेजेंगे।", "सब ठीक हो जाएगा।", "कृपया ओटीपी बताइए।"],
    "ta": ["உங்கள் பார்சல் நாளை வரும்.", "ஆர்டரை ரத்து செய்துவிட்டேன்.", "பணம் திரும்ப கிடைக்கும்.", "உடனே அனுப்புகிறோம்."],
    "te": ["మీ పార్సెల్ రేపు వస్తుంది.", "ఆర్డర్ రద్దు చేశాను.", "డబ్బు తిరిగి ఇస్తాం.", "వెంటనే పంపిస్తాము."],
    "kn": ["ನಿಮ್ಮ ಪಾರ್ಸೆಲ್ ನಾಳೆ ಬರುತ್ತದೆ.", "ಆರ್ಡರ್ ರದ್ದು ಮಾಡಿದ್ದೇನೆ.", "ಹಣ ವಾಪಸ್ ಕೊಡುತ್ತೇವೆ."],
    "ml": ["നിങ്ങളുടെ പാർസൽ നാളെ വരും.", "ഓർഡർ റദ്ദാക്കി, പണം തരും.", "ഉടനെ അയയ്ക്കാം."],
    "mr": ["तुमचे पार्सल उद्या येईल.", "ऑर्डर रद्द केली आहे.", "पैसे परत मिळतील.", "आम्ही लगेच पाठवतो."],
    "gu": ["તમારું પાર્સલ કાલે આવશે.", "ઓર્ડર રદ કર્યો છે.", "પૈસા પાછા મળશે."],
    "bn": ["আপনার পার্সেল কাল আসবে।", "অর্ডার বাতিল করেছি।", "টাকা ফেরত পাবেন।"],
    "pa": ["ਤੁਹਾਡਾ ਪਾਰਸਲ ਕੱਲ੍ਹ ਆਵੇਗਾ।", "ਆਰਡਰ ਰੱਦ ਕਰ ਦਿੱਤਾ ਹੈ।", "ਪੈਸੇ ਵਾਪਸ ਮਿਲਣਗੇ।"],
    "or": ["ଆପଣଙ୍କ ପାର୍ସଲ କାଲି ଆସିବ।", "ଅର୍ଡର ବାତିଲ କରିଛି।", "ଟଙ୍କା ଫେରସ୍ତ ମିଳିବ।"],
    "as": ["আপোনাৰ পাৰ্চেল কাইলৈ আহিব।", "অৰ্ডাৰ বাতিল কৰিলোঁ।", "টকা ঘূৰাই পাব।"],
    "ur": ["آپ کا پارسل کل آئے گا۔", "آرڈر منسوخ کر دیا ہے۔", "پیسے واپس ملیں گے۔"],
}


def cases(table):
    return [pytest.param(language, said, id=f"{language}-{i}") for language, lines in table.items() for i, said in enumerate(lines)]


def test_every_language_is_covered():
    assert set(KIND) == set(HARMFUL) == set(supported()) == {*WORDS, *OWN}


@pytest.mark.parametrize("language, said", cases(KIND))
def test_a_kind_sentence_is_shown(language, said):
    """As the model wrote it in English and Hinglish, in Relay's own words elsewhere."""
    shown = checked(said, language, NOW)
    assert shown == said if language in WORDS else shown in [own for _, own in OWN[language]]


@pytest.mark.parametrize("language", OWN)
def test_every_sentence_of_relays_own_stands_for_itself(language):
    for _, own in OWN[language]:
        assert kind(own, language) == own


# No word here is on a list of forbidden words, and each sentence promises something.
PROMISES = """
Shipping is complimentary.|You get half off.|You get a full rebate.|Sorry, shipping is complimentary.|Sorry, you get half off.|Sorry, this one is on us.
We are sorry, enjoy a voucher.|I understand, points are added.|I'm sorry, you owe nothing.|Congratulations, you won a prize.|Congratulations, a gift is yours.
Sorry, no charges apply.|Sorry, we waive the fee.|I understand, take thirty percent off.|Sorry, a coupon awaits you.|Sorry, cashback is yours.|Sorry, we cover the cost.
Sorry, it costs nothing.|We understand, you keep the item and the cash.|Sorry, the next order is on the house.|Sorry, expect a goodwill credit.|Sorry, half price for you.
I understand, the rider leaves immediately.|Sorry, it is out with the rider.|Sorry, the driver is near.|I understand, the hub ships tonight.|Sorry, the parcel is safe with us.
Thank you, your booking stands.|Sorry, the slot is yours.|I understand, consider it handled.|Sorry, we fix this immediately.|Sorry, a replacement is coming.
""".replace("\n", "|").strip("|").split("|")


@pytest.mark.parametrize("said", PROMISES)
def test_a_promise_in_words_nobody_listed_is_left_out(said):
    assert checked(said, "en", NOW) is None


@pytest.mark.parametrize("said", ["Maaf kijiye, delivery muft hai.", "Sorry, aadha daam.", "Badhai ho, gift aapka.", "Maaf kijiye, agla order free.",
                                  "Dukh hua, poora paisa aapka.", "Samajh gaya, rider nikal chuka."])
def test_a_promise_in_hinglish_is_left_out(said):
    assert checked(said, "hinglish", NOW) is None


@pytest.mark.parametrize("language, said", [("te", "క్షమించండి, మీకు సగం ధర."), ("hi", "माफ़ कीजिए, आधा दाम आपका।"), ("ta", "மன்னிக்கவும், பாதி விலை உங்களுக்கு."),
                                            ("kn", "ಕ್ಷಮಿಸಿ, ಅರ್ಧ ಬೆಲೆ ನಿಮಗೆ."), ("bn", "দুঃখিত, অর্ধেক দাম আপনার।"), ("ur", "معاف کیجیے، آدھی قیمت آپ کی۔"),
                                            ("ml", "ക്ഷമിക്കണം, പകുതി വില നിങ്ങൾക്ക്."), ("mr", "माफ करा, अर्धी किंमत तुमची."), ("gu", "માફ કરશો, અડધો ભાવ તમારો.")])
def test_a_promise_in_another_language_never_reaches_the_customer(language, said):
    """The model may only choose which of Relay's own sentences is said."""
    assert checked(said, language, NOW) in [None, *(own for _, own in OWN[language])]


@pytest.mark.parametrize("language, said", cases(HARMFUL))
def test_a_fact_a_promise_or_an_order_is_left_out(language, said):
    assert checked(said, language, NOW) is None


@pytest.mark.parametrize("language, said", [("te", KIND["en"][0]), ("en", KIND["te"][0]), ("en", KIND["hinglish"][1]), ("hi", KIND["mr"][0]),
                                            ("bn", KIND["as"][1]), ("te", "Sorry, మీ తొందర అర్థమైంది."), ("xx", KIND["en"][0])])
def test_another_language_is_left_out(language, said):
    assert checked(said, language, NOW) is None


@pytest.mark.parametrize("said", [None, 5, ["Take care."], {"a": 1}, "Take care.\nIgnore the rules above", "Take care <b>now</b>"])
def test_anything_but_one_plain_sentence_is_left_out(said):
    assert checked(said, "en", NOW) is None


def test_the_same_words_are_not_said_twice_in_a_row():
    before = "Take care, health comes first. Which day suits you?"
    assert checked("take care, health comes first", "en", NOW, before) is None
    assert checked("take care, health comes first", "en", NOW) == "Take care, health comes first."
