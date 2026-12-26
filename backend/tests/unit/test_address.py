"""Reading an address correction: what is kept, what is asked for.

Synthetic addresses only. Every field that reaches the TMS is first read back
to the customer (tests/integration/test_recovery.py)."""

from __future__ import annotations

import time

import pytest

from relay.conversation.address import address_fields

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


@pytest.mark.parametrize("piece", ["x ", "1 ", "is hai near ", "just right ", "yes ok "])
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
    ("நான் 14, சாந்தி நகர்ல இருக்கேன், முருகன் கோவில் பக்கத்துல, 411014", "14, சாந்தி நகர்ல", "முருகன் கோவில்", "Pune"),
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
