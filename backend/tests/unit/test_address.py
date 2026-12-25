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
