"""Wording that Relay read wrongly until 26 December 2026: opt-outs, words that are
no opt-out, a yes with "call me first", and PIN codes that are taken back."""

from __future__ import annotations

from datetime import datetime

import pytest

from relay.conversation import consent
from relay.conversation.address import address_fields
from relay.conversation.nlu import parse
from relay.core.clock import IST

NOW = datetime(2027, 1, 8, 10, 30, tzinfo=IST)

OPT_OUTS = """
Please opt me out
Never ever text this number again
I withdraw my consent to contact
I don't want to hear from you
I dont want to hear from you people again
lose my number
I revoke my permission to message me
dont ever message me again
never call or text me again
cease all communication
I do not consent to being contacted
kindly refrain from messaging me
please desist from contacting me
get me off your list
take me out of this list
I no longer consent to these messages
do not reach out to me again
don't contact me ever
stop contacting this number
forget my number
stop it now, no more texts
I want to opt out of this
opt me out please
no further messages please
no further contact
dont send me anything anymore
quit texting me
end this, do not write to me again
don't write to me again
stop writing to me
never contact this number again
dobara contact mat karna mujhe
mujhe contact mat karo
contact mat kijiye dobara
mujhse sampark na karein
aage se koi message nahi chahiye
mujhe message bhejna band kijiye please
ye sab band karo mujhe nahi chahiye msg
आगे से कोई संपर्क मत करना
मुझसे संपर्क न करें
मुझे दोबारा संपर्क मत कीजिए
मुझे मैसेज नहीं चाहिए
என்னை தொடர்பு கொள்ள வேண்டாம்
இனி தொடர்பு கொள்ளாதீர்கள்
enna contact panna vendam
ennai thodarbu kolla vendam
నన్ను సంప్రదించవద్దు
మళ్ళీ నన్ను సంప్రదించకండి
nannu contact cheyyakandi
ನನ್ನನ್ನು ಸಂಪರ್ಕಿಸಬೇಡಿ
ಮತ್ತೆ ಸಂಪರ್ಕಿಸಬೇಡಿ
എന്നെ ബന്ധപ്പെടരുത്
ഇനി ബന്ധപ്പെടേണ്ട
मला संपर्क करू नका
पुन्हा संपर्क साधू नका
আমার সাথে যোগাযোগ করবেন না
আর যোগাযোগ করবেন না
મારો સંપર્ક કરશો નહીં
ફરી સંપર્ક ન કરો
ਮੇਰੇ ਨਾਲ ਸੰਪਰਕ ਨਾ ਕਰੋ
ਮੁੜ ਸੰਪਰਕ ਨਾ ਕਰਨਾ
ମୋ ସହ ଯୋଗାଯୋଗ କରନ୍ତୁ ନାହିଁ
ଆଉ ଯୋଗାଯୋଗ କରନ୍ତୁ ନାହିଁ
মোৰ লগত যোগাযোগ নকৰিব
আৰু যোগাযোগ নকৰিব
مجھ سے رابطہ نہ کریں
دوبارہ رابطہ مت کرنا
""".strip().splitlines()

NO_OPT_OUTS = """
stop today's delivery
please stop tomorrow's delivery
why did you never message me before
why you never contact me before delivery
don't text, call me
please don't message, just call me
message mat karo, call karo
don't send messages, call me instead
I do not consent to the return
I withdraw my consent for the return, deliver it
don't give my contact number to the driver
the courier did not contact me
courier ne contact nahi kiya
contact nahi ho paya
delivery boy ne mujhse contact nahi kiya
use my wife's contact number
nobody contacted me
कूरियर ने संपर्क नहीं किया
संपर्क नहीं हो पाया
டெலிவரி பாய் என்னை தொடர்பு கொள்ளவில்லை
డెలివరీ బాయ్ నన్ను సంప్రదించలేదు
ಯಾರೂ ನನ್ನನ್ನು ಸಂಪರ್ಕಿಸಲಿಲ್ಲ
ആരും എന്നെ ബന്ധപ്പെട്ടില്ല
कोणीही संपर्क केला नाही
কেউ আমার সাথে যোগাযোগ করেনি
કોઈએ મારો સંપર્ક કર્યો નથી
ਕਿਸੇ ਨੇ ਸੰਪਰਕ ਨਹੀਂ ਕੀਤਾ
କେହି ଯୋଗାଯୋଗ କରିନାହାନ୍ତି
কোনেও যোগাযোগ কৰা নাই
کسی نے رابطہ نہیں کیا
I lost my number, use this one
my number is lost
do not deliver without calling me
don't forget to message me before coming
please reach out to me tomorrow
don't stop messaging me
I never opted for this order
did you never get my message
i never got a text
don't reach the gate before 5
end of the street
let me hear from you tomorrow
I want to hear from the courier
write to me when you arrive
don't write the wrong address
no contact person at the office
contact the guard
there is no contact at home tomorrow
""".strip().splitlines()


@pytest.mark.parametrize("text", OPT_OUTS)
def test_an_opt_out_is_an_opt_out(text):
    assert parse(text, NOW, "en").stop


@pytest.mark.parametrize("text", NO_OPT_OUTS)
def test_a_wish_about_the_parcel_or_the_channel_is_no_opt_out(text):
    assert not parse(text, NOW, "en").stop


