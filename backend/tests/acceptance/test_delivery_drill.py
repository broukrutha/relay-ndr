"""Synthetic chats exercise the evaluator, then inspect the TMS independently."""

import pytest

from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import say, seed_ndr, start


@pytest.mark.parametrize("language, plan, confirm, withdraw", [
    ("en", "Can you come tomorrow morning?", "Yes please", "Please stop messaging me"),
    ("hinglish", "bhai kal subah ghar pe rahunga", "haan pakka", "mujhe message mat karo"),
    ("hi", "कल सुबह घर पर हूँ", "हाँ जी", "मुझे मैसेज मत करना"),
    ("ta", "நாளை காலை வீட்டில் இருப்பேன்", "ஆம்", "இனி மெசேஜ் அனுப்பாதீங்க"),
])
@pytest.mark.parametrize("fault", [Fault.COMMIT_THEN_500, Fault.COMMIT_THEN_TIMEOUT, Fault.RATE_LIMIT])
def test_confirm_once_then_withdraw(
    client, fake, tenant_key, transport, clock, engine, language, plan, confirm, withdraw, fault,
):
    awb = seed_ndr(fake, tenant_key, language=language)["awb"]
    cid, _ = start(client, tenant_key, awb)
    assert say(client, cid, plan)
    assert not fake.writes("/reattempt")
    transport.add(FaultRule("POST", "/reattempt", fault, retry_after=7))
    assert say(client, cid, confirm)
    booked = fake.bookings(tenant_key, awb)
    assert [(b["date"], b["slot"]) for b in booked] == [("2027-01-09", "morning")]
    assert transport.injected == [fault]
    assert say(client, cid, withdraw) == []
    assert fake.opt_outs(tenant_key) == [awb]
    clock.advance(days=1)
    assert engine.followups() == 0
