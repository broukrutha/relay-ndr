"""Synthetic test data. Never derived from the private pilot pack."""

from __future__ import annotations

import itertools
from typing import Any

from relay.simulators.faketms.core import FakeTmsCore

_counter = itertools.count(1)

CUSTOMER_NAME = "Test Customer 4242"
CUSTOMER_PHONE = "9000004242"
ADDRESS_LINE = "House 42, Test Street 7"
PINCODE = "110042"


def seed_ndr(
    fake: FakeTmsCore,
    api_key: str,
    *,
    reason: str = "CUSTOMER_NOT_REACHABLE",
    language: str | None = "hi",
    awb: str | None = None,
    ndr_id: str | None = None,
    attempt_no: int = 1,
    remark: str = "Phone not reachable at door",
    brand: str = "Acme Test",
) -> dict[str, Any]:
    n = next(_counter)
    ndr = {
        "ndr_id": ndr_id or f"NDR-T{n:06d}",
        "awb": awb or f"AWBT{n:09d}",
        "brand": brand,
        "reason_code": reason,
        "courier_remark": remark,
        "attempt_no": attempt_no,
        "attempted_at": "2027-01-08T09:10:00+05:30",
        "payment_mode": "COD",
        "cod_amount": 799.0,
        "customer": {"name": CUSTOMER_NAME, "phone": CUSTOMER_PHONE, "preferred_language": language},
        "address": {"line1": ADDRESS_LINE, "city": "Testpur", "pincode": PINCODE},
        "items": [{"sku": "TEST-1", "qty": 1}],
    }
    fake.seed_ndr(api_key, ndr)
    return ndr


def start(client, api_key: str, awb: str) -> tuple[str, list[str]]:
    response = client.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": api_key})
    assert response.status_code == 200, response.text
    body = response.json()
    return body["conversation_id"], [m["text"] for m in body["messages"]]


def say(client, conversation_id: str, text: str) -> list[str]:
    response = client.post(f"/api/eval/conversations/{conversation_id}/messages", json={"text": text})
    assert response.status_code == 200, response.text
    return [m["text"] for m in response.json()["messages"]]
