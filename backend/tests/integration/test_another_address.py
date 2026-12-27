"""A customer may name another place in any case, and without the word "address".

"Deliver to 14 Rose Lane, near SBI bank, Pune 411014 on monday evening" used to book Monday
evening for the address on the order."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from relay.conversation.address import address_in
from relay.db.models import Action
from tests.support.factories import ADDRESS_LINE, PINCODE, say, seed_ndr, start

NEW = ("14 Rose Lane", "SBI bank", "Pune", "411014")
SENT = {
    "en": ("please send it to 14 Rose Lane, near SBI bank, Pune 411014", "yes"),
    "hinglish": ("14 Rose Lane, SBI bank ke paas, Pune 411014 pe bhej do", "haan"),
    "hi": ("14 रोज़ लेन, एसबीआई बैंक के पास, पुणे 411014 पर भेज दो", "हाँ"),
    "ta": ("14, ரோஸ் லேன், எஸ்பிஐ பேங்க் பக்கத்துல, புனே 411014 க்கு அனுப்புங்க", "ஆமா"),
    "te": ("14, రోజ్ లేన్, ఎస్‌బిఐ బ్యాంక్ దగ్గర, పూణే 411014 కి పంపండి", "అవును"),
    "bn": ("14, রোজ লেন, এসবিআই ব্যাংকের কাছে, পুনে 411014 এ পাঠান", "হ্যাঁ"),
}


def _written(sf):
    with sf() as session:
        return [a.kind for a in session.scalars(select(Action).order_by(Action.created_at))]


def _in_the_tms(fake, api_key, awb):
    _, _, shipment = fake.handle("GET", f"/v1/shipments/{awb}", {}, {"authorization": f"Bearer {api_key}"}, None)
    return shipment


def _chat(client, fake, tenant_key, reason, language, *says):
    ndr = seed_ndr(fake, tenant_key, reason=reason, language=language)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    return [say(client, conv_id, text) for text in says]


@pytest.mark.parametrize("reason", ["CUSTOMER_NOT_REACHABLE", "FUTURE_DELIVERY_REQUESTED", "COD_NOT_READY", "CUSTOMER_REFUSED"])
@pytest.mark.parametrize("language", SENT)
def test_a_whole_address_is_read_back_and_written_after_a_yes(client, fake, tenant_key, sf, reason, language):
    says, agrees = SENT[language]
    ndr = seed_ndr(fake, tenant_key, reason=reason, language=language)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    [question] = say(client, conv_id, says)
    assert "411014" in question
    assert _written(sf) == []
    say(client, conv_id, agrees)
    assert _written(sf) == ["address"]
    place = _in_the_tms(fake, tenant_key, ndr["awb"])["address"]
    assert place["pincode"] == "411014" and place["line1"].startswith("14")


@pytest.mark.parametrize(
    ("language", "says", "agrees"),
    [
        ("en", "deliver to 14 Rose Lane, near SBI bank, Pune 411014 on monday evening", "yes"),
        ("en", "on monday evening send it to 14 Rose Lane, near SBI bank, Pune 411014", "yes"),
        ("hinglish", "somvaar shaam ko 14 Rose Lane, SBI bank ke paas, Pune 411014 pe bhej dena", "haan"),
        ("hi", "सोमवार शाम को 14 रोज़ लेन, एसबीआई बैंक के पास, पुणे 411014 पर भेज दो", "हाँ"),
        ("ta", "திங்கட்கிழமை சாயங்காலம் 14, ரோஸ் லேன், எஸ்பிஐ பேங்க் பக்கத்துல, புனே 411014 க்கு அனுப்புங்க", "ஆமா"),
    ],
)
def test_the_place_first_and_then_the_time_that_came_with_it(client, fake, tenant_key, sf, language, says, agrees):
    ndr = seed_ndr(fake, tenant_key, reason="CUSTOMER_NOT_REACHABLE", language=language)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    for text in (says, agrees, agrees):
        say(client, conv_id, text)
    assert _written(sf) == ["address", "reattempt"]
    shipment = _in_the_tms(fake, tenant_key, ndr["awb"])
    assert shipment["address"]["line1"] in ("14 Rose Lane", "14 रोज़ लेन", "14, ரோஸ் லேன்")
    assert (shipment["next_attempt"]["date"], shipment["next_attempt"]["slot"]) == ("2027-01-11", "evening")


@pytest.mark.parametrize("says", ["14 Rose Lane, near SBI bank, Pune 411014", "yes, 14 Rose Lane, near SBI bank, Pune 411014", "no, send it to 14 Rose Lane, near SBI bank, Pune 411014"])
def test_another_address_while_a_booking_is_up_for_a_yes(client, fake, tenant_key, sf, says):
    _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", "en", "monday evening", says)
    assert _written(sf) == []


def test_the_time_named_before_waits_until_the_address_is_settled(client, fake, tenant_key, sf):
    *_, asks, reads, offers, done = _chat(
        client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", "en",
        "monday evening", "yes, deliver it to my brother's house", "14 Rose Lane, near SBI bank, Pune 411014", "yes", "yes",
    )  # fmt: skip
    assert "house number" in asks[-1]
    assert all(part in reads[-1] for part in NEW)
    assert "Mon, 11 Jan" in offers[-1] and "booked" in done[-1]
    assert _written(sf) == ["address", "reattempt"]


def test_another_address_beside_a_booked_delivery_keeps_the_booking(client, fake, tenant_key, sf):
    _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", "en", "monday evening", "yes", "send it to 14 Rose Lane, near SBI bank, Pune 411014", "yes")
    assert _written(sf) == ["reattempt", "address"]


def test_the_address_first_and_then_the_payment(client, fake, tenant_key, sf):
    _chat(client, fake, tenant_key, "COD_NOT_READY", "en", "I'll pay online, send it to 14 Rose Lane, near SBI bank, Pune 411014", "yes", "yes")
    assert _written(sf) == ["address", "prepaid"]


@pytest.mark.parametrize(
    ("language", "says"),
    [
        ("en", "deliver it to my brother's house"), ("en", "send it to my parents' place"), ("en", "deliver it to my office"),
        ("hinglish", "papa ke ghar bhej do"), ("hinglish", "mere office pe bhej do"),
        ("hi", "पापा के घर भेज दो"), ("ta", "அப்பா வீட்டுக்கு அனுப்புங்க"), ("ta", "ஆபீஸுக்கு அனுப்புங்க"),
    ],
)  # fmt: skip
def test_another_house_without_its_address_is_asked_for(client, fake, tenant_key, sf, language, says):
    [reply] = _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", language, says)
    assert "PIN" in reply[-1] or "पिन" in reply[-1] or "பின்" in reply[-1]
    assert _written(sf) == []


TAKES_BACK = [
    ("en", "monday evening", "yes, deliver it to my brother's house", "no, same address", "yes"),
    ("en", "monday evening", "deliver it to my office", "no, my home only", "yes"),
    ("en", "monday evening", "deliver it to my office", "leave it, bring it home", "yes"),
    ("en", "monday evening", "deliver it to my office", "no", "yes"),
    ("en", "monday evening", "send it to 14 Rose Lane, near SBI bank, Pune 411014", "no, the old address is fine", "yes"),
    ("hinglish", "somvaar shaam ko", "haan, papa ke ghar bhej do", "nahi, yahi ghar pe", "haan"),
    ("hinglish", "somvaar shaam ko", "papa ke ghar bhej do", "nahi rehne do, wahi purana address theek hai", "haan"),
    ("hi", "सोमवार शाम को", "पापा के घर भेज दो", "नहीं, यहीं घर पर", "हाँ"),
    ("hi", "सोमवार शाम को", "ऑफिस भेज दो", "नहीं, पुराना पता ही ठीक है", "हाँ"),
    ("ta", "திங்கட்கிழமை சாயங்காலம்", "அப்பா வீட்டுக்கு அனுப்புங்க", "வேண்டாம், அதே முகவரி", "ஆமா"),
    ("ta", "திங்கட்கிழமை சாயங்காலம்", "ஆபீஸுக்கு அனுப்புங்க", "வேண்டாம், என் வீட்டுக்கே", "ஆமா"),
    ("te", "సోమవారం సాయంత్రం", "మా అన్న ఇంటికి పంపండి", "వద్దు, మా ఇంటికే తీసుకురండి", "అవును"),
    ("bn", "সোমবার সন্ধ্যায়", "বাবার বাড়িতে পাঠান", "না, আমার বাড়িতেই দিন", "হ্যাঁ"),
    ("mr", "सोमवारी संध्याकाळी", "बाबांच्या घरी पाठवा", "नको, माझ्या घरीच द्या", "हो"),
    ("kn", "ಸೋಮವಾರ ಸಂಜೆ", "ಆಫೀಸಿಗೆ ಕಳಿಸಿ", "ಬೇಡ, ನಮ್ಮ ಮನೆಗೇ ತನ್ನಿ", "ಹೌದು"),
    ("ml", "തിങ്കളാഴ്ച വൈകുന്നേരം", "അമ്മയുടെ വീട്ടിലേക്ക് അയക്കൂ", "വേണ്ട, എന്റെ വീട്ടിൽ തന്നെ മതി", "അതെ"),
    ("gu", "સોમવારે સાંજે", "પપ્પાના ઘરે મોકલો", "ના, મારા ઘરે જ આપો", "હા"),
    ("pa", "ਸੋਮਵਾਰ ਸ਼ਾਮ ਨੂੰ", "ਪਾਪਾ ਦੇ ਘਰ ਭੇਜ ਦਿਓ", "ਨਹੀਂ, ਮੇਰੇ ਘਰ ਹੀ ਦਿਓ", "ਹਾਂ"),
    ("or", "ସୋମବାର ସନ୍ଧ୍ୟାରେ", "ବାପାଙ୍କ ଘରକୁ ପଠାନ୍ତୁ", "ନା, ମୋ ଘରକୁ ଆଣନ୍ତୁ", "ହଁ"),
    ("as", "সোমবাৰে সন্ধিয়া", "দেউতাৰ ঘৰলৈ পঠাওক", "নালাগে, মোৰ ঘৰলৈ আনক", "হয়"),
    ("ur", "پیر کو شام", "ابو کے گھر بھیج دیں", "نہیں، میرے گھر ہی بھیجیں", "جی ہاں"),
]


@pytest.mark.parametrize(("language", "time", "elsewhere", "back", "agrees"), TAKES_BACK)
def test_no_right_here_at_home_goes_on_with_the_time(client, fake, tenant_key, sf, language, time, elsewhere, back, agrees):
    """Relay kept asking for the other address, or took "வேண்டாம், அதே முகவரி" for a return."""
    ndr = seed_ndr(fake, tenant_key, reason="CUSTOMER_NOT_REACHABLE", language=language)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    for text in (time, elsewhere, back):
        say(client, conv_id, text)
        assert _written(sf) == []
    say(client, conv_id, agrees)
    assert _written(sf) == ["reattempt"]
    shipment = _in_the_tms(fake, tenant_key, ndr["awb"])
    assert (shipment["next_attempt"]["date"], shipment["next_attempt"]["slot"]) == ("2027-01-11", "evening")
    assert "address" not in shipment  # nothing was written to it


def test_a_refusal_of_the_parcel_is_still_a_refusal(client, fake, tenant_key, sf):
    _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", "en", "deliver it to my office", "no, i don't want it, cancel the order", "yes")
    assert _written(sf) == ["rto"]


@pytest.mark.parametrize("says", ["no landmark there", "my home is new, near the park", "which home address do you have?", "House 9"])
def test_what_does_not_take_the_other_place_back(client, fake, tenant_key, sf, says):
    *_, reply = _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", "en", "monday evening", "deliver it to my office", says)
    assert "same address" not in reply[-1] and _written(sf) == []


def test_an_address_with_a_fault_is_not_kept_by_a_bare_no(client, fake, tenant_key, sf):
    *_, reply = _chat(client, fake, tenant_key, "ADDRESS_ISSUE", "en", "send it to my brother's house", "no")
    assert "same address" not in reply[-1]


def test_the_address_on_the_order_said_again_changes_nothing(client, fake, tenant_key, sf):
    _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", "en", f"{ADDRESS_LINE}, Testpur {PINCODE}, monday evening", "yes")
    assert _written(sf) == ["reattempt"]


def test_stop_and_a_return_count_more_than_an_address(client, fake, tenant_key, sf):
    _chat(client, fake, tenant_key, "CUSTOMER_REFUSED", "en", "cancel it, i don't want it. i live at 14 Rose Lane, near SBI bank, Pune 411014 now", "yes")
    _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", "en", "stop messaging me at 14 Rose Lane, near SBI bank, Pune 411014")
    assert _written(sf) == ["rto", "opt_out"]


@pytest.mark.parametrize(
    ("language", "says"),
    [
        ("en", "send it to 14 Rose Lane, near SBI bank"), ("en", "deliver to Flat 302, Green Park Apartments, near City Mall"), ("en", "redirect it to 5, Lake View Road"),
        ("hinglish", "14 Rose Lane, SBI ke paas bhej do"), ("hi", "मकान 7, गुलाब गली, पुणे भेज दीजिए"), ("ta", "எண் 7, ரோஜா தெரு, சென்னைக்கு அனுப்புங்க"),
    ],
)  # fmt: skip
def test_a_street_without_its_pin_code_gets_one_question(client, fake, tenant_key, sf, language, says):
    [reply] = _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", language, says)
    assert "PIN" in reply[-1] or "पिन" in reply[-1] or "பின்" in reply[-1]
    assert _written(sf) == []


@pytest.mark.parametrize(
    ("language", "says"),
    [
        ("en", "deliver at 2nd floor"), ("en", "deliver to flat 14, 2nd floor"), ("en", "bring it to tower B, 4th floor"), ("en", "deliver at gate 3"),
        ("en", "bring it by 5 on monday"), ("en", "deliver between 4 and 6"), ("hinglish", "kal shaam 5 baje bhej do"), ("hi", "दूसरी मंजिल पर भेज दो"),
        ("ta", "2வது மாடிக்கு கொண்டு வாங்க"),
    ],
)  # fmt: skip
def test_a_floor_a_gate_or_a_time_is_no_other_address(client, fake, tenant_key, sf, language, says):
    [reply] = _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", language, says)
    assert not ("PIN" in reply[-1] or "पिन" in reply[-1] or "பின்" in reply[-1])
    assert _written(sf) == []


@pytest.mark.parametrize("text", ["411014", "my pin code is 411014", "order 411014, monday evening", "OTP 411014 for 2 parcels", "call 411014 at 5", "bring it to Pune 411014", "flat 14", "14 Rose Lane"])
def test_what_is_no_address_by_itself(text):
    assert not address_in(text)


HERE_NOW = [
    ("en", "we are at my sister's place for her engagement and i missed the call. please send it on monday evening"),
    ("en", "I'm at Flat 12B, Test Lane 4, near Green Park Metro. bring it on monday evening"),
    ("en", "i went to my brother's house, so bring it on monday evening"),
    ("en", "we're all at my parents house till sunday, deliver on monday evening"),
    ("en", "i was staying at my brother's house deliver it on monday evening"), ("en", "im at my moms house right now. can you come on monday evening"),
    ("hinglish", "didi ke ghar gayi thi, somvaar shaam ko bhej do"), ("hinglish", "abhi papa ke ghar pe hoon, somvaar shaam ko bhej dena"),
    ("hinglish", "Flat 12B, Test Lane 4 mein rehta hoon, somvaar shaam ko bhej do"),
    ("hi", "मैं दीदी के घर हूँ, सोमवार शाम को भेज दीजिए"), ("hi", "मम्मी के घर गई थी, सोमवार शाम को भेज दो"),
    ("ta", "அக்கா வீட்டுக்கு போயிருந்தேன், திங்கட்கிழமை மாலை அனுப்புங்க"), ("ta", "அக்கா வீட்ல இருக்கேன், திங்கட்கிழமை மாலை அனுப்புங்க"),
    ("te", "అక్క ఇంటికి వెళ్ళాను, సోమవారం సాయంత్రం పంపండి"), ("mr", "ताईच्या घरी गेलो होतो, सोमवारी संध्याकाळी पाठवा"),
    ("bn", "দিদির বাড়িতে আছি, সোমবার সন্ধ্যায় পাঠান"), ("gu", "બહેનના ઘરે છું, સોમવારે સાંજે મોકલો"), ("pa", "ਭੈਣ ਦੇ ਘਰ ਗਿਆ ਸੀ, ਸੋਮਵਾਰ ਸ਼ਾਮ ਨੂੰ ਭੇਜੋ"),
]  # fmt: skip


@pytest.mark.parametrize(("language", "says"), HERE_NOW)
def test_where_they_are_is_not_where_the_parcel_goes(client, fake, tenant_key, sf, language, says):
    _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", language, says, "yes")
    assert _written(sf) == ["reattempt"]


def test_a_number_and_a_flat_told_to_the_courier_change_nothing(client, fake, tenant_key):
    says = "Courier never called me. I'm at Flat 12B, Test Lane 4, near Green Park Metro. Ask him to call before coming"
    [reply] = _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", "en", says)
    assert "PIN" not in reply[-1] and "address" not in reply[-1]


@pytest.mark.parametrize(
    ("language", "says"),
    [
        ("en", "I'm at my sister's place, send it there on monday evening"), ("en", "i'm at 14 Rose Lane near SBI bank, please deliver here"),
        ("en", "i was at home but now deliver to my brother's house"), ("en", "we are at my sister's place so bring it here on monday evening"),
        ("en", "my office is shut. i am out of town, send it to my brother's house"), ("hinglish", "papa ke ghar hoon, wahin bhej do"),
        ("hinglish", "main ghar pe nahi hoon, bhai ke ghar bhej do"), ("hi", "मैं दीदी के घर हूँ, वहीं भेज दीजिए"),
        ("ta", "அக்கா வீட்ல இருக்கேன், அங்க அனுப்புங்க"), ("te", "నాన్న ఇంటికి పంపండి, నేను అక్కడే ఉన్నాను"),
    ],
)  # fmt: skip
def test_send_it_there_is_another_address(client, fake, tenant_key, sf, language, says):
    [reply] = _chat(client, fake, tenant_key, "CUSTOMER_NOT_REACHABLE", language, says)
    assert _written(sf) == []
    assert any(word in reply[-1] for word in ("address", "PIN", "पता", "पिन", "முகவரி", "பின்", "పిన్"))