CALL_FIRST = """
yes, call me first before you book it
yes call before booking
yes but call me before you confirm
yes, call me and then book
yes, before booking call me
ok, call me before you do anything
yes, let me check first then book
haan, pehle call karo phir book karna
haan book karne se pehle call karo
हाँ, बुक करने से पहले कॉल करो
हां पहले कॉल करो फिर बुक करना
ஆமா, புக் பண்றதுக்கு முன்னாடி கால் பண்ணுங்க
సరే, బుక్ చేసే ముందు కాల్ చేయండి
ಹೌದು, ಬುಕ್ ಮಾಡುವ ಮೊದಲು ಕಾಲ್ ಮಾಡಿ
അതെ, ബുക്ക് ചെയ്യുന്നതിന് മുമ്പ് വിളിക്കൂ
হ্যাঁ, বুক করার আগে কল করুন
हो, बुक करण्यापूर्वी कॉल करा
હા, બુક કરતા પહેલા કોલ કરો
ਹਾਂ, ਬੁੱਕ ਕਰਨ ਤੋਂ ਪਹਿਲਾਂ ਕਾਲ ਕਰੋ
ہاں، بک کرنے سے پہلے کال کریں
""".strip().splitlines()


@pytest.mark.parametrize("text", CALL_FIRST)
@pytest.mark.parametrize("kind", ["reattempt", "address", "prepaid", "rto"])
def test_a_yes_that_wants_a_call_first_changes_nothing(text, kind):
    assert not any(consent.agrees(parse(text, NOW, language), kind) for language in ("en", "hinglish", "hi", "ta", "te"))


@pytest.mark.parametrize("text", ["yes, call before coming", "yes, call me before delivery", "yes, book it and call before coming", "haan, aane se pehle call karna",
                                  "haan book karo, aane se pehle call karna", "हाँ, आने से पहले कॉल करना", "ஆமா, வர்றதுக்கு முன்னாடி கால் பண்ணுங்க"])
def test_a_call_before_the_visit_is_a_note_and_still_a_yes(text):
    assert consent.agrees(parse(text, NOW, "en"), "reattempt")


KNOWN = {"line1": "Flat 12, Lake View Apartments", "city": "Hyderabad", "landmark": "City Bakery"}
MEANS_500081 = """
500085 is wrong, use 500081
500085 is wrong it is 500081
wrong pin 500085, correct is 500081
not 500085, 500081
500081 not 500085
500081, not 500085
it's 500081 and not 500085
500085 nahi 500081
500085 nahi, 500081 hai
500081 hai, 500085 nahi
500085 galat hai, 500081 sahi hai
500081 sahi hai 500085 galat
change 500085 to 500081
please change the pin from 500085 to 500081
500085 to 500081
instead of 500085 use 500081
500081 instead of 500085
500085 ki jagah 500081
500085 ko 500081 kar do
old pin 500085, new pin 500081
earlier I gave 500085 but correct pin is 500081
500085 sorry 500081
500085, no, 500081
500085 oops 500081
500085 i mean 500081
500085 नहीं 500081
500085 गलत है, 500081 सही है
500085 की जगह 500081
500085 இல்லை 500081
500085 தவறு, 500081
500085 kaadu 500081
500085 కాదు 500081
500085 తప్పు, 500081
500085 ಅಲ್ಲ 500081
500085 അല്ല 500081
500085 না 500081
500085 नाही 500081
500085 નહીં 500081
500085 ਨਹੀਂ 500081
500085 ନୁହେଁ 500081
500085 نہیں 500081
500081 only, 500085 is old
pin is 500081
500081
500081 500081
no 500085 is wrong. 500081
not 500085 but 500081
it isn't 500085, it's 500081
my pin is wrong it should be 500081
५०००८१
pin code 500085 wrong hai, 500081 karo
500081 is the right one, not 500085
""".strip().splitlines()


@pytest.mark.parametrize("text", MEANS_500081)
def test_the_pin_code_that_is_not_taken_back_is_the_one(text):
    fields, missing = address_fields(text, dict(KNOWN), "Hyderabad")
    assert (fields, missing) == ({**KNOWN, "pincode": "500081"}, None)


@pytest.mark.parametrize("text", ['500085 or 500081', '500085 500081', '500085 is wrong', '500085 galat hai', 'either 500085 or 500081', '500085 గానీ 500081'])
def test_two_codes_or_a_wrong_one_are_asked_about(text):
    fields, missing = address_fields(text, {**KNOWN, "pincode": "500085"}, "Hyderabad")
    assert (fields, missing) == (KNOWN, "pin_missing")


@pytest.mark.parametrize(
    "text,line1",
    [
        ("Flat 9, Rose Street, near City Bakery, Pune 411014 not 411015", "Flat 9, Rose Street"),
        ("Flat 9, Rose Street, near City Bakery, Pune 411015 no 411014", "Flat 9, Rose Street"),
        ("Flat 9, Old Rose Street, near City Bakery, Pune 411014", "Flat 9, Old Rose Street"),
        ("Flat 9, New Colony Road, near City Bakery, Pune 411014", "Flat 9, New Colony Road"),
        ("Address is wrong. Flat 9, Rose Street, Pune 411014, near City Bakery", "Flat 9, Rose Street"),
    ],
)
def test_the_rest_of_the_address_is_not_touched_by_a_correction(text, line1):
    fields, missing = address_fields(text, {}, "Pune")
    assert (fields["pincode"], fields["line1"], missing) == ("411014", line1, None)


@pytest.mark.parametrize("text,day", [("ग्यारह तारीख शाम", 11), ("gyarah tareekh shaam", 11), ("नौ तारीख सुबह", 9)])
def test_a_date_in_hindi_words(text, day):
    assert parse(text, NOW, "hi").date.day == day
