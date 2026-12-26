"""Run the public evaluator contract against a throttled transport."""
from datetime import timedelta

import pytest
from sqlalchemy import select

from relay.db.models import Action, Tenant
from relay.integrations.tms.client import TmsRateLimited
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import say, seed_ndr, start


@pytest.mark.parametrize("stop", [False, True])
def test_35_second_cooldown_finishes_inside_eval_request(client, fake, tenant_key, clock, transport, stop):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow evening")
    transport.add(FaultRule("POST", "/opt-out" if stop else "/reattempt", Fault.RATE_LIMIT, retry_after=35))
    before = clock.now()
    replies = say(client, cid, "STOP" if stop else "yes")
    assert clock.now() - before >= timedelta(seconds=35)
    if stop:
        assert replies == [] and fake.opt_outs(tenant_key) == [awb]
    else:
        assert "booked" in " ".join(replies) and len(fake.bookings(tenant_key, awb)) == 1


def test_unfinished_write_surfaces_backpressure_and_reuses_action(
    client, transport, fake, tenant_key, sf, clock,
):
    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow evening")
    transport.add(FaultRule("POST", "/reattempt", Fault.RATE_LIMIT, retry_after=75))
    url = f"/api/eval/conversations/{cid}/messages"
    response = client.post(url, json={"text": "yes"})
    assert response.status_code == 503 and int(response.headers["Retry-After"]) >= 1
    assert fake.bookings(tenant_key) == []
    clock.sleep(75)
    response = client.post(url, json={"text": "yes"})
    assert response.status_code == 200 and set(response.json()) == {"messages"}
    assert len(fake.bookings(tenant_key)) == 1
    with sf() as db:
        assert db.scalars(select(Action)).one().status == "verified"


def test_cooldown_is_shared_and_scoped_per_tenant(client, fake, tenant_key, sf, engine, transport, clock):
    awb = seed_ndr(fake, tenant_key)["awb"]
    start(client, tenant_key, awb)
    with sf() as db:
        tenant = db.scalar(select(Tenant))
    transport.add(FaultRule("GET", "/shipments/" + awb, Fault.RATE_LIMIT, retry_after=17))
    for _ in range(2):
        with engine.tms_for_tenant(tenant) as tms, pytest.raises(TmsRateLimited):
            tms.get_shipment(awb)
    other = fake.create_tenant("another")
    assert start(client, other, seed_ndr(fake, other)["awb"])[0]
    clock.advance(seconds=17)
    with engine.tms_for_tenant(tenant) as tms:
        assert tms.get_shipment(awb)["awb"] == awb


def test_absolute_retry_after_uses_the_shared_clock(client, fake, tenant_key, transport, clock, monkeypatch):
    from email.utils import format_datetime

    import httpx

    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    original = transport.handle_request
    first = clock.now()

    def throttled(request):
        monkeypatch.setattr(transport, "handle_request", original)
        when = format_datetime(first + timedelta(seconds=11), usegmt=True)
        return httpx.Response(429, headers={"Retry-After": when})

    monkeypatch.setattr(transport, "handle_request", throttled)
    assert start(client, tenant_key, awb)[0]
    assert clock.now() - first == timedelta(seconds=11)
