"""Relay's own test TMS for the demo, for the hours in which the TMS sandbox takes no new shipments.

On 26 December the sandbox answered HTTP 500 to every write, and a new visitor could not open the
demo. A shipment that the sandbox refuses is made here instead. The desk says so, and its number
starts with RLT. The next shipment is tried in the sandbox again.

It is the fake TMS of the tests (core.py). One row for each demo account holds what the tests keep
in memory, so that every server instance sees the same shipment. Only demo accounts can reach it:
an evaluator's key and a company's TMS always go to the TMS itself.

A visitor can also ask for a shipment that loses a reply: the first change is made here, and the
answer to it never arrives. That shows how Relay finds out, with no chance of a second booking.
"""

from __future__ import annotations

import secrets
from typing import Any

import httpx
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import sessionmaker

from relay.core.clock import Clock
from relay.db.models import TestTms
from relay.simulators.faketms.core import FakeTmsCore
from relay.simulators.faketms.synthetic import seed_tenant
from relay.simulators.faketms.transport import fake_tms_transport

AWB = "RLT"  # its shipments
_KEY = "relay_test_"  # an account the sandbox has not made yet
LOSES = "loses"  # in the stored account: shipments whose next change gets no answer
FEED = 40  # failed deliveries a new account can load, as in the sandbox


def new_key() -> str:
    return _KEY + secrets.token_hex(16)


def is_ours(key: str) -> bool:
    return key.startswith(_KEY)


class StoredTms:
    """The test TMS of one demo account. It goes by Relay's own name for the account, so its
    shipments stay when the account moves from here to the sandbox and gets another key."""

    def __init__(self, sf: sessionmaker, clock: Clock, account: str):
        self.sf, self.clock, self.account = sf, clock, account

    @staticmethod
    def holds(key: str, awb: str) -> bool:
        """Whether a request belongs here and not in the sandbox."""
        return is_ours(key) or awb.startswith(AWB)

    def request(
        self, method: str, url: str, *, headers: dict[str, str], lose_reply: bool = False, **body: Any
    ) -> httpx.Response:
        """Answers as httpx.Client.request does."""
        request = httpx.Request(method, url, headers=headers, **body)
        key = headers["Authorization"].removeprefix("Bearer ")
        with self.sf.begin() as session:
            session.execute(insert(TestTms).values(account=self.account, updated_at=self.clock.now()).on_conflict_do_nothing())
            row = session.get(TestTms, self.account, with_for_update=True)
            core = FakeTmsCore(self.clock, awb_prefix=AWB)
            core.load(key, row.state)
            if row.state is None and is_ours(key):
                seed_tenant(core, key, FEED, clock=self.clock, awb_prefix=AWB, ndr_prefix="RLT-NDR-")
            response = fake_tms_transport(core).handle_request(request)
            loses = [awb for awb in (row.state or {}).get(LOSES, []) if awb not in url or method == "GET" or not response.is_success]
            lost = len(loses) < len((row.state or {}).get(LOSES, []))
            if lose_reply:
                loses.append(response.json()["awb"])
            row.state, row.updated_at = {**core.dump(key), **({LOSES: loses} if loses else {})}, self.clock.now()
        if lost:  # after the change was stored, as when the connection breaks on the way back
            raise httpx.ReadTimeout("the reply was lost, as asked for", request=request)
        response.request = request
        return response

    def shipment(self, key: str, reason: str, language: str, lose_reply: bool = False) -> dict[str, Any]:
        """A failed delivery made to order, as Sandbox.shipment gives it."""
        body, headers = {"reason_code": reason, "language": language}, {"Authorization": f"Bearer {key}"}
        return self.request("POST", "http://test-tms/v1/sandbox/ndr", json=body, headers=headers, lose_reply=lose_reply).json()
