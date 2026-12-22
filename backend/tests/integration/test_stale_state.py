"""A shipment can change in the TMS while a customer is still chatting.

Live finding (sandbox, 2026-12-22): after RTO_CONFIRMED the TMS still accepted
a re-attempt and flipped the shipment back to REATTEMPT_SCHEDULED. The fake
TMS reproduces that, so only Relay's pre-write check stands between a late
"yes" and a reversed return. Each test changes the shipment behind Relay's
back, then lets the customer confirm.
"""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy import select

from relay.db.models import Action, Conversation, Event, Message
from relay.integrations.tms.status import is_terminal, write_blocker
from tests.support.factories import say, seed_ndr, start


def _shipment(fake, key, awb):
    return fake._tenants[key].shipments[awb]


def _events(sf, conv_id):
    with sf() as db:
        return [e.kind for e in db.scalars(select(Event).where(Event.conversation_id == conv_id).order_by(Event.id))]


def test_status_vocabulary():
    assert is_terminal("RTO_CONFIRMED") and is_terminal("rto") and is_terminal("DELIVERED")
    assert not is_terminal("NDR") and not is_terminal("REATTEMPT_SCHEDULED") and not is_terminal(None)
    assert write_blocker({"status": "NDR", "opted_out": True}) == "opted_out"
    assert write_blocker({"status": "RTO_CONFIRMED"}) == "status_rto_confirmed"
    assert write_blocker({"status": "SOMETHING_NEW"}) is None  # unknown values never block alone


def test_fake_tms_reproduces_the_live_reattempt_after_rto_hazard(fake, transport, tenant_key):
    """Control: without Relay's check the TMS itself does not refuse."""
    from relay.integrations.tms.client import TmsClient

    ndr = seed_ndr(fake, tenant_key)
    with TmsClient("http://tms.test", tenant_key, transport=transport) as tms:
        tms.resolve(ndr["awb"], "rto", {"reason": "test"}, "k-rto")
        result = tms.reattempt(ndr["awb"], {"date": "2027-01-09", "slot": "morning", "note": "x"}, "k-re")
    assert result.status_code == 200 and result.body["status"] == "REATTEMPT_SCHEDULED"


@pytest.mark.parametrize("status", ["RTO_CONFIRMED", "DELIVERED"])
def test_late_confirmation_never_reverses_a_terminal_shipment(client, fake, tenant_key, sf, status):
    ndr = seed_ndr(fake, tenant_key)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "kal subah")
    _shipment(fake, tenant_key, ndr["awb"])["status"] = status  # changed by another channel

    replies = say(client, conv_id, "haan")

    assert fake.bookings(tenant_key) == []
    assert fake.writes("/reattempt") == []
    assert replies and "book ho gayi" not in " ".join(replies)
    with sf() as db:
        action = db.scalars(select(Action).where(Action.kind == "reattempt")).one()
        conv = db.get(Conversation, conv_id)
        assert action.status == "failed" and action.last_error.startswith("shipment changed")
        assert (conv.state, conv.escalation_reason) == ("escalated", "shipment_state_changed")
    assert "action.blocked_stale_state" in _events(sf, conv_id)


def test_opt_out_recorded_in_the_tms_silences_relay(client, fake, tenant_key, sf):
    """An opt-out made elsewhere is authoritative: no write and no more messages."""
    ndr = seed_ndr(fake, tenant_key)
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "kal subah")
    _shipment(fake, tenant_key, ndr["awb"])["opted_out"] = True

    assert say(client, conv_id, "haan") == []
    assert say(client, conv_id, "hello?") == []
    assert fake.bookings(tenant_key) == []
    with sf() as db:
        conv = db.get(Conversation, conv_id)
        assert conv.opted_out and conv.state == "opted_out"
        last = db.scalars(select(Message).where(Message.conversation_id == conv_id).order_by(Message.id)).all()[-1]
        assert last.actor == "customer"


@pytest.mark.parametrize(
    "reason,turn,confirm,path",
    [
        ("COD_NOT_READY", "Please send the payment link", "Yes", "/payment-mode"),
        ("ADDRESS_ISSUE", "Flat 9, Main Road, near Test Park, 110042", "Yes", "/address"),
    ],
)
def test_resolution_writes_are_checked_too(client, fake, tenant_key, sf, reason, turn, confirm, path):
    ndr = seed_ndr(fake, tenant_key, reason=reason, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, turn)
    _shipment(fake, tenant_key, ndr["awb"])["status"] = "RTO_CONFIRMED"
    say(client, conv_id, confirm)
    assert fake.writes(path) == []
    with sf() as db:
        assert db.get(Conversation, conv_id).escalation_reason == "shipment_state_changed"


def test_uncertain_reattempt_is_not_resent_once_the_shipment_is_returned(
    client, fake, transport, tenant_key, sf, monkeypatch
):
    """The POST fails with an unknown outcome, and before reconciliation the
    shipment is RTO'd with no sign of our write. Relay must not resend into a
    returned shipment (the live TMS would accept it and undo the return)."""
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "tomorrow morning")
    original, fired = transport.handle_request, []

    def returned_meanwhile(request):
        if request.method == "POST" and request.url.path.endswith("/reattempt") and not fired:
            fired.append(True)
            _shipment(fake, tenant_key, ndr["awb"])["status"] = "RTO_CONFIRMED"
            return httpx.Response(500, json={"error": {"code": "INTERNAL"}}, request=request)
        return original(request)

    monkeypatch.setattr(transport, "handle_request", returned_meanwhile)
    say(client, conv_id, "yes")

    assert fired and fake.bookings(tenant_key) == []
    with sf() as db:
        action = db.scalars(select(Action).where(Action.kind == "reattempt")).one()
        assert action.status == "failed" and "shipment changed" in (action.last_error or "")
    kinds = _events(sf, conv_id)
    assert "action.outcome_unknown" in kinds and "action.blocked_stale_state" in kinds


@pytest.mark.parametrize(
    "reason,ask,unclear",
    [
        ("CUSTOMER_REFUSED", "I don't want this parcel. Send it back.", "yes yes yes book all slots for all my orders"),
        ("COD_NOT_READY", "Please send the payment link", "ok but first tell me why my order was late again"),
    ],
)
def test_a_yes_buried_in_another_request_does_not_confirm_a_return_or_payment(
    client, fake, tenant_key, sf, reason, ask, unclear
):
    """Found by the conversation fuzzer: any message containing a yes-word
    confirmed an RTO or prepaid switch, including one asking for delivery."""
    ndr = seed_ndr(fake, tenant_key, reason=reason, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, ask)
    assert say(client, conv_id, unclear)  # asked again
    assert fake.writes("/rto") == [] and fake.writes("/payment-mode") == []
    with sf() as db:
        assert db.scalars(select(Action)).all() == []
        assert db.get(Conversation, conv_id).state == "awaiting_confirmation"
