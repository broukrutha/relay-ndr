"""Work nobody presses a button for: what became of each booked delivery, whether
the background passes run, and what a desk knows before anyone was contacted."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from relay.db.models import Action, BrandSetting, Conversation, Event, Ndr, Tenant
from relay.ops import background, outcomes
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import say, seed_ndr, start


def booked(client, fake, key, **seed):
    ndr = seed_ndr(fake, key, language="en", **seed)
    cid, _ = start(client, key, ndr["awb"])
    say(client, cid, "tomorrow morning")
    assert "booked" in say(client, cid, "yes")[0]
    return ndr["awb"], cid


def in_tms(fake, key, awb, status):
    fake._tenants[key].shipments[awb]["status"] = status


def numbers(client, ops_headers):
    return client.get("/api/ops/metrics", headers=ops_headers).json()


def reads(fake, awb):
    return [r for r in fake.request_log if r.method == "GET" and r.path.endswith(awb)]


# --- final results -------------------------------------------------------------

@pytest.mark.parametrize("status, rescued", [("DELIVERED", 100.0), ("RTO_CONFIRMED", 0.0)])
def test_the_result_of_a_booked_delivery_arrives_without_a_button(
    client, engine, fake, tenant_key, ops_headers, clock, status, rescued
):
    awb, cid = booked(client, fake, tenant_key)
    in_tms(fake, tenant_key, awb, status)
    before = len(reads(fake, awb))
    background.run(engine, max_actions=5, budget_s=5)
    assert len(reads(fake, awb)) == before, "asked before the courier had been there"
    assert numbers(client, ops_headers)["rescued_pct"] is None

    clock.advance(hours=27)  # Saturday, 13:30: the morning is over
    background.run(engine, max_actions=5, budget_s=5)
    stats = numbers(client, ops_headers)
    assert stats["rescued_pct"] == rescued and stats["reattempts_pending_outcome"] == 0
    kinds = [e["kind"] for e in client.get(f"/api/ops/conversations/{cid}", headers=ops_headers).json()["timeline"]]
    assert kinds.count("shipment." + status.lower()) == 1

    asked = len(reads(fake, awb))
    clock.advance(days=1)
    background.run(engine, max_actions=5, budget_s=5)
    assert len(reads(fake, awb)) == asked, "a final result is not asked for again"


def test_a_delivery_still_on_its_way_is_asked_for_four_times_a_day_and_not_for_ever(client, engine, fake, tenant_key, clock):
    awb, _ = booked(client, fake, tenant_key)
    clock.advance(hours=27)
    with engine.sf.begin() as db:
        db.scalars(select(Tenant)).one().key_expires_at = clock.now() + timedelta(days=30)
    before = len(reads(fake, awb))
    for _ in range(48):  # a pass every half hour for a day
        background.run(engine, max_actions=5, budget_s=5)
        clock.advance(minutes=30)
    assert len(reads(fake, awb)) - before == 4
    clock.advance(days=10)
    background.run(engine, max_actions=5, budget_s=5)
    assert len(reads(fake, awb)) - before == 4


def test_a_failed_look_is_harmless_and_customers_come_first(client, engine, fake, transport, tenant_key, sf, clock):
    awb, _ = booked(client, fake, tenant_key)
    in_tms(fake, tenant_key, awb, "DELIVERED")
    clock.advance(hours=27)
    transport.add(FaultRule("GET", f"/v1/shipments/{awb}", Fault.ERROR_500_BEFORE))
    assert outcomes.collect(engine) == 1
    clock.advance(hours=6)
    with sf.begin() as db:  # 24 of the 30 requests of this minute are used
        db.scalars(select(Tenant)).one().request_times = [clock.now().timestamp()] * 24
    before = len(reads(fake, awb))
    assert outcomes.collect(engine) == 1 and len(reads(fake, awb)) == before
    clock.advance(hours=6)
    outcomes.collect(engine)
    with sf() as db:
        assert db.scalars(select(Ndr)).one().tms_status == "DELIVERED"


def test_a_visitors_test_shipments_cost_the_sandbox_nothing(client, engine, fake, tenant_key, sf, clock):
    awb, _ = booked(client, fake, tenant_key)
    with sf.begin() as db:
        db.scalars(select(Tenant)).one().practice_tag = "a browser"
    clock.advance(hours=27)
    before = len(reads(fake, awb))
    assert outcomes.collect(engine) == 0 and len(reads(fake, awb)) == before


# --- is it running? ------------------------------------------------------------

def test_health_says_when_the_background_work_stopped(client, engine, fake, transport, tenant_key, clock):
    def health():
        return client.get("/healthz").json()["background"]

    assert health() == {
        "last_pass_s": None, "behind": False,
        "overdue": {"changes": 0, "oldest_change_s": None, "reminders": 0, "first_reminders": 0, "handoffs": 0},
    }
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    engine.handle_customer_message(cid, "tomorrow morning", wait_s=0)
    transport.add(FaultRule("POST", "/reattempt", Fault.ERROR_500_BEFORE))
    engine.handle_customer_message(cid, "yes", wait_s=0)
    background.run(engine, max_actions=0, budget_s=0)
    assert health()["last_pass_s"] == 0 and not health()["behind"]

    clock.advance(minutes=15)  # nobody comes
    now = health()
    assert now["behind"] and now["overdue"]["changes"] == 1 and now["overdue"]["oldest_change_s"] > 600
    assert now["last_pass_s"] == 900
    background.run(engine, max_actions=5, budget_s=30)
    assert not health()["behind"] and health()["last_pass_s"] < 60


def test_a_forgotten_reminder_counts_as_overdue(client, engine, fake, tenant_key, ops_headers, sf, clock):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    with sf.begin() as db:
        db.get(Conversation, cid).followup_due_at = clock.now()
    clock.advance(minutes=11)
    assert numbers(client, ops_headers)["overdue"]["reminders"] == 1
    background.run(engine, max_actions=5, budget_s=5)
    assert numbers(client, ops_headers)["overdue"]["reminders"] == 0


def test_an_open_desk_does_not_write_the_time_every_other_second(engine, clock):
    assert background.beat(engine.sf, clock)
    clock.advance(seconds=2)
    assert not background.beat(engine.sf, clock)
    clock.advance(seconds=30)
    assert background.beat(engine.sf, clock)


# --- before the first message ----------------------------------------------------

def test_deliveries_nobody_was_contacted_about_are_counted(client, fake, tenant_key, ops_headers, sf, clock):
    start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    with sf.begin() as db:
        tenant = db.scalars(select(Tenant)).one()
        for n in range(3):
            db.add(Ndr(tenant_id=tenant.id, ndr_id=f"IMPORTED-{n}", awb=f"IMPORTED{n}", reason_code="ADDRESS_ISSUE",
                       source="import", first_seen_at=clock.now(), updated_at=clock.now()))
    stats = numbers(client, ops_headers)
    assert (stats["failed_deliveries"], stats["not_contacted"], stats["contacted"]) == (4, 3, 1)


# --- one parcel, several failed attempts -------------------------------------------

def test_a_case_shows_what_happened_after_the_attempt_before(client, fake, tenant_key, ops_headers):
    awb, first = booked(client, fake, tenant_key)
    seed_ndr(fake, tenant_key, awb=awb, attempt_no=2, reason="ADDRESS_ISSUE", language="en")
    second, _ = start(client, tenant_key, awb)
    assert second != first
    case = client.get(f"/api/ops/conversations/{second}", headers=ops_headers).json()
    [before] = case["other_attempts"]
    assert (before["conversation_id"], before["attempt_no"], before["reason_code"]) == (first, 1, "CUSTOMER_NOT_REACHABLE")
    assert before["actions"][0]["payload"]["slot"] == "morning" and before["actions"][0]["status"] == "verified"
    assert "proposal.confirmed" in [e["kind"] for e in before["timeline"]]
    assert "proposal.confirmed" not in [e["kind"] for e in case["timeline"]]  # its own record stays its own


def test_another_accounts_parcel_with_the_same_number_stays_hidden(client, fake, tenant_key, ops_headers):
    awb, cid = booked(client, fake, tenant_key)
    other = fake.create_tenant("somebody else")
    seed_ndr(fake, other, awb=awb)
    start(client, other, awb)
    assert client.get(f"/api/ops/conversations/{cid}", headers=ops_headers).json()["other_attempts"] == []


# --- a change the brand has switched off ----------------------------------------------

@pytest.fixture
def strict_brand(client, fake, tenant_key, sf, clock):
    ndr = seed_ndr(fake, tenant_key, reason="CUSTOMER_REFUSED", language="en")
    cid, _ = start(client, tenant_key, ndr["awb"])
    with sf.begin() as db:
        db.add(BrandSetting(tenant_id=db.get(Conversation, cid).tenant_id, brand="Acme Test", display_name="Test",
                            actions_enabled=["reattempt"], languages=[], created_at=clock.now(), updated_at=clock.now()))
    return cid


def test_an_exception_to_a_brands_rule_needs_a_name_and_a_reason(client, fake, ops_headers, strict_brand, sf):
    url = f"/api/ops/conversations/{strict_brand}/resolve"
    body = {"action": "rto", "customer_agreed": True}
    assert client.get(url.removesuffix("/resolve"), headers=ops_headers).json()["switched_off"] == ["address", "prepaid", "rto"]
    for lacks in ({}, {"agent": "Asha"}, {"exception": "brand_agreed"}):
        answer = client.post(url, json=body | lacks, headers=ops_headers)
        assert answer.status_code == 422 and "switched this change off" in answer.json()["detail"]
    assert client.post(url, json=body | {"agent": "Asha", "exception": "ring 98xxx"}, headers=ops_headers).status_code == 422
    assert not fake.writes("/rto")
    assert client.post(url, json=body | {"agent": "Asha", "exception": "brand_agreed"}, headers=ops_headers).status_code == 200
    assert len(fake.writes("/rto")) == 1
    with sf() as db:
        detail = db.scalars(select(Event.detail).where(Event.kind == "action.requested")).one()
    assert (detail["agent"], detail["exception"]) == ("Asha", "brand_agreed")


def test_what_the_brand_allows_needs_no_reason(client, fake, ops_headers, strict_brand, sf):
    body = {"action": "reattempt", "customer_agreed": True, "date": "2027-01-09", "slot": "morning"}
    assert client.post(f"/api/ops/conversations/{strict_brand}/resolve", json=body, headers=ops_headers).status_code == 200
    with sf() as db:
        action = db.scalars(select(Action)).one()
        detail = db.scalars(select(Event.detail).where(Event.kind == "action.requested")).one()
    assert action.status == "verified" and "exception" not in detail and isinstance(action.id, uuid.UUID)
