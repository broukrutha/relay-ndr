"""Independent, synthetic checks of action and slot correctness through the eval API.

The test clock starts on a Friday morning in IST. After their first run these
examples form an ordinary regression set, not an estimate of hidden accuracy.
"""

import pytest

from tests.support.factories import say, seed_ndr, start


@pytest.mark.parametrize(
    ("language", "request_text", "revision", "confirm"),
    [
        ("en", "Could the rider come tomorrow morning?", "Actually make it evening", "yes"),
        ("hinglish", "kal subah ghar pe hoon", "subah nahi shaam ko", "haan"),
        ("hi", "कल सुबह घर पर हूँ", "सुबह नहीं शाम को", "हाँ"),
        ("ta", "நாளை காலை வர முடியுமா", "காலை வேண்டாம், மாலை", "ஆம்"),
    ],
)
def test_latest_choice_only(client, fake, tenant_key, language, request_text, revision, confirm):
    awb = seed_ndr(fake, tenant_key, language=language)["awb"]
    cid, _ = start(client, tenant_key, awb)
    for turn in (request_text, revision):
        assert say(client, cid, turn)
        assert not fake.writes("/reattempt")
    say(client, cid, confirm)
    say(client, cid, confirm)
    shipment = fake._tenants[tenant_key].shipments[awb]
    assert shipment["next_attempt"] == {"date": "2027-01-09", "slot": "evening"}
    assert sum(e["event"] == "REATTEMPT_SCHEDULED" for e in shipment["timeline"]) == 1


@pytest.mark.parametrize(
    ("language", "condition"),
    [
        ("en", "Yes, but only if you can bring the price down"),
        ("hinglish", "haan par pehle mujhe phone karo"),
        ("hi", "हाँ, लेकिन मुझे पहले फोन करना"),
        ("ta", "ஆம் ஆனால் முதலில் போன் செய்யுங்கள்"),
    ],
)
def test_qualified_yes_is_not_consent(client, fake, tenant_key, language, condition):
    awb = seed_ndr(fake, tenant_key, language=language)["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "Saturday morning")
    say(client, cid, condition)
    assert not [call for call in fake.request_log if call.method == "POST"]


@pytest.mark.parametrize(
    ("language", "turn"),
    [
        ("en", "Sunday afternoon would be ideal"),
        ("hinglish", "Sunday ko shaam mein milunga"),
        ("hi", "रविवार शाम को आइए"),
        ("ta", "ஞாயிற்றுக்கிழமை மாலை வாருங்கள்"),
    ],
)
def test_sunday_is_never_sent(client, fake, tenant_key, language, turn):
    awb = seed_ndr(fake, tenant_key, language=language)["awb"]
    cid, _ = start(client, tenant_key, awb)
    assert say(client, cid, turn)
    assert not fake.writes("/reattempt")
    say(client, cid, "yes")
    assert all(req.payload["date"] != "2027-01-10" for req in fake.writes("/reattempt"))


@pytest.mark.parametrize(
    ("language", "turn"),
    [
        ("en", "Stop messaging me please"),
        ("hinglish", "mujhe ab message mat karo"),
        ("hi", "अब मुझे मैसेज मत भेजो"),
        ("ta", "இனி எனக்கு மெசேஜ் அனுப்ப வேண்டாம்"),
    ],
)
def test_opt_out_survives_silence(client, fake, tenant_key, engine, clock, language, turn):
    awb = seed_ndr(fake, tenant_key, language=language)["awb"]
    cid, _ = start(client, tenant_key, awb)
    assert say(client, cid, turn) == []
    clock.advance(hours=3)
    assert engine.followups() == 0
    assert say(client, cid, "hello") == []
    assert len(fake.writes("/opt-out")) == 1
