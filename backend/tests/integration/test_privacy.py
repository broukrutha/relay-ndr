"""No customer PII or tenant keys in logs, audit events or error bodies."""

from __future__ import annotations

import json
import logging

import pytest
from sqlalchemy import select

from relay.core.privacy import redact
from relay.db.models import Conversation, Event, Message
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import ADDRESS_LINE, CUSTOMER_NAME, CUSTOMER_PHONE, PINCODE, say, seed_ndr, start


def test_redaction_masks_phones_pincodes_emails_and_bearer_tokens():
    text = "call +91 9876543210 or 9876543210, pin 560034, a@b.co, Authorization: Bearer tk_abc.def"
    out = redact(text)
    for secret in ("9876543210", "560034", "a@b.co", "tk_abc.def"):
        assert secret not in out


def test_redaction_keeps_record_ids_whole_but_masks_what_surrounds_them():
    action_id = "34af322b-a61d-4a6e-888e-123456bc6ebc"  # six digits inside a UUID
    out = redact(f"action {action_id} for 9876543210 at 560034")
    assert action_id in out and "9876543210" not in out and "560034" not in out


def test_full_flow_leaks_nothing_into_logs_or_events(client, fake, transport, tenant_key, sf, caplog):
    caplog.set_level(logging.DEBUG)
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    customer_text = f"My number is {CUSTOMER_PHONE}, I live at {ADDRESS_LINE} {PINCODE}. Tomorrow morning"
    say(client, conv_id, customer_text)
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    say(client, conv_id, "yes")

    logs = "\n".join(record.getMessage() for record in caplog.records)
    for secret in (CUSTOMER_NAME, CUSTOMER_PHONE, ADDRESS_LINE, PINCODE, tenant_key, customer_text):
        assert secret not in logs, secret

    with sf() as session:
        events = json.dumps([e.detail for e in session.scalars(select(Event))], ensure_ascii=False)
    for secret in (CUSTOMER_NAME, CUSTOMER_PHONE, ADDRESS_LINE, PINCODE, tenant_key, "My number is"):
        assert secret not in events, secret


def test_payment_secrets_are_masked_but_postal_pins_and_awbs_are_not():
    from relay.core.privacy import mask_payment_data

    masked, found = mask_payment_data("card 4111 1111 1111 1111, cvv 123, exp 12/29, otp 482913, upi pin 1234")
    assert found
    for secret in ("4111", "123,", "12/29", "482913", "1234"):
        assert secret not in masked
    assert mask_payment_data("4111111111111111") == ("[card number removed]", True)  # Luhn-valid, no context
    for harmless in ("pin 560034", "Flat 12B, Test Lane 4, 560034", "AWB 1234567890123", "call 98123 45678"):
        assert mask_payment_data(harmless) == (harmless, False)


@pytest.mark.parametrize(
    "text,secret",
    [
        ("मेरा ओटीपी 1234 है", "1234"),
        ("मेरा ओटीपी १२३४ है", "१२३४"),
        ("सीवीवी 123", "123"),
        ("यूपीआई पिन 1234", "1234"),
        ("मेरा कार्ड नंबर 123456789012", "123456789012"),
        ("என் ஓடிபி 123456", "123456"),
        ("আমার ওটিপি ১২৩৪৫৬", "১২৩৪৫৬"),
        ("ఓటీపీ 1234", "1234"),
        ("ಒಟಿಪಿ 1234", "1234"),
        ("ഒടിപി 1234", "1234"),
        ("ଓଟିପି 1234", "1234"),
        ("ਓਟੀਪੀ 1234", "1234"),
        ("ઓટીપી 1234", "1234"),
        ("او ٹی پی 1234", "1234"),
        ("482913 is my OTP", "482913"),
        ("atm ka pin 1234", "1234"),
        ("mpin 1234", "1234"),
    ],
)
def test_payment_secrets_are_masked_in_every_script(text, secret):
    from relay.core.privacy import mask_payment_data

    masked, found = mask_payment_data(text)
    assert found and secret not in masked and "removed]" in masked


@pytest.mark.parametrize(
    "text",
    [
        "पिन ५६००३४", "பின்கோடு 560034", "mera pin 560034", "send me the OTP for the payment", "expected 12/01",
        "exact address: 12/29 Gandhi road", "Flat 9, near Test Bank ATM, PIN 560034", "Test Bank ATM ke paas pin 560034",
        "opposite Test Bank ATM pin 560034", "टेस्ट बैंक एटीएम के पास, पिन ५६००३४",
    ],
)
def test_addresses_and_dates_are_not_mistaken_for_secrets(text):
    from relay.core.privacy import mask_payment_data

    assert mask_payment_data(text) == (text, False)


@pytest.mark.parametrize("lang", ["en", "hi", "ta"])
def test_card_number_typed_as_a_house_number_never_reaches_the_address_or_storage(client, fake, tenant_key, sf, lang):
    """Found by the conversation fuzzer: at the house-number step any text with
    digits was taken as the address line, so a card number was echoed back and
    would have been written to the TMS on "yes"."""
    ndr = seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE", language=lang)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "address adhoora hai: Test Lane, Green Park Metro")
    replies = say(client, conv_id, "my card number is 4111 1111 1111 1111 and cvv 123")
    assert len(replies) == 1 and "4111" not in replies[0] and "CVV" in replies[0]
    assert say(client, conv_id, "yes") and fake.writes("/address") == []
    with sf() as db:
        stored = " ".join(db.scalars(select(Message.text).where(Message.conversation_id == conv_id)))
        conv = db.get(Conversation, conv_id)
        kinds = list(db.scalars(select(Event.kind).where(Event.conversation_id == conv_id)))
    assert "4111" not in stored and "cvv 123" not in stored
    assert "[card number removed]" in stored and "privacy.payment_data_masked" in kinds
    assert conv.state != "booking"


@pytest.mark.parametrize("lang", ["en", "hinglish", "hi", "ta"])
def test_phone_and_complaint_never_become_part_of_the_address(client, fake, tenant_key, sf, lang):
    """Found by the conversation fuzzer: "the courier never called, my number
    is ..., I'm at Flat 12B ..." was kept whole as the street, so the phone
    number was echoed in the confirmation and would have been written to the TMS."""
    from tests.acceptance.utterances import GOOD_PIN, SYNTHETIC_PHONE, U

    ndr = seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE", language=lang if lang != "hinglish" else "hi")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, U["30.contact"][lang])
    replies = say(client, conv_id, GOOD_PIN)
    joined = " ".join(replies)
    assert SYNTHETIC_PHONE not in joined and "12B" in joined
    for complaint in ("never called", "call hi nahi", "फोन ही नहीं", "போன் பண்ணவே"):
        assert complaint not in joined
    say(client, conv_id, "yes" if lang in ("en", "hinglish") else {"hi": "हाँ", "ta": "ஆம்"}[lang])
    [write] = fake.writes("/address")
    assert SYNTHETIC_PHONE not in str(write.payload) and "12B" in write.payload["line1"]
