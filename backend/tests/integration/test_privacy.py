"""No customer PII or tenant keys in logs, audit events or error bodies."""

from __future__ import annotations

import json
import logging

from sqlalchemy import select

from relay.core.privacy import redact
from relay.db.models import Event
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import ADDRESS_LINE, CUSTOMER_NAME, CUSTOMER_PHONE, PINCODE, say, seed_ndr, start


def test_redaction_masks_phones_pincodes_emails_and_bearer_tokens():
    text = "call +91 9876543210 or 9876543210, pin 560034, a@b.co, Authorization: Bearer tk_abc.def"
    out = redact(text)
    for secret in ("9876543210", "560034", "a@b.co", "tk_abc.def"):
        assert secret not in out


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
