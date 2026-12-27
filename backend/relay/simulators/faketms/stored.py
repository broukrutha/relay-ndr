"""Relay's own test TMS for the demo, for the hours in which the TMS sandbox takes no new shipments.

On 26 December the sandbox answered HTTP 500 to every write, and a new visitor could not open the
demo. A shipment that the sandbox refuses is made here instead. The desk says so, and its number
starts with RLT. The next shipment is tried in the sandbox again.

It is the fake TMS of the tests (core.py). One row for each demo account holds what the tests keep
in memory, so that every server instance sees the same shipment. Only demo accounts can reach it:
an evaluator's key and a company's TMS always go to the TMS itself.

A shipment that was made or imported while the sandbox still worked moves here when the sandbox
refuses a change to it three times (writeback/runner.py), with everything the sandbox had recorded.

A visitor can also ask for a shipment that loses a reply: the first change is made here, and the
answer to it never arrives. That shows how Relay finds out, with no chance of a second booking.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from typing import Any

import httpx
from sqlalchemy import ColumnElement, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from relay.core.clock import Clock
from relay.core.crypto import Vault
from relay.db.models import TestTms
from relay.simulators.faketms.core import FakeTmsCore
from relay.simulators.faketms.synthetic import seed_tenant
from relay.simulators.faketms.transport import fake_tms_transport

AWB = "RLT"  # its shipments
_KEY = "relay_test_"  # an account the sandbox has not made yet
LOSES = "loses"  # in the stored account: shipments whose next change gets no answer
PERSONAL = ("customer", "address", "customer_name", "customer_phone")
STREET = ("line1", "landmark")
FEED = 40  # failed deliveries a new account can load, as in the sandbox


def has(awb: Any) -> ColumnElement[bool]:
    """Whether this account's test TMS holds the shipment, for a query on TestTms."""
    return TestTms.state["shipments"].op("?")(awb)


def new_key() -> str:
    return _KEY + secrets.token_hex(16)


def is_ours(key: str) -> bool:
    return key.startswith(_KEY)


def _without_street(entry: dict[str, Any]) -> dict[str, Any]:
    """The sandbox repeats a new address in the shipment's history."""
    return {**entry, "detail": ""} if "ADDRESS" in str(entry.get("event")) else entry


def _each(value: Any, change: Callable[[dict[str, Any]], dict[str, Any]]) -> Any:
    """`change` made to every part of a stored account. An address stands in the shipment, and once
    more in the answer that is kept for a repeated request."""
    if isinstance(value, (list, tuple)):
        return [_each(item, change) for item in value]
    return change({name: _each(item, change) for name, item in value.items()}) if isinstance(value, dict) else value


class StoredTms:
    """The test TMS of one demo account. It goes by Relay's own name for the account, so its
    shipments stay when the account moves from here to the sandbox and gets another key."""

    def __init__(self, sf: sessionmaker, clock: Clock, account: str, vault: Vault | None = None):
        self.sf, self.clock, self.account, self.vault = sf, clock, account, vault

    def _seal(self, part: dict[str, Any]) -> dict[str, Any]:
        """The street is stored encrypted, as everywhere in Relay, and shown again as the sandbox shows it."""
        street = {name: part.pop(name) for name in STREET if name in part}
        return {**part, "sealed": self.vault.encrypt_json(street)} if self.vault and street else part

    def _unseal(self, part: dict[str, Any]) -> dict[str, Any]:
        sealed = part.pop("sealed", None)
        return {**part, **self.vault.decrypt_json(sealed)} if self.vault and sealed else part

    def holds(self, key: str, awb: str) -> bool:
        """Whether a request belongs here and not in the sandbox."""
        if is_ours(key) or awb.startswith(AWB):
            return True
        if awb.startswith("/"):  # the list or a PIN code, not one shipment
            return False
        with self.sf() as session:
            return bool(session.scalar(select(has(awb.split("/")[0])).where(TestTms.account == self.account)))

    def take(self, key: str, shipment: dict[str, Any], ndrs: list[dict[str, Any]]) -> bool:
        """Go on with a shipment of the sandbox here. Names, phones and streets stay out."""
        with self.sf.begin() as session:
            core, row = self._open(session, key)
            shipment = {**shipment, "timeline": [_without_street(entry) for entry in shipment.get("timeline") or []]}
            shipment.pop("address", None)
            core.adopt(key, shipment, [{k: v for k, v in ndr.items() if k not in PERSONAL} for ndr in ndrs])
            row.state, row.updated_at = {**(row.state or {}), **_each(core.dump(key), self._seal)}, self.clock.now()
        return True

    def _open(self, session: Session, key: str) -> tuple[FakeTmsCore, TestTms]:
        session.execute(insert(TestTms).values(account=self.account, updated_at=self.clock.now()).on_conflict_do_nothing())
        row = session.get(TestTms, self.account, with_for_update=True)
        core = FakeTmsCore(self.clock, awb_prefix=AWB)
        core.repeats_streets = False
        core.load(key, _each(row.state, self._unseal))
        return core, row

    def request(
        self, method: str, url: str, *, headers: dict[str, str], lose_reply: bool = False, **body: Any
    ) -> httpx.Response:
        """Answers as httpx.Client.request does."""
        request = httpx.Request(method, url, headers=headers, **body)
        key = headers["Authorization"].removeprefix("Bearer ")
        with self.sf.begin() as session:
            core, row = self._open(session, key)
            if row.state is None and is_ours(key):
                seed_tenant(core, key, FEED, clock=self.clock, awb_prefix=AWB, ndr_prefix="RLT-NDR-")
            response = fake_tms_transport(core).handle_request(request)
            loses = [awb for awb in (row.state or {}).get(LOSES, []) if awb not in url or method == "GET" or not response.is_success]
            lost = len(loses) < len((row.state or {}).get(LOSES, []))
            if lose_reply:
                loses.append(response.json()["awb"])
            row.state, row.updated_at = {**_each(core.dump(key), self._seal), **({LOSES: loses} if loses else {})}, self.clock.now()
        if lost:  # after the change was stored, as when the connection breaks on the way back
            raise httpx.ReadTimeout("the reply was lost, as asked for", request=request)
        response.request = request
        return response

    def shipment(self, key: str, reason: str, language: str, lose_reply: bool = False) -> dict[str, Any]:
        """A failed delivery made to order, as Sandbox.shipment gives it."""
        body, headers = {"reason_code": reason, "language": language}, {"Authorization": f"Bearer {key}"}
        return self.request("POST", "http://test-tms/v1/sandbox/ndr", json=body, headers=headers, lose_reply=lose_reply).json()
