"""Mixed-language corrections and contact preferences, using invented messages."""
import pytest
from sqlalchemy import select

from relay.conversation.address import address_fields
from relay.core.capability import chat_key
from relay.db.models import Action, Conversation
from tests.support.factories import say, seed_ndr, start


@pytest.mark.parametrize("text", [
    "Yes, call me first before you book it",
    "Yes, call me before confirming",
    "haan, booking se pehle call karo",
    "हाँ, बुक करने से पहले फोन करना",
    "ஆம், பதிவு செய்யும் முன் அழைக்கவும்",
])
def test_conditional_agreement_never_changes_the_shipment(client, fake, tenant_key, text, sf):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, cid, "tomorrow evening")
    assert say(client, cid, text)
    with sf() as db:
        assert not db.scalar(select(Action.id))
    assert not fake.writes("/reattempt")


@pytest.mark.parametrize("update, expected", [
    ("500085 is wrong, use 500081", "500081"),
    ("500085 nahi, 500081", "500081"),
    ("५०००८५ गलत है, ५०००८१ सही है", "500081"),
    ("500085 இல்லை, 500081", "500081"),
    ("500081, not 500085", "500081"),
    ("500085 or 500081", None),
    ("500085 nahi", None),
])
def test_pin_corrections_preserve_the_street(update, expected):
    draft = {"line1": "Flat 12, Sample Lane", "landmark": "Test Place", "pincode": "500085"}
    data, ask = address_fields(update, draft, "Hyderabad")
    assert data.get("pincode") == expected
    assert data["line1"] == draft["line1"] and data["landmark"] == draft["landmark"]
    assert ask in ("pin", "pin_missing") if not expected else ask is None


@pytest.mark.parametrize("language, request_time, decline, change, confirm", [
    ("en", "Tomorrow morning please", "Yes but not in the morning", "evening", "yes"),
    ("hinglish", "kal subah", "subah nahi", "shaam", "haan"),
    ("hi", "कल सुबह", "सुबह नहीं", "शाम", "हाँ"),
    ("ta", "நாளை காலை", "காலை வேண்டாம்", "மாலை", "ஆம்"),
])
def test_declining_one_slot_keeps_the_day_but_withdraws_consent(
    client, fake, tenant_key, sf, language, request_time, decline, change, confirm,
):
    awb = seed_ndr(fake, tenant_key, language=language)["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, request_time)
    say(client, cid, decline)
    with sf() as db:
        conv = db.get(Conversation, cid)
        assert conv.state == "collecting" and conv.proposal_date is None and conv.proposal_slot is None
        assert conv.draft["date"] == "2027-01-09" and conv.draft["without"] == ["morning"]
    say(client, cid, change)
    assert not fake.writes("/reattempt")
    say(client, cid, confirm)
    assert [(b["date"], b["slot"]) for b in fake.bookings(tenant_key, awb)] == [("2027-01-09", "evening")]


def test_withdrawn_day_does_not_return_on_a_slot_only_reply(client, fake, tenant_key):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    for turn in ("tomorrow morning", "not tomorrow morning", "evening", "yes"):
        say(client, cid, turn)
    assert not fake.writes("/reattempt")


def test_rejected_pin_is_never_queried_or_written(client, tenant_key, fake):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE", language="en")["awb"])
    say(client, cid, "Flat 12, Sample Lane, near Test Park, Hyderabad 500085 is wrong, use 500081")
    assert [r.path for r in fake.request_log if "/pincodes/" in r.path] == ["/v1/pincodes/500081"]
    assert not fake.writes("/address")
    say(client, cid, "yes")
    [post] = fake.writes("/address")
    assert post.payload["pincode"] == "500081" and "wrong" not in str(post.payload)


@pytest.mark.parametrize("text", [
    "Please opt me out", "never ever text this number again", "I withdraw my consent to contact",
    "revoke my consent to receive messages", "opt me out of notifications",
    "ab kabhi message mat karna", "अब संपर्क नहीं करना", "இனி என்னைத் தொடர்பு கொள்ள வேண்டாம்",
])
def test_contact_withdrawal_silences_all_followups(text, client, fake, tenant_key, clock, engine, sf):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    assert say(client, cid, text) == []
    clock.advance(days=1)
    assert engine.followups() == 0
    assert say(client, cid, "hello") == []
    assert fake.opt_outs(tenant_key) == [awb]
    with sf() as db:
        assert db.get(Conversation, cid).opted_out


def test_stop_has_priority_over_chat_throttle(client, engine, fake, tenant_key, monkeypatch):
    from relay.api.routes import chat

    awb = seed_ndr(fake, tenant_key)["awb"]
    cid, _ = start(client, tenant_key, awb)
    monkeypatch.setattr(chat, "MESSAGES_PER_MINUTE", 1)
    headers = {"Authorization": "Bearer " + chat_key(engine.vault, cid)}

    def send(text):
        return client.post("/api/chat/" + cid, json={"text": text}, headers=headers)
    assert send("hello").status_code == 200
    assert send("again").status_code == 429
    assert send("STOP").status_code == 200
    assert fake.opt_outs(tenant_key) == [awb]
