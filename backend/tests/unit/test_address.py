"""Reading an address correction: what is kept, what is asked for.

Synthetic addresses only. Every field that reaches the TMS is first read back
to the customer (tests/integration/test_recovery.py)."""

from __future__ import annotations

import time

import pytest

from relay.conversation.address import address_fields, kept_fields

COMPLETE = {"city": "Testpur", "pincode": "560034", "landmark": "Star Bakery"}


@pytest.mark.parametrize(
    "text",
    [
        "Flat 12, Rose Lane, near Star Bakery, 560034",
        "Flat 12, Rose Lane, Star Bakery ke paas, 560034",
        "Flat 12, Rose Lane, Star Bakery के पास, पिन ५६००३४",  # Hindi digits
        "Flat 12, Rose Lane, Star Bakery அருகில், பின் ௫௬௦௦௩௪",  # Tamil digits
        "Flat 12, Rose Lane, near Star Bakery, ౫౬౦౦౩౪",  # Telugu digits
        "Flat 12, Rose Lane, near Star Bakery, ৫৬০০৩৪",  # Bengali digits
        "Flat 12, Rose Lane, near Star Bakery, ۵۶۰۰۳۴",  # Urdu digits
    ],
)
def test_a_complete_address_in_one_message(text):
    fields, missing = address_fields(text, {}, "Testpur")
    assert missing is None
    assert fields == {"line1": "Flat 12, Rose Lane", **COMPLETE}


@pytest.mark.parametrize("pin", ["56003", "५६००३", "௫௬௦௦௩", "5600345"])
def test_a_wrong_length_pin_is_asked_for_again(pin):
    fields, missing = address_fields(f"Flat 12, Rose Lane, near Star Bakery, PIN {pin}", {}, "Testpur")
    assert missing == "pin" and "pincode" not in fields


def test_only_what_is_missing_is_asked_for():
    assert address_fields("Flat 12, Rose Lane, near Star Bakery", {}, "Testpur")[1] == "pin_missing"
    assert address_fields("Flat 12, Rose Lane, 560034", {}, "Testpur")[1] == "landmark"
    assert address_fields("Rose Lane, near Star Bakery, 560034", {}, "Testpur")[1] == "house"
    assert address_fields("Flat 12, Rose Lane, near Star Bakery, 560034", {}, None)[1] == "city"


def test_the_pieces_may_come_one_at_a_time():
    fields, missing = address_fields("Rose Lane, 560034", {}, "Testpur")
    assert missing == "house"
    fields, missing = address_fields("मकान नंबर १२", fields, None)
    assert missing == "landmark"
    fields, missing = address_fields("near Star Bakery", fields, None)
    assert missing is None and fields["pincode"] == "560034" and "Rose Lane" in fields["line1"]


def test_an_unknown_city_is_asked_for_on_its_own():
    """No city on the NDR: ask only for the city, then take the short answer."""
    fields, missing = address_fields("Flat 9, Example Road, near Central Park, 560001", {}, None)
    assert missing == "city" and fields["line1"] == "Flat 9, Example Road"
    fields, missing = address_fields("Bengaluru", fields, None)
    assert missing is None and fields["city"] == "Bengaluru" and fields["pincode"] == "560001"


# Found by the conversation fuzzer: while Relay was collecting an address,
# timing and payment talk ("deliver on the 12th, no cash at home, send the
# link") was kept as the street and echoed back in the confirmation.
@pytest.mark.parametrize(
    "text",
    [
        "kal subah",
        "12 tareekh ko subah bhejna, ghar pe cash nahi, online pay kar dunga, link bhej do",
        "send me the OTP for the payment",
        "tomorrow evening please",
        "why so late?",
        "कल सुबह भेज दो",
        "நாளை காலை அனுப்புங்க",
    ],
)
def test_timing_and_payment_talk_is_not_read_as_an_address(text):
    fields, _ = address_fields(text, {}, "Testpur")
    assert set(fields) == {"city"}


@pytest.mark.parametrize(
    "text,line1",
    [
        ("Flat 3, deliver kal subah", "Flat 3"),
        ("Flat 7, Link Road, Malad West", "Flat 7, Link Road, Malad West"),  # "link" inside a street name
        ("Morning Star Apartments, 4th floor, 560034", "Morning Star Apartments, 4th floor"),
        ("कलकत्ता रोड, मकान 5", "कलकत्ता रोड, मकान 5"),  # "कल" only as a whole word
        ("deliver to Flat 12B, Test Lane 4, 560034", "Flat 12B, Test Lane 4"),
        ("call me on +91 98123 45678, flat 3, rose apartments, 560034", "flat 3, rose apartments"),
    ],
)
def test_address_clauses_survive_next_to_other_talk(text, line1):
    fields, _ = address_fields(text, {}, "Testpur")
    assert fields["line1"] == line1


@pytest.mark.parametrize("city", ["City: New Delhi", "शहर: नई दिल्ली", "நகரம்: சென்னை", "నగరం: హైదరాబాద్"])
def test_labelled_city_replaces_stale_city_without_changing_street(city):
    fields, missing = address_fields(f"Flat 7, City Road, near Test Park, {city}, 110042", {}, "Oldtown")
    assert missing is None
    assert fields["city"] == city.split(": ")[1]
    assert fields["line1"] == "Flat 7, City Road"
    assert fields["landmark"] == "Test Park"


def test_city_correction_after_address_preserves_other_fields():
    old = {**COMPLETE, "line1": "Flat 2, City Road"}
    fields, missing = address_fields("City: New Town", old, old["city"])
    assert missing is None
    assert fields == {**old, "city": "New Town"}


@pytest.mark.parametrize(
    "text",
    [
        "wrong address", "my address is wrong", "one minute", "sure", "galat address", "pata galat hai", "पता गलत है", "తప్పు అడ్రస్",
        "முகவரி தவறு", "house number is wrong", "I have shifted",
    ],
)  # fmt: skip
def test_talk_about_the_address_is_never_part_of_it(text):
    fields, missing = address_fields(text, {}, "Testpur")
    assert (fields, missing) == ({"city": "Testpur"}, "address")
    known = {"city": "Testpur", "line1": "Flat 12, Rose Lane", "pincode": "560034"}
    assert address_fields(text, known, "Testpur") == (known, "landmark")


@pytest.mark.parametrize("place", ["MG Road", "Shanti Niketan", "Koramangala", "Green Residency"])
def test_a_place_without_a_number_is_kept_as_the_street(place):
    assert address_fields(place, {}, "Testpur")[0]["street"] == place


@pytest.mark.parametrize("landmark", ["bus stop", "post office", "old market", "city mall", "water tank"])
def test_ordinary_words_can_name_a_landmark(landmark):
    known = {"city": "Testpur", "line1": "Flat 12, Rose Lane", "pincode": "560034"}
    assert address_fields(landmark, known, "Testpur") == ({**known, "landmark": landmark}, None)


def test_a_flat_number_before_it_is_in_is_kept():
    fields, missing = address_fields("flat 3, it is in Rose Lane, near Star Bakery, 560034", {}, "Testpur")
    assert missing is None and fields["line1"] == "flat 3, Rose Lane"
    assert address_fields("its in Rose Lane", {}, "Testpur")[0]["street"] == "Rose Lane"


