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
    phone: str = CUSTOMER_PHONE,
    items: list[dict[str, Any]] | None = None,
    payment_mode: str = "COD",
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
        "payment_mode": payment_mode,
        "cod_amount": 799.0 if payment_mode == "COD" else None,
        "customer": {"name": CUSTOMER_NAME, "phone": phone, "preferred_language": language},
        "address": {"line1": ADDRESS_LINE, "city": "Testpur", "pincode": PINCODE},
        "items": items or [{"sku": "TEST-1", "qty": 1}],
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


def practice_chat(client, reason: str, language: str, *, browser: str = "a" * 32, **extra):
    """A shipment on a visitor's practice desk, and its customer's own chat.

    Returns (conversation id, desk headers, read, send)."""
    desk = {"Authorization": "Bearer demo_" + browser}
    made = client.post("/api/preview/demo", headers=desk, json={"reason": reason, "language": language, **extra})
    assert made.status_code == 200, made.text
    cid = made.json()["conversation_id"]
    link = client.get(f"/api/preview/conversations/{cid}/link", headers=desk).json()["link"]
    customer = {"Authorization": "Bearer " + link.rpartition(".")[2]}

    def read():
        response = client.get("/api/chat/" + cid, headers=customer)
        assert response.status_code == 200, response.text
        return response.json()

    def send(text, **extra):
        response = client.post("/api/chat/" + cid, headers=customer, json={"text": text, **extra})
        assert response.status_code == 200, response.text
        return response.json()["chat"]

    return cid, desk, read, send


def expect_deferred(client, cid: str, text: str) -> None:
    """A test deliberately interrupted the write. A caller can retry later."""
    response = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": text})
    assert response.status_code == 503 and int(response.headers["Retry-After"]) > 0