# Found on the live site (25 December): of 188 ways to name a landmark in the 14
# languages, only 60 were read, so Relay kept asking for one that was there.
SIDES = {
    "Flat 7, Rose Apartments, {}, 500034": [
        "opposite City Hospital", "behind City Hospital", "beside City Hospital", "next to City Hospital", "in front of City Hospital",
        "above Canara Bank", "right opposite City Hospital", "City Hospital opposite la", "City Hospital ke saamne", "City Hospital ke peeche",
        "City Hospital ke bagal mein", "City Hospital ke theek saamne", "City Hospital pinnadi", "City Hospital edhire", "City Hospital eduruga",
        "City Hospital venuka", "City Hospital hinde", "City Hospital ethirvasham", "City Hospital samor", "City Hospital er samne",
        "City Hospital ni same", "City Hospital de samne",
    ],
    "फ्लैट 7, रोज़ अपार्टमेंट, {}, 500034": ["सिटी हॉस्पिटल के सामने", "सिटी हॉस्पिटल के पीछे", "सिटी हॉस्पिटल के ठीक सामने", "सिटी हॉस्पिटलसमोर"],
    "பிளாட் 7, ரோஸ் தெரு, {}, 500034": ["சிட்டி மருத்துவமனை எதிரில்", "சிட்டி மருத்துவமனைக்கு பின்னால்", "சிட்டி மருத்துவமனை மேலே"],
    "ఫ్లాట్ 7, రోజ్ వీధి, {}, 500034": ["సిటీ హాస్పిటల్ ఎదురుగా", "సిటీ హాస్పిటల్ వెనకాల"],
    "ಫ್ಲಾಟ್ 7, ರೋಸ್ ರಸ್ತೆ, {}, 500034": ["ಸಿಟಿ ಆಸ್ಪತ್ರೆ ಎದುರು", "ಸಿಟಿ ಆಸ್ಪತ್ರೆ ಹಿಂದೆ"],
    "ഫ്ലാറ്റ് 7, റോസ് റോഡ്, {}, 500034": ["സിറ്റി ഹോസ്പിറ്റലിന് പിന്നിൽ", "സിറ്റി ഹോസ്പിറ്റലിന് എതിർവശം"],
    "ফ্ল্যাট 7, রোজ রোড, {}, 500034": ["সিটি হাসপাতালের উল্টো দিকে", "সিটি হাসপাতালের পেছনে"],
    "ફ્લેટ 7, રોઝ રોડ, {}, 500034": ["સિટી હોસ્પિટલની સામે", "સિટી હોસ્પિટલની પાછળ"],
    "ਫਲੈਟ 7, ਰੋਜ਼ ਰੋਡ, {}, 500034": ["ਸਿਟੀ ਹਸਪਤਾਲ ਦੇ ਸਾਹਮਣੇ", "ਸਿਟੀ ਹਸਪਤਾਲ ਦੇ ਪਿੱਛੇ"],
    "ଫ୍ଲାଟ 7, ରୋଜ୍ ରୋଡ, {}, 500034": ["ସିଟି ହସ୍ପିଟାଲ ସାମ୍ନା", "ସିଟି ହସ୍ପିଟାଲ ପଛରେ"],
    "ফ্লেট 7, ৰোজ ৰোড, {}, 500034": ["চিটি হস্পিতালৰ সন্মুখত", "চিটি হস্পিতালৰ পিছফালে"],
    "فلیٹ 7، روز روڈ، {}، 500034": ["سٹی ہسپتال کے سامنے", "سٹی ہسپتال کے پیچھے"],
}  # fmt: skip


@pytest.mark.parametrize(("frame", "landmark"), [(frame, one) for frame, many in SIDES.items() for one in many])
def test_the_side_of_a_landmark_is_read_and_kept(frame, landmark):
    """ "Behind" and "opposite" tell the courier where to look, so they are not dropped."""
    fields, missing = address_fields(frame.format(landmark), {}, "Testpur")
    assert missing is None and fields["landmark"] == landmark
    assert "7" in fields["line1"] and landmark not in fields["line1"]
    known = {"city": "Testpur", "line1": "Flat 12, Rose Lane", "pincode": "560034"}
    assert address_fields(landmark, known, "Testpur") == ({**known, "landmark": landmark}, None)


@pytest.mark.parametrize(
    "landmark",
    ["Star Bakery ke nazdeek", "Star Bakery pakkathula", "Star Bakery daggara", "Star Bakery hattira", "Star Bakery aduthu", "Star Bakery javal",
     "Star Bakery er kache", "Star Bakery ni najik", "Star Bakery de kol", "nearby Star Bakery", "nr. Star Bakery", "Star Bakery is the landmark",
     "landmark is near Star Bakery", "Star Bakery nearby"],
)  # fmt: skip
def test_near_is_dropped_in_every_language(landmark):
    assert address_fields(f"Flat 12, Rose Lane, {landmark}, 560034", {}, "Testpur") == ({"line1": "Flat 12, Rose Lane", **COMPLETE}, None)


@pytest.mark.parametrize(
    ("text", "line1", "landmark"),
    [
        ("flat 7 rose apartments city hospital ke saamne testpur 560034", "flat 7 rose apartments", "city hospital ke saamne"),
        ("flat 12 rose lane star bakery ke paas 560034", "flat 12 rose lane", "star bakery"),
        ("house no 5 gandhi nagar behind old temple pin 560034", "house no 5 gandhi nagar", "behind old temple"),
        ("मकान नंबर 5 गांधी नगर पुराने मंदिर के पास 560034", "मकान नंबर 5 गांधी नगर", "पुराने मंदिर"),
        ("ఫ్లాట్ 7 గాంధీ నగర్ సిటీ హాస్పిటల్ ఎదురుగా 560034", "ఫ్లాట్ 7 గాంధీ నగర్", "సిటీ హాస్పిటల్ ఎదురుగా"),
        ("Flat 7, Rose Apartments. Opp. City Hospital. 560034", "Flat 7, Rose Apartments", "Opp City Hospital"),
    ],
)
def test_an_address_without_commas(text, line1, landmark):
    fields, missing = address_fields(text, {}, "Testpur")
    assert (fields["line1"], fields["landmark"], missing) == (line1, landmark, None)


@pytest.mark.parametrize("text", ["opposite", "ke paas", "landmark nahi hai", "nothing nearby", "mere paas nahi hai", "कोई नहीं है पास में"])
def test_a_side_without_a_place_is_no_landmark(text):
    known = {"city": "Testpur", "line1": "Flat 12, Rose Lane", "pincode": "560034"}
    assert address_fields(text, known, "Testpur") == (known, "landmark")


def test_a_numbered_landmark_never_replaces_the_house():
    known = {"city": "Testpur", "line1": "Flat 12, Rose Lane", "pincode": "560034"}
    fields, _ = address_fields("gate no 4, SBI ke paas", known, "Testpur")
    assert fields == {**known, "landmark": "gate no 4, SBI"}


@pytest.mark.parametrize("piece", ["x ", "1 ", "12 ", "a1 ", "no 1 ", "is hai near ", "just right ", "yes ok ", "12 MG Road is wrong, ", "come to 12 Rose Lane, "])
def test_a_long_message_is_read_quickly(piece):
    """It took up to 3.5 seconds: a search from every letter of the message."""
    began = time.perf_counter()
    address_fields((piece * 4000)[:4000], {}, "Testpur")
    assert time.perf_counter() - began < 0.5


@pytest.mark.parametrize(
    "city, text",
    [
        ("पुणे", "फ्लैट 7, रोज़ अपार्टमेंट, सिटी हॉस्पिटल के सामने, पुणे 411014"),
        ("புனே", "பிளாட் 7, ரோஸ் அபார்ட்மெண்ட்ஸ், சிட்டி மருத்துவமனை எதிரில், புனே 411014"),
        ("పుణె", "ఫ్లాట్ 7, రోజ్ అపార్ట్‌మెంట్స్, సిటీ హాస్పిటల్ ఎదురుగా, పుణె 411014"),
        ("ಪುಣೆ", "ಫ್ಲಾಟ್ 7, ರೋಸ್ ಅಪಾರ್ಟ್‌ಮೆಂಟ್ಸ್, ಸಿಟಿ ಆಸ್ಪತ್ರೆ ಎದುರು, ಪುಣೆ 411014"),
        ("പൂനെ", "ഫ്ലാറ്റ് 7, റോസ് അപ്പാർട്ട്മെന്റ്സ്, സിറ്റി ഹോസ്പിറ്റലിന് എതിർവശം, പൂനെ 411014"),
        ("পুনে", "ফ্ল্যাট 7, রোজ অ্যাপার্টমেন্ট, সিটি হাসপাতালের উল্টোদিকে, পুনে 411014"),
        ("પુણે", "ફ્લેટ 7, રોઝ એપાર્ટમેન્ટ, સિટી હોસ્પિટલ સામે, પુણે 411014"),
        ("ਪੁਣੇ", "ਫਲੈਟ 7, ਰੋਜ਼ ਅਪਾਰਟਮੈਂਟ, ਸਿਟੀ ਹਸਪਤਾਲ ਦੇ ਸਾਹਮਣੇ, ਪੁਣੇ 411014"),
        ("ପୁଣେ", "ଫ୍ଲାଟ 7, ରୋଜ୍ ଆପାର୍ଟମେଣ୍ଟ, ସିଟି ହସ୍ପିଟାଲ ସାମ୍ନା, ପୁଣେ 411014"),
        ("پونے", "فلیٹ 7، روز اپارٹمنٹس، سٹی ہسپتال کے سامنے، پونے 411014"),
        ("Pune", "Flat 7, Rose Apartments, opposite City Hospital Pune 411014"),
        ("pune", "flat 7 rose apartments opposite city hospital pune - 411014"),
        ("New Delhi", "House 4, Test Street, near Star Bakery, New Delhi - 110092"),
    ],
)
def test_a_large_city_is_the_city_in_every_script(city, text):
    """The order says Mumbai. The street keeps no city name, and Mumbai is gone."""
    fields, missing = address_fields(text, {}, "Mumbai")
    assert missing is None and fields["city"] == city, fields
    assert city not in fields["line1"] and not fields["landmark"].endswith(city), fields


@pytest.mark.parametrize(
    "pin, home, city",
    [
        ("411014", "Mumbai", "Pune"),  # another large city
        ("560034", "पुणे", "Bengaluru"),
        ("400053", "Mumbai", "Mumbai"),
        ("421301", "Mumbai", "Mumbai"),  # not a PIN code of one city alone
        ("201301", "Delhi", "Delhi"),
        ("411014", "Testpur", "Testpur"),  # a place this list does not know
    ],
)
def test_a_new_pin_code_corrects_the_city_nobody_named(pin, home, city):
    fields, _ = address_fields(f"Flat 7, Rose Lane, near Star Bakery, {pin}", {}, home)
    assert fields["city"] == city and fields["line1"] == "Flat 7, Rose Lane"


def test_a_named_city_is_never_overruled():
    assert address_fields("Flat 7, Rose Lane, near Star Bakery, Mumbai, 411014", {}, "Mumbai")[0]["city"] == "Mumbai"
    assert address_fields("Flat 7, Rose Lane, near Star Bakery, city: Testpur, 411014", {}, "Mumbai")[0]["city"] == "Testpur"


def test_a_landmark_named_after_a_city_stays_whole():
    fields, _ = address_fields("Flat 7, Rose Lane, near Bank of Baroda 390001", {}, "Vadodara")
    assert fields["landmark"] == "Bank of Baroda" and fields["city"] == "Vadodara"


# (as typed, the street line, the landmark, the city): labels and politeness belong to neither.
AS_TYPED = [
    ("Flat 9, Rose Villa, near SBI bank, pin code is 411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Flat 9, Rose Villa, near SBI bank, my pin code is 411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Flat 9, Rose Villa, near SBI bank and the pin code is 411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Flat 9, Rose Villa, near SBI bank, Pin code number is 411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Flat 9, Rose Villa, near SBI bank, 411014 is my pin code", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Flat 9, Rose Villa, near SBI bank, pincode - 411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Flat 9, Rose Villa, near SBI bank, mera pin code 411014 hai", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Flat 9, Rose Villa, SBI bank ke paas, pin code hai 411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Flat 9, Rose Villa, near SBI bank, मेरा पिन कोड 411014 है", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("फ्लैट 9, रोज़ विला, स्टेट बैंक के पास, पिन कोड है 411014", "फ्लैट 9, रोज़ विला", "स्टेट बैंक", "Pune"),
    ("பிளாட் 9, ரோஸ் வில்லா, ஸ்டேட் பேங்க் பக்கத்துல, என் பின்கோடு 411014", "பிளாட் 9, ரோஸ் வில்லா", "ஸ்டேட் பேங்க்", "Pune"),
    ("My pin code is 411014, flat 9, Rose Villa, near SBI bank", "flat 9, Rose Villa", "SBI bank", "Pune"),
    ("House number is 9, Rose Villa, near SBI bank, pin code is 411014", "House number 9, Rose Villa", "SBI bank", "Pune"),
    ("My house number is 9, street is MG Road, landmark is SBI bank, pin code is 411014", "house number 9, MG Road", "SBI bank", "Pune"),
    ("My flat number is 9, building name is Rose Villa, landmark SBI bank and pin 411014", "flat number 9, Rose Villa", "SBI bank", "Pune"),
    ("House no 9, street MG Road, landmark: SBI bank, city Pune, pin: 411014", "House no 9, street MG Road", "SBI bank", "Pune"),
    ("Flat no: 9, Building: Rose Villa, Street: MG Road, Landmark: SBI bank, City: Pune, Pincode: 411014", "Flat no 9, Rose Villa, MG Road", "SBI bank", "Pune"),
    ("flat 9 rose villa near sbi bank pune 411014 please deliver here", "flat 9 rose villa", "sbi bank", "Pune"),
    ("flat 9 rose villa near sbi bank pune 411014 thanks", "flat 9 rose villa", "sbi bank", "Pune"),
    ("I stay at flat 9, Rose Villa which is near SBI bank, pin 411014", "flat 9, Rose Villa", "SBI bank", "Pune"),
    ("mera ghar flat 9, rose villa mein hai, sbi bank ke paas, pin 411014", "flat 9, rose villa", "sbi bank", "Pune"),
    ("Flat 9\nRose Villa\nMG Road\nNear SBI bank\nPune 411014", "Flat 9, Rose Villa, MG Road", "SBI bank", "Pune"),
    ("#9, Rose Villa, MG Road, near SBI bank, Pune - 411014", "#9, Rose Villa, MG Road", "SBI bank", "Pune"),
    ("B-204, Sunrise Apartments, Baner Road, opp. SBI bank, Pune 411045", "B-204, Sunrise Apartments, Baner Road", "opp SBI bank", "Pune"),
    ("204/B Sunrise Apartments Baner Road opposite SBI bank Pune 411045", "204/B Sunrise Apartments Baner Road", "opposite SBI bank", "Pune"),
    ("Naya address: B 204, Sunrise Apartments, SBI bank ke saamne, Pune, 411045", "B 204, Sunrise Apartments", "SBI bank ke saamne", "Pune"),
    ("mera naya address hai B 204 Sunrise Apartments, SBI bank ke saamne, Pune 411045", "B 204 Sunrise Apartments", "SBI bank ke saamne", "Pune"),
    ("नया पता: मकान नंबर 12, गांधी नगर, शिव मंदिर के पास, पिन 411045", "मकान नंबर 12, गांधी नगर", "शिव मंदिर", "Pune"),
    ("मेरा नया पता है मकान नंबर 12, गांधी नगर, शिव मंदिर के पास, पिन 411045", "मकान नंबर 12, गांधी नगर", "शिव मंदिर", "Pune"),
    ("என் புது முகவரி 12, காந்தி நகர், முருகன் கோவில் அருகில், 411045", "12, காந்தி நகர்", "முருகன் கோவில்", "Pune"),
    ("புது அட்ரஸ்: கதவு எண் 12, காந்தி தெரு, முருகன் கோவில் பக்கத்துல, 411045", "கதவு எண் 12, காந்தி தெரு", "முருகன் கோவில்", "Pune"),
    ("door no 12, Gandhi street, Murugan kovil pakkathula, Chennai 600017", "door no 12, Gandhi street", "Murugan kovil", "Chennai"),
    ("It's flat 9 in Rose Villa, near SBI bank, Pune 411014", "flat 9 in Rose Villa", "SBI bank", "Pune"),
    ("Please use this address: flat 9, Rose Villa, near SBI bank, Pune 411014", "flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Deliver to flat 9, Rose Villa, near SBI bank, Pune 411014", "flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Correct address is 12 MG Road, near SBI bank, Pune 411014", "12 MG Road", "SBI bank", "Pune"),
    ("the address should be 12 MG Road, near SBI bank, Pune 411014", "12 MG Road", "SBI bank", "Pune"),
    ("we have shifted to 12 MG Road, near SBI bank, Pune 411014", "12 MG Road", "SBI bank", "Pune"),
    ("my new address is 12 MG Road, near SBI bank, Pune 411014", "12 MG Road", "SBI bank", "Pune"),
    ("12 MG Road near SBI bank Pune 411014", "12 MG Road", "SBI bank", "Pune"),
    ("hno 12 gandhi nagar shiv mandir ke paas pune 411014", "hno 12 gandhi nagar", "shiv mandir", "Pune"),
    ("House 12, 2nd floor, Gandhi Nagar, near Shiv Mandir, Pune 411014, phone 9876543210", "House 12, 2nd floor, Gandhi Nagar", "Shiv Mandir", "Pune"),
    ("Flat 9, Rose Villa, near SBI bank, Pune, Maharashtra 411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Flat 9, Rose Villa, near SBI bank, Pune, Maharashtra, India - 411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Flat 9,Rose Villa,near SBI bank,Pune,411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("flat9 rose villa near sbi bank 411014", "flat9 rose villa", "sbi bank", "Pune"),
    ("FLAT 9, ROSE VILLA, NEAR SBI BANK, PUNE 411014", "FLAT 9, ROSE VILLA", "SBI BANK", "Pune"),
    ("Flat 9, Rose Villa (near SBI bank), Pune 411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Address is: Flat 9, Rose Villa, landmark - SBI bank, pincode - 411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("Flat 9, Rose Villa, landmark is SBI bank, 411014", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("9 Rose Villa, MG Road. SBI bank is nearby. 411014", "9 Rose Villa, MG Road", "SBI bank", "Pune"),
    ("ok my address is Flat 9, Rose Villa, near SBI bank, Pune 411014 ok", "Flat 9, Rose Villa", "SBI bank", "Pune"),
    ("bhai mera ghar B-14 Shanti Nagar me hai, hanuman mandir ke paas, pin 411014", "B-14 Shanti Nagar", "hanuman mandir", "Pune"),
    ("ghar no 14 hai, shanti nagar, hanuman mandir ke paas, pin code 411014 h", "ghar no 14, shanti nagar", "hanuman mandir", "Pune"),
    ("sahi pata ye hai - makan no 14, shanti nagar, hanuman mandir ke pass, 411014", "makan no 14, shanti nagar", "hanuman mandir", "Pune"),
    ("address wrong hai bhai, 14 Shanti Nagar, Hanuman Mandir ke saamne, pincode 411014 hai", "14 Shanti Nagar", "Hanuman Mandir ke saamne", "Pune"),
    ("bhaiya address likho: 14/2 Shanti Nagar, near Hanuman mandir, Pune 411014", "14/2 Shanti Nagar", "Hanuman mandir", "Pune"),
    ("मेरा पता है 14 शांति नगर, हनुमान मंदिर के पास, पिन 411014", "14 शांति नगर", "हनुमान मंदिर", "Pune"),
    ("सही पता लिखिए, फ्लैट 302, सनराइज़ अपार्टमेंट, एसबीआई बैंक के सामने, 411014", "फ्लैट 302, सनराइज़ अपार्टमेंट", "एसबीआई बैंक के सामने", "Pune"),
    ("हम बी-14 शांति नगर में रहते हैं, हनुमान मंदिर के पास, 411014", "बी-14 शांति नगर", "हनुमान मंदिर", "Pune"),
    ("कृपया नया पता नोट करें: 14 शांति नगर, लैंडमार्क हनुमान मंदिर, पिन 411014", "14 शांति नगर", "हनुमान मंदिर", "Pune"),
    ("அட்ரஸ் தப்பு, சரியான அட்ரஸ் 14 சாந்தி நகர், முருகன் கோவில் அருகில், 411014", "14 சாந்தி நகர்", "முருகன் கோவில்", "Pune"),
    ("நான் 14, சாந்தி நகர்ல இருக்கேன், முருகன் கோவில் பக்கத்துல, 411014", "14, சாந்தி நகர்", "முருகன் கோவில்", "Pune"),
    ("புது முகவரி: பிளாட் 302, சன்ரைஸ் அபார்ட்மெண்ட்ஸ், லேண்ட்மார்க் எஸ்பிஐ பேங்க், 411014", "பிளாட் 302, சன்ரைஸ் அபார்ட்மெண்ட்ஸ்", "எஸ்பிஐ பேங்க்", "Pune"),
    ("address thappu, 14 shanthi nagar, murugan kovil kitta, pin 411014", "14 shanthi nagar", "murugan kovil", "Pune"),
    ("No.14, Shanthi Nagar, 2nd Cross Street, near Murugan Temple, Pune-411014", "No 14, Shanthi Nagar, 2nd Cross Street", "Murugan Temple", "Pune"),
    ("Shop no 14, Shanti Market, near bus stand, Pune 411014", "Shop no 14, Shanti Market", "bus stand", "Pune"),
    ("C/o Ramesh, 14 Shanti Nagar, near Hanuman Mandir, Pune 411014", "C/o Ramesh, 14 Shanti Nagar", "Hanuman Mandir", "Pune"),
    ("the correct one is 1402 Lodha Heights, near Phoenix Mall, 411014", "1402 Lodha Heights", "Phoenix Mall", "Pune"),
    ("Hi, my correct address is 1402, Lodha Heights, near Phoenix Mall, Pune 411014. Please deliver tomorrow", "1402, Lodha Heights", "Phoenix Mall", "Pune"),
    # Names that begin with an ordinary word stay whole.
    ("please deliver to Good Luck Apartments, 14 MG Road, near SBI bank, 411014", "Good Luck Apartments, 14 MG Road", "SBI bank", "Pune"),
    ("My Home Avatar, flat 1402, near SBI bank, 411014", "My Home Avatar, flat 1402", "SBI bank", "Pune"),
    ("New Colony, house 14, near SBI bank, 411014", "New Colony, house 14", "SBI bank", "Pune"),
    ("14, New Town, near SBI bank, 411014", "14, New Town", "SBI bank", "Pune"),
    ("M. G. Road, 14, near SBI bank, 411014", "M. G. Road, 14", "SBI bank", "Pune"),
]


@pytest.mark.parametrize(("text", "line1", "landmark", "city"), AS_TYPED)
def test_an_address_as_people_type_it(text, line1, landmark, city):
    fields, missing = address_fields(text, {}, "Pune")
    assert missing is None
    assert (fields["line1"], fields["landmark"], fields["city"].title()) == (line1, landmark, city)


def test_the_answer_to_which_landmark_may_be_a_whole_new_street_line():
    order = {"line1": "House 42, Test Street 7", "city": "Testpur", "pincode": "560034"}
    fields, _ = address_fields("gate no 4, SBI ke paas", order, "Testpur")
    assert (fields["line1"], fields["landmark"]) == ("House 42, Test Street 7", "gate no 4, SBI")
    fields, _ = address_fields("44 Lake View Road, near the water tank, Bengaluru", order, "Testpur")
    assert (fields["line1"], fields["landmark"], fields["city"]) == ("44 Lake View Road", "the water tank", "Bengaluru")


PIN_IS_RIGHT = [
    "pin code is wrong, it should be 411014",
    "the pin is wrong. should be 411014",
    "wrong pin, 411014 is correct",
    "wrong pin code! 411014 is the right one",
    "pin is incorrect, please use 411014",
    "the pincode you have is wrong its 411014",
    "pincode galat hai, 411014 hona chahiye",
    "pincode galat likha hai, sahi 411014 hai",
    "pin code galat hai 411014 hai",
    "pin galat hai bhai 411014 karo",
    "pincode galat hai, 411014 sahi hai",
    "पिन कोड ग़लत लिखा है, 110017 होना चाहिए",
    "पिन कोड गलत है, सही 110017 है",
    "पिन गलत है 110017 होना चाहिए",
    "पिन कोड गलत है, 110017 कर दीजिए",
    "पिनकोड गलत है, 110017 सही है",
    "पिन कोड गलत लिखा था, 110017 है",
    "பின்கோடு தப்பு, 411014 தான் சரி",
    "பின்கோடு தப்பா இருக்கு, 411014 வரணும்",
    "பின் நம்பர் தப்பு. சரியானது 411014",
    "பின்கோடு தவறு, 411014 என்பதே சரி",
    "பின்கோடு தவறாக உள்ளது, 411014 ஆக இருக்க வேண்டும்",
    "பின்கோடு தப்பு 411014 போடுங்க",
    "pincode thappu, 411014 thaan correct",
    "pincode tappu undi, 411014 correct",
    "పిన్ కోడ్ తప్పు, 411014 సరైనది",
    "pin wrong hai, right pin is 411014",
    "the pin was entered wrong, 411014 is my pin",
    "pin 411014, the one on the label is wrong",
    "wrong pin on the label. 411014",
]
PIN_IS_DENIED = [
    "411014 is wrong",
    "411014 is not my pin",
    "pin code 411014 is wrong",
    "411014 galat hai",
    "pincode 411014 galat hai",
    "पिन कोड 411014 गलत है",
    "411014 सही नहीं है",
    "411014 होना चाहिए नहीं",
    "பின்கோடு 411014 தப்பு",
    "411014 தவறு",
    "411014 சரி இல்ல",
    "my pin is not 411014",
    "411014 nahi hai mera pin",
]


@pytest.mark.parametrize("text", PIN_IS_RIGHT)
def test_the_right_pin_is_kept_beside_a_word_for_wrong(text):
    pin = "110017" if "110017" in text else "411014"
    assert address_fields(text, {}, "Pune")[0].get("pincode") == pin


@pytest.mark.parametrize("text", PIN_IS_DENIED)
def test_a_denied_pin_is_not_kept(text):
    assert "pincode" not in address_fields(text, {}, "Pune")[0]


KNOWN = {"line1": "14, Rose Lane", "city": "Testpur", "pincode": "411014"}
# Everyday words, and still places: the answer to "What landmark is nearby?"
SIGHTS = {
    ("near {}", "{}", "landmark is {}", "{} ke paas"): [
        "bus stand", "bus stop", "railway station", "petrol pump", "govt school", "the school", "hospital", "gym", "garden", "salon", "auto stand", "the corner",
        "new building", "college gate", "main gate", "police station", "post office", "ration shop", "water tank", "check post",
    ],
    ("{} के पास", "{}", "लैंडमार्क {}"): [
        "बस स्टैंड", "रेलवे स्टेशन", "स्कूल", "सरकारी स्कूल", "अस्पताल", "चाय की दुकान", "कॉलेज", "गेट", "मंदिर", "राशन की दुकान", "मेन गेट", "बड़ा पेड़",
    ],
    ("{} பக்கத்துல", "{}", "லேண்ட்மார்க் {}"): [
        "பஸ் ஸ்டாண்ட்", "பள்ளி", "ஸ்கூல்", "மருத்துவமனை", "டீ கடை", "காலேஜ்", "மார்க்கெட்", "கேட்", "கோவில்", "ரேஷன் கடை", "பெரிய மரம்",
    ],
    ("{}",): ["బడి", "హాస్పిటల్", "ಶಾಲೆ", "ಆಸ್ಪತ್ರೆ", "സ്കൂൾ", "ആശുപത്രി", "शाळा", "হাসপাতাল", "સ્કૂલ", "ਸਕੂਲ", "ସ୍କୁଲ", "হাস্পতাল", "اسکول"],
}


@pytest.mark.parametrize(("frame", "place"), [(frame, one) for frames, many in SIGHTS.items() for frame in frames for one in many])
def test_an_everyday_place_is_a_landmark(frame, place):
    fields, missing = address_fields(frame.format(place), KNOWN, "Testpur")
    assert missing is None
    assert fields == {**KNOWN, "landmark": place}


@pytest.mark.parametrize("place", ["gate 2", "building no 5", "1 MG Road signal", "shop no 4 ke saamne"])
def test_a_landmark_may_have_a_number(place):
    assert address_fields(place, KNOWN, "Testpur") == ({**KNOWN, "landmark": place}, None)


@pytest.mark.parametrize(
    "text",
    [
        "which landmark?", "landmark matlab?", "landmark kya hota hai", "what do you mean by landmark", "koi landmark nahi hai", "same landmark", "well, I don't know",
        "I am in the garden", "abhi office mein hoon", "hotel me hu abhi", "मैं ऑफिस में हूँ", "मैं अस्पताल में हूँ", "நான் ஸ்கூல்ல இருக்கேன்", "office band hai",
        "shop is closed on sunday", "दुकान बंद है", "post kar do", "bank holiday hai",
    ],
)
def test_talk_about_a_place_is_no_landmark(text):
    assert address_fields(text, KNOWN, "Testpur") == (KNOWN, "landmark")


# A sentence is no landmark: what people say when Relay asks for one.
SENTENCES = [
    "ok I'm thinking", "yes this is Priya", "ok lol", "yes but new flat", "your colleague promised me a voucher", "waive the shipping then", "The ATM near me was out of cash",
    "i shifted to new house", "yep that's right", "sure if my husband agrees", "write me a poem about parcels", "fine, provided it is the blue one",
    "wait let me ask my wife", "nothing famous around here", "everyone here knows us", "why do you need that", "at work rn cant talk",
    "haan dekhta hu", "theek hai soch ke batata hu", "sahi bola tune", "haan main driving kar raha hu", "haan mera beta bolega", "theek hai main ghar par milunga", "haan papa se baat karlo",
    "ruko mummy se puchta hu", "abhi nahi pata, baad mein bhejta hu", "kuch khaas nahi hai yahan", "scanner hai kya delivery wale ke paas", "Bhaiya main nahane gaya tha",
    "हाँ मैं घर पर रहूँगा", "ठीक है सोच कर बताता हूँ", "हाँ मम्मी से पूछ लूँ", "रुकिए, पत्नी से पूछता हूँ", "इसकी क्या ज़रूरत है", "थोड़ी देर में भेजता हूँ", "यहाँ ऐसा कुछ खास नहीं है", "आप लोग चोर हो",
    "சரி பார்க்கலாம்", "ஆமா யோசிச்சு சொல்றேன்", "சரி அப்பா கிட்ட கேக்கணும்", "ஆமா கொஞ்சம் பொறுங்க", "ஏற்கனவே சொல்லிட்டேன்", "எல்லாருக்கும் என்ன தெரியும்", "முகவரி மாறிடுச்சு", "கையில காசு இல்ல",
    "seri paakalam", "irunga, wife kitta kekkuren", "ippo theriyala, apram solren",
    "సరే ఆలోచిస్తాను", "sare tarvata chepta", "ಸರಿ ಯೋಚಿಸ್ತೀನಿ", "ಹೌದು ಯೋಚಿಸಿ ಹೇಳ್ತೀನಿ", "ശരി നോക്കാം", "ശരി പിന്നെ പറയാം", "ठीक आहे घरी विचारतो", "हो मी घरी असेन", "হ্যাঁ আমি বাড়িতে থাকব", "ঠিক আছে দেখি",
    "હા વિચારીને કહું", "હા પછી કહીશ", "ਹਾਂ ਸੋਚ ਕੇ ਦੱਸਦਾ", "ਹਾਂ ਮੈਂ ਘਰ ਹੋਵਾਂਗਾ", "ହଁ ଭାବି କହିବି", "হয় মই ঘৰত থাকিম", "ہاں سوچ کر بتاتا ہوں",
]  # fmt: skip
# With a number in it: a time, a sum, an order. It never becomes the house number.
NUMBERS_IN_TALK = [
    "i leave for work at 9", "yes if the driver has change for 2000", "promise me it comes at 5 sharp", "I have only 500 with me", "free after 6 tmrw", "i m in office till 6",
    "I'm at work till 5:30, so evenings only", "not 5, 1pm", "Hmm, then Monday 2pm", "50 rupaye kam karoge toh lunga", "5 minute ruko", "10 min me batata hu", "2 baar bataya hai", "order number 4512 hai",
    "2 मिनट रुकिए", "2 தடவ சொல்லிட்டேன்", "madhyanam 3 ki ravandi", "naalai saayangaalam 5 mani",
]  # fmt: skip


@pytest.mark.parametrize("text", SENTENCES + NUMBERS_IN_TALK)
def test_a_sentence_is_neither_a_landmark_nor_a_house_number(text):
    assert address_fields(text, KNOWN, "Testpur") == (KNOWN, "landmark")
    # Nor is it kept as the street when Relay has nothing yet.
    assert set(address_fields(text, {}, "Testpur")[0]) == {"city"}


@pytest.mark.parametrize(
    ("text", "landmark"),
    [
        *((name, name) for name in (
            "Dominos", "Reliance Fresh", "Sharma Sweets", "Vishal Mega Mart", "Apollo Pharmacy", "I Care Opticals", "Will Power Gym", "bata showroom", "hum tum restaurant", "more supermarket",
            "ganga dairy", "peepal tree", "it park", "scan centre", "town hall", "Ratnadeep", "sai baba mandir", "शर्मा मिठाई भंडार", "पानी की टंकी", "बड़ा पीपल का पेड़", "விஜய் மெடிக்கல்ஸ்",
            "சரவணா ஸ்டோர்ஸ்", "தண்ணி டேங்க்", "அப்துல் கலாம் சிலை", "murugan kovil", "saravana stores",
        )),
        ("ok, Dominos", "Dominos"), ("haan sharma sweets ke paas", "sharma sweets"), ("we are next to Apollo Pharmacy", "next to Apollo Pharmacy"), ("school near my house", "school"),
        ("I think it's near the temple", "the temple"), ("घर के बगल में सरकारी राशन की दुकान है", "सरकारी राशन की दुकान"),
    ],
)  # fmt: skip
def test_a_name_is_a_landmark_also_beside_talk(text, landmark):
    assert address_fields(text, KNOWN, "Testpur") == ({**KNOWN, "landmark": landmark}, None)


@pytest.mark.parametrize(
    ("text", "line1"),
    [
        ("302, not 203", "302, Rose Lane"), ("my house is number 9 not 14", "9, Rose Lane"), ("14 nahi 41 hai ghar ka number", "41, Rose Lane"), ("house no. 14-B actually", "14-B, Rose Lane"),
        ("not house 14, house 17", "17, Rose Lane"), ("மன்னிக்கவும், வீட்டு எண் 41", "41, Rose Lane"), ("मकान नंबर 9 है", "9, Rose Lane"),
    ],
)  # fmt: skip
def test_a_house_number_is_corrected_at_the_landmark_question(text, line1):
    assert address_fields(text, KNOWN, "Testpur") == ({**KNOWN, "line1": line1}, "landmark")


@pytest.mark.parametrize(
    ("text", "line1", "landmark"),
    [
        ("வீடு மாறிட்டோம். புது முகவரி: 14, அண்ணா தெரு, பிள்ளையார் கோவில் எதிரில், 411014", "14, அண்ணா தெரு", "பிள்ளையார் கோவில் எதிரில்"),
        ("हमने मकान बदल लिया है। नया पता 27, गांधी रोड, पुराने डाकघर के सामने, 411014", "27, गांधी रोड", "पुराने डाकघर के सामने"),
        ("We have moved house. New address 27, Gandhi Road, near SBI bank, 411014", "27, Gandhi Road", "SBI bank"),
        ("This address is not right, use Flat 9, Rose Villa, near SBI bank, 411014", "Flat 9, Rose Villa", "SBI bank"),
        ("Flat 9, Rose Villa, near SBI bank, 411014, come after 5 pm", "Flat 9, Rose Villa", "SBI bank"),
        ("Flat 9, Rose Villa, near SBI bank, 411014, I leave for work at 9", "Flat 9, Rose Villa", "SBI bank"),
        ("ghar shift kar liya hai. naya pata: H-12, Sector 4, metro station ke paas, 411014", "H-12, Sector 4", "metro station"),
        ("14, 12th Main, Gandhi Nagar, near SBI bank, 411014", "14, 12th Main, Gandhi Nagar", "SBI bank"),
        ("14 new town, near SBI bank, 411014", "14 new town", "SBI bank"),
    ],
)  # fmt: skip
def test_talk_around_an_address_stays_out_of_it(text, line1, landmark):
    fields, missing = address_fields(text, {}, "Pune")
    assert (fields.get("line1"), fields.get("landmark"), fields.get("pincode"), missing) == (line1, landmark, "411014", None)


def test_the_pin_on_the_order_may_be_the_right_one_after_all():
    order = {"line1": "House 42, Test Street 7", "city": "Testpur", "pincode": "110042"}
    kept = kept_fields("Rest is same, pin is 110042", {"pincode": "411014"}, order, {"rest"}, begun=True, moved=False)
    assert kept is not None and kept.get("pincode", "110042") == "110042"


@pytest.mark.parametrize(
    ("text", "city", "line1", "landmark"),
    [
        ("House 7, Rose Street, Pune 41101, opposite Metro Station", "Pune", "House 7, Rose Street", "opposite Metro Station"),
        ("Makaan 7, Gulab Gali, Pune 41101, mandir ke paas", "Pune", "Makaan 7, Gulab Gali", "mandir"),
        ("मकान 7, गुलाब गली, पुणे 41101, मंदिर के पास", "पुणे", "मकान 7, गुलाब गली", "मंदिर"),
        ("வீடு 7, ரோஜா தெரு, சென்னை 60002, கோவில் பக்கத்துல", "சென்னை", "வீடு 7, ரோஜா தெரு", "கோவில்"),
        ("House 7, Rose Street, 41101, opposite Metro Station", "Testpur", "House 7, Rose Street", "opposite Metro Station"),
        ("House 7, Rose Street, Pune 4110145, opposite Metro Station", "Pune", "House 7, Rose Street", "opposite Metro Station"),
    ],
)  # fmt: skip
def test_a_pin_with_a_digit_too_few_or_too_many_is_asked_for_again(text, city, line1, landmark):
    """The city in front of it is read all the same, and the number stays out of the street."""
    fields, missing = address_fields(text, {}, "Testpur")
    assert fields == {"city": city, "line1": line1, "landmark": landmark} and missing in ("pin", "pin_missing")


@pytest.mark.parametrize(
    ("text", "line1"),
    [
        ("10234, Sector 5, Noida 201301, near metro", "10234, Sector 5"),
        ("Flat 5, Pune 12 Road, Pune 411014, near SBI bank", "Flat 5, Pune 12 Road"),
        ("Plot 10452, Rose Street, Pune 411014, near SBI bank", "Plot 10452, Rose Street"),
    ],
)
def test_a_long_house_number_is_no_pin(text, line1):
    assert address_fields(text, {}, "Pune")[0]["line1"] == line1 and address_fields(text, {}, "Pune")[1] is None


@pytest.mark.parametrize(
    ("text", "line1"),
    [
        ("tomorrow evening at my new address: 14, Rose Lane, near SBI bank, Pune 411014", "14, Rose Lane"),
        ("tomorrow morning at 14, Rose Lane, near SBI bank, Pune 411014", "14, Rose Lane"),
        ("deliver tomorrow to my new address 14, Rose Lane, near SBI bank, Pune 411014", "14, Rose Lane"),
        ("kal shaam ko naye pate pe bhejna 14, Gulab Gali, SBI bank ke paas, Pune 411014", "14, Gulab Gali"),
        ("kal shaam ko naye pate pe bhejna: 14, Gulab Gali, SBI bank ke paas, Pune 411014", "14, Gulab Gali"),
        ("कल शाम को मेरे नए पते पर भेजिए: 14, गुलाब गली, SBI bank के पास, Pune 411014", "14, गुलाब गली"),
        ("நாளைக்கு சாயங்காலம் என் புது முகவரிக்கு அனுப்புங்க: 14, ரோஜா தெரு, SBI bank பக்கத்துல, Pune 411014", "14, ரோஜா தெரு"),
    ],
)
def test_the_house_number_stays_when_a_day_is_named_in_front_of_it(text, line1):
    fields, missing = address_fields(text, {}, "Testpur")
    assert (fields["line1"], fields["landmark"], fields["city"], fields["pincode"], missing) == (line1, "SBI bank", "Pune", "411014", None)


@pytest.mark.parametrize("text", ["come at 5, near SBI bank", "come tomorrow at 5:30, near SBI bank", "call me at 15, near SBI bank"])
def test_an_hour_in_front_of_a_landmark_is_no_house_number(text):
    assert address_fields(text, KNOWN, "Testpur") == ({**KNOWN, "landmark": "SBI bank"}, None)


# What people type in front of a new address, in one breath with it.
OPENINGS = """that's | that is | this is | here's | so | hi, | actually | i think it's | correct one is | the right one is | correct address is | new one: | send to | send it to | deliver at |
please send to | come to | come at | reach | my flat is | our house is | we live at | i stay at | i'm at | i am at | change it to | update it to | make it | put | note: | ok so | yes, | sure, | sorry it's |
oh it's | full address is | addr: | it should be | bro | mera address hai | naya address | sahi pata | pata hai | ye hai | ye raha | ye lo | likh lo | note kar lo | hum | ghar | poora address |
पता: | मेरा पता है | सही पता | नया पता है | यह है | लिखिए | नोट कीजिए | मेरा घर | पूरा पता | जी, | हाँ, | भैया |
முகவரி: | என்னோட அட்ரஸ் | சரியான முகவரி | புது முகவரி | எழுதிக்கோங்க | எங்க வீடு | ஆமா, | சரி,"""


@pytest.mark.parametrize("place", ["12, Rose Lane", "B-12, Rose Lane", "12 Rose Lane", "flat 12, Rose Lane"])
@pytest.mark.parametrize("opening", [" ".join(one.split()) for one in OPENINGS.split("|")])
def test_words_in_front_of_the_house_number_are_no_part_of_it(opening, place):
    fields, missing = address_fields(f"{opening} {place}, near Star Bakery, Pune 411014", {}, "Pune")
    line = fields["line1"]
    for label in ("flat ", "house ", "ghar ", "घर ", "வீடு "):  # "my flat is 12" keeps its label
        line = line if place.startswith(label) else line.removeprefix(label)
    assert (line, fields["landmark"], missing) == (place, "Star Bakery", None)


@pytest.mark.parametrize(("text", "line1", "landmark"), [
    ("bring the parcel to 7/2 Nehru Street, behind the temple, Pune 411014", "7/2 Nehru Street", "behind the temple"),
    ("Could you please bring it to 56 Hill Road, near Cafe Mocha, Pune 411014?", "56 Hill Road", "Cafe Mocha"),
    ("I have moved to 88, Lake View Road, next to the petrol pump, Pune 411014", "88, Lake View Road", "next to the petrol pump"),
    ("we shifted last week, now at 301 Orchid Towers, near D Mart, Pune 411014", "301 Orchid Towers", "D Mart"),
    ("I'm free after 6, come to 45, Anna Nagar, near bus stand, Pune 411014", "45, Anna Nagar", "bus stand"),
    ("call me 10 minutes before, 45 Anna Nagar, near bus stand, Pune 411014", "45 Anna Nagar", "bus stand"),
    ("I waited 2 hours yesterday. 45 Anna Nagar, near bus stand, Pune 411014", "45 Anna Nagar", "bus stand"),
    ("You guys have the wrong one. Correct one: 78 Park Avenue, near Apollo Pharmacy, Pune 411014", "78 Park Avenue", "Apollo Pharmacy"),
    ("22, Gandhi Road please deliver there, near SBI, Pune 411014", "22, Gandhi Road", "SBI"),
    ("aap 22, Gandhi Road par aa jao, SBI ke samne, Pune 411014", "22, Gandhi Road", "SBI ke samne"),
    ("abhi hum 5B Krishna Kunj mein rehte hai, school ke paas, Pune 411014", "5B Krishna Kunj", "school"),
    ("ghar number 17 hai Ram Nagar me, paani ki tanki ke paas, Pune 411014", "ghar number 17 Ram Nagar", "paani ki tanki"),
    ("bhai address galat daal diya tha, flat 402 Green Heights hai, Lotus School ke paas, Pune 411014", "flat 402 Green Heights", "Lotus School"),
    ("office pe bhej do, 5th floor, 21 Church Street, City Mall ke paas, Pune 411014", "5th floor, 21 Church Street", "City Mall"),
    ("पार्सल 22, गांधी रोड पर भेज दो, एसबीआई के सामने, पुणे 411014", "22, गांधी रोड", "एसबीआई के सामने"),
    ("अब हम 5बी, कृष्णा कुंज में रहते हैं, स्कूल के पास, पुणे 411014", "5बी, कृष्णा कुंज", "स्कूल"),
    ("நான் இப்போ 22, காந்தி ரோடுல இருக்கேன், எஸ்பிஐ எதிரில், புனே 411014", "22, காந்தி ரோடு", "எஸ்பிஐ எதிரில்"),
    ("பார்சலை 9, ஸ்டேஷன் ரோடுக்கு அனுப்புங்க, பெட்ரோல் பங்க் பக்கத்துல, புனே 411014", "9, ஸ்டேஷன் ரோடு", "பெட்ரோல் பங்க்"),
    # The old one and the new one in one message: the new one counts.
    ("12 MG Road is wrong, it is 21 MG Road, near the lake, Pune 411014", "21 MG Road", "the lake"),
    ("21 MG Road, not 12 MG Road, near the lake, Pune 411014", "21 MG Road", "the lake"),
    ("my old place was 12 MG Road, now 21, Rose Lane, near the lake, Pune 411014", "21, Rose Lane", "the lake"),
    ("old address 12 MG Road, new address 21 Rose Lane, near the lake, Pune 411014", "21 Rose Lane", "the lake"),
    ("I used to live at 12 MG Road, now at 21, Rose Lane, near the lake, Pune 411014", "21, Rose Lane", "the lake"),
    ("pehle 12 MG Road tha, ab 21, Rose Lane, school ke paas, Pune 411014", "21, Rose Lane", "school"),
    ("पुराना पता 12 एमजी रोड, नया पता 21, रोज़ लेन, स्कूल के पास, पुणे 411014", "21, रोज़ लेन", "स्कूल"),
    ("முன்னாடி 12 எம்ஜி ரோடுல இருந்தோம், இப்போ 21, ரோஸ் லேன், ஸ்கூல் பக்கத்துல, புனே 411014", "21, ரோஸ் லேன்", "ஸ்கூல்"),
    ("गलत लिखा है, सही है 9, स्टेशन रोड, पेट्रोल पंप के पास, पुणे 411014", "9, स्टेशन रोड", "पेट्रोल पंप"),
    ("12 एमजी रोड गलत है, 21 एमजी रोड है, स्कूल के पास, पुणे 411014", "21 एमजी रोड", "स्कूल"),
    ("12 எம்ஜி ரோடு தப்பு, 21 எம்ஜி ரோடு, ஸ்கூல் பக்கத்துல, புனே 411014", "21 எம்ஜி ரோடு", "ஸ்கூல்"),
    ("தப்பா இருக்கு, சரியானது 9, ஸ்டேஷன் ரோடு, பெட்ரோல் பங்க் பக்கத்துல, புனே 411014", "9, ஸ்டேஷன் ரோடு", "பெட்ரோல் பங்க்"),
    ("9 Rose Villa, MG Road. Dominos is nearby. Pune 411014. The courier was nowhere near", "9 Rose Villa, MG Road", "Dominos"),
    # Names with such words in them stay whole.
    ("Good Luck Apartments, 22 Gandhi Road, near SBI, Pune 411014", "Good Luck Apartments, 22 Gandhi Road", "SBI"),
    ("4th floor, 22, Gandhi Road, near SBI, Pune 411014", "4th floor, 22, Gandhi Road", "SBI"),
    ("Old Post Office Road 12, near SBI, Pune 411014", "Old Post Office Road 12", "SBI"),
    ("12, Old MG Road, near SBI, Pune 411014", "12, Old MG Road", "SBI"),
    ("its 90 feet road, house 12, near Reliance Fresh, Pune 411014", "90 feet road, house 12", "Reliance Fresh"),
    ("Rose Villa, 12 MG Road, near the post office, Pune 411014 is the right address", "Rose Villa, 12 MG Road", "the post office"),
])  # fmt: skip
def test_a_sentence_with_a_whole_address_in_it(text, line1, landmark):
    fields, missing = address_fields(text, {}, "Pune")
    assert (fields.get("line1"), fields.get("landmark"), fields.get("pincode"), missing) == (line1, landmark, "411014", None)


@pytest.mark.parametrize("text, line1", [
    ("it is 14/2 not 14, Rose Lane", "14/2, Rose Lane"), ("the h.no is wrong, it is 14/2 not 14, Rose Lane", "14/2, Rose Lane"),
    ("21 Rose Lane not 12 Rose Lane", "21 Rose Lane"), ("21 Rose Lane, not 12", "21 Rose Lane"), ("not 12 but 21 Rose Lane", "21 Rose Lane"), ("not 12, 21 Rose Lane", "21 Rose Lane"),
    ("flat 302 not 203, Rose Villa", "flat 302, Rose Villa"), ("flat 302 instead of 203, Rose Villa", "flat 302, Rose Villa"),
    ("12 nahi 21 Rose Lane", "21 Rose Lane"), ("12 nahi, 21 Rose Lane", "21 Rose Lane"), ("21 Rose Lane hai 12 nahi", "21 Rose Lane"),
    ("flat 203 nahi 302 hai, Rose Villa", "flat 302, Rose Villa"), ("flat 203 ki jagah 302, Rose Villa", "flat 302, Rose Villa"),
    ("house no 14 galat hai, 41 hai, Rose Lane", "house no 41, Rose Lane"), ("12 नहीं 21, रोज़ लेन", "21, रोज़ लेन"), ("12 नहीं, 21 रोज़ लेन", "21 रोज़ लेन"),
    ("12 இல்ல 21, ரோஸ் லேன்", "21, ரோஸ் லேன்"), ("12 இல்ல, 21 ரோஸ் லேன்", "21 ரோஸ் லேன்"), ("12 illa 21, Rose Lane", "21, Rose Lane"),
    ("no, 21 Rose Lane", "21 Rose Lane"), ("no 21, Rose Lane", "no 21, Rose Lane"), ("14 no gali, Rose Nagar", "14 no gali, Rose Nagar"),
    ("Flat 3, 12 Nai Sarak", "Flat 3, 12 Nai Sarak"), ("H.No 14, 3 Nai Abadi", "H.No 14, 3 Nai Abadi"), ("Flat 3, 12 Kadu Road", "Flat 3, 12 Kadu Road"), ("Flat 3, 12 Alla Street", "Flat 3, 12 Alla Street"),
    ("Flat 12, Building not 5 but 6, Rose Lane", "Flat 12, Building 6, Rose Lane"), ("House 45, Sector 21 not Sector 12", "House 45, Sector 21"), ("Sector 21 not 12, House 45", "Sector 21, House 45"),
    ("House 45, not 54, Sector 21", "House 45, Sector 21"), ("B-204 not A-204, Rose Villa", "B-204, Rose Villa"), ("flat 203 nahi flat 302, Rose Villa", "flat 302, Rose Villa"),
    ("12 ke badle 21 Rose Lane", "21 Rose Lane"), ("12 nahi hai, 21 hai, Rose Lane", "21, Rose Lane"), ("फ्लैट 302 है 203 नहीं, रोज़ विला", "फ्लैट 302, रोज़ विला"), ("பிளாட் 203 இல்ல 302, ரோஸ் வில்லா", "பிளாட் 302, ரோஸ் வில்லா"),
])  # fmt: skip
def test_of_two_house_numbers_the_right_one_counts(text, line1):
    fields, missing = address_fields(f"{text}, near Star Bakery, Pune 411014", {}, "Pune")
    assert (fields.get("line1"), fields.get("landmark"), missing) == (line1, "Star Bakery", None)


@pytest.mark.parametrize("known, text, line1", [
    ("B-12, 14 Rose Lane", "15, not 14", "B-12, 15 Rose Lane"), ("B-12, 14 Rose Lane", "15 not 14", "B-12, 15 Rose Lane"), ("B-12, 14 Rose Lane", "14 nahi, 15 hai", "B-12, 15 Rose Lane"),
    ("B-12, 14 Rose Lane", "sorry, B-13 not B-12", "B-13, 14 Rose Lane"), ("flat 203, Rose Villa", "302, not 203", "flat 302, Rose Villa"), ("flat 203, Rose Villa", "203 ki jagah 302", "flat 302, Rose Villa"),
    ("flat 203, Rose Villa", "203 is wrong, it's 302", "flat 302, Rose Villa"), ("flat 203, Rose Villa", "203 இல்ல, 302", "flat 302, Rose Villa"),
])  # fmt: skip
def test_a_corrected_number_goes_where_the_old_one_stood(known, text, line1):
    fields, missing = address_fields(text, {"line1": known, "landmark": "Star Bakery", "city": "Pune", "pincode": "411014"}, "Pune")
    assert (fields["line1"], fields["landmark"], missing) == (line1, "Star Bakery", None)


@pytest.mark.parametrize("pieces, line1, landmark", [
    (["house no is 14", "Rose Lane", "near Star Bakery", "411014"], "house no 14, Rose Lane", "Star Bakery"),
    (["flat 12B", "Shanti Apartments, MG Road", "411014", "Star Bakery"], "flat 12B, Shanti Apartments, MG Road", "Star Bakery"),
    (["H.No 14", "Gandhi Nagar", "opposite Star Bakery", "411014"], "H.No 14, Gandhi Nagar", "opposite Star Bakery"),
    (["फ्लैट 12", "शिवाजी नगर", "स्टार बेकरी के पास", "411014"], "फ्लैट 12, शिवाजी नगर", "स्टार बेकरी"),
    (["வீட்டு எண் 12", "காந்தி தெரு", "ஸ்டார் பேக்கரி பக்கத்துல", "411014"], "வீட்டு எண் 12, காந்தி தெரு", "ஸ்டார் பேக்கரி"),
    (["Rose Lane", "14", "near Star Bakery", "411014"], "14, Rose Lane", "Star Bakery"),
    (["flat 12B", "411014", "Rose Lane"], "flat 12B", "Rose Lane"),
    (["flat 12B, 411014", "Rose Lane", "near Star Bakery"], "flat 12B, Rose Lane", "Star Bakery"),
    (["flat 12B, 411014", "Rose Lane", "no, near Star Bakery"], "flat 12B", "Star Bakery"),
    (["flat 12B, 411014", "Lake View Hospital", "near Star Bakery"], "flat 12B", "Star Bakery"),
    (["14 Rose Lane, 411014", "Gandhi Road", "near Star Bakery"], "14 Rose Lane", "Star Bakery"),
])  # fmt: skip
def test_an_address_in_pieces_keeps_every_piece(pieces, line1, landmark):
    fields, missing = {}, "address"
    for piece in pieces:
        fields, missing = address_fields(piece, fields, "Pune")
    assert (fields.get("line1"), fields.get("landmark"), missing) == (line1, landmark, None)


@pytest.mark.parametrize("text", [
    "Flat 3, 12 Old Airport Road", "Flat 3, Old Madras Road 12", "Old No 5, New No 7, Gandhi Street", "New No 7, Old No 5, Gandhi Street", "old door no 5, new door no 7, Gandhi Street",
    "பழைய எண் 5, புதிய எண் 7, காந்தி தெரு", "Flat 5, 2nd floor, Purani Haveli Road 3", "फ्लैट 5, 12 पुराना बाज़ार रोड", "Flat 3, 12 Pehle Wali Gali",
    "My Home Bhooja, Tower 4, Flat 302", "Flat 302, Tower 4, My Home Avatar", "Good Earth Malhar 14, Kengeri", "Happy Homes 12, Ring Road", "Just Homes 4B, Baner", "Our Place Residency 14, Baner",
    "Type 4, Quarter 45, Police Lines", "Pocket 4, Sector 12, Dwarka", "room 45, Rose Lane", "basement, 45 Rose Lane", "3rd mala, 45 Rose Lane", "KM 12, Highway 48", "C/o Ramesh Kumar, 45 Gandhi Road",
    "Right Time Towers 45, Hill Road", "Wrong Turn Cafe Building 45, Hill Road", "45, Come September, Hill Road", "flat 45 only vimal heights hill road", "12 ok road", "12 Delivery Road",
    "मकान 45, नई बस्ती", "45, सही राम मार्ग", "घर नंबर 45, गली 7, नया बाज़ार", "45, பெரிய தெரு", "45, புது நகர் 2வது தெரு", "எண் 45, வடக்கு மாட வீதி",
])  # fmt: skip
def test_names_and_labels_made_of_everyday_words_stay_whole(text):
    fields, missing = address_fields(f"{text}, near Star Bakery, Pune 411014", {}, "Pune")
    assert (fields.get("line1"), fields.get("landmark"), missing) == (text, "Star Bakery", None)


STREET_WORDS = {
    "en": "lane road street nagar colony", "hi": "लेन रोड स्ट्रीट नगर कॉलोनी गली मार्ग", "mr": "लेन रोड स्ट्रीट नगर गल्ली मार्ग", "ta": "லேன் ரோடு சாலை தெரு ஸ்ட்ரீட் நகர் காலனி",
    "te": "లేన్ రోడ్ వీధి స్ట్రీట్ నగర్ కాలనీ", "kn": "ಲೇನ್ ರೋಡ್ ರಸ್ತೆ ಬೀದಿ ಸ್ಟ್ರೀಟ್ ನಗರ", "ml": "ലെയ്ൻ റോഡ് തെരുവ് സ്ട്രീറ്റ് നഗർ കോളനി", "bn": "লেন রোড রাস্তা স্ট্রিট নগর কলোনি গলি",
    "gu": "લેન રોડ સ્ટ્રીટ નગર કોલોની ગલી", "pa": "ਲੇਨ ਰੋਡ ਸਟਰੀਟ ਨਗਰ ਕਲੋਨੀ ਗਲੀ", "or": "ଲେନ ରୋଡ ଷ୍ଟ୍ରିଟ ନଗର କଲୋନୀ", "as": "লেন ৰোড ষ্ট্ৰীট নগৰ কলনি পথ", "ur": "لین روڈ اسٹریٹ نگر کالونی گلی",
}  # fmt: skip


@pytest.mark.parametrize("word", [word for words in STREET_WORDS.values() for word in words.split()])
def test_the_street_is_known_by_its_word_in_every_script(word):
    """Relay asked for the house number: "oh sorry, 12B" completes the street and does not replace it."""
    known, missing = address_fields(f"Rajiv {word}, Pune 411014", {}, "Pune")
    assert (known.get("street"), missing) == (f"Rajiv {word}", "house")
    assert address_fields("oh sorry, flat number 12B", known, "Pune")[0]["line1"] == f"flat number 12B, Rajiv {word}"
