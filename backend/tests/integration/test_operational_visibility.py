"""Only evidence from the latest attempt can turn a booking into a rescue."""

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select

from relay.db.models import Conversation, Ndr
from relay.integrations.tms.client import TmsClient
from tests.support.factories import say, seed_ndr, start


def booked(client, fake, key):
    awb = seed_ndr(fake, key, language="en")["awb"]
    cid, _ = start(client, key, awb)
    say(client, cid, "today evening")
    say(client, cid, "yes")
    assert len(fake.bookings(key, awb)) == 1
    return awb, cid


def test_tick_credits_delivery_once_after_readback(client, fake, clock, tenant_key, ops_headers):
    awb, cid = booked(client, fake, tenant_key)
    fake._tenants[tenant_key].shipments[awb]["status"] = "DELIVERED"
    before = len(fake.request_log)

    def tick(_):
        assert client.post("/api/cron/tick", headers=ops_headers).status_code == 200

    tick(None)
    assert len(fake.request_log) == before
    clock.advance(hours=15)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(tick, range(3)))
    clock.advance(minutes=31)
    tick(None)
    assert len(fake.request_log) == before + 1
    assert fake.request_log[-1].method == "GET"
    stats = client.get("/api/ops/metrics", headers=ops_headers).json()
    assert stats["rescued_pct"] == stats["reattempt_success_pct"] == 100
    case = client.get(f"/api/ops/conversations/{cid}", headers=ops_headers).json()
    assert case["shipment"]["tms_status"] == "DELIVERED"
    assert [e["kind"] for e in case["timeline"]].count("shipment.delivered") == 1


def test_wrong_awb_and_cooldown_do_not_invent_a_delivery(client, fake, tenant_key, engine, clock, monkeypatch, sf):
    from relay.ops import outcomes

    awb, cid = booked(client, fake, tenant_key)
    clock.advance(hours=15)
    monkeypatch.setattr(TmsClient, "get_shipment", lambda self, key, **kw: {"awb": "OTHER", "status": "DELIVERED"})
    assert outcomes.collect(engine) == 1
    monkeypatch.setattr(TmsClient, "get_shipment", lambda self, key, **kw: {"awb": awb, "status": "DELIVERED"})
    assert outcomes.collect(engine) == 0
    with sf() as session:
        assert session.get(Ndr, session.get(Conversation, cid).ndr_pk).tms_status != "DELIVERED"
    clock.advance(hours=6)
    assert outcomes.collect(engine) == 1
    with sf() as session:
        assert session.get(Ndr, session.get(Conversation, cid).ndr_pk).tms_status == "DELIVERED"


def test_later_attempt_owns_the_result_and_history_stays_scoped(client, fake, tenant_key, engine, clock, sf, ops_headers):
    awb, first = booked(client, fake, tenant_key)
    other = fake.create_tenant("separate")
    seed_ndr(fake, other, awb=awb, attempt_no=7)
    start(client, other, awb)
    clock.advance(minutes=31)
    seed_ndr(fake, tenant_key, awb=awb, attempt_no=2)
    second, _ = start(client, tenant_key, awb)
    assert second != first
    fake._tenants[tenant_key].shipments[awb]["status"] = "DELIVERED"
    old = f"/api/ops/conversations/{first}"
    new = f"/api/ops/conversations/{second}"
    assert client.post(old + "/refresh", headers=ops_headers).status_code == 200
    assert client.post("/api/cron/tick", headers=ops_headers).status_code == 200
    with sf() as session:
        assert session.scalar(select(Ndr.tms_status).join(Conversation).where(Conversation.id == first)) != "DELIVERED"
    assert client.post(new + "/refresh", headers=ops_headers).status_code == 200
    case = client.get(new, headers=ops_headers).json()
    [history] = case["other_attempts"]
    assert history["attempt_no"] == 1 and history["conversation_id"] == first
    assert "messages" not in history
    assert "action.requested" in {e["kind"] for e in history["timeline"]}
    stats = client.get("/api/ops/metrics", headers=ops_headers).json()
    assert stats["delivered"] == 1 and stats["reattempts_delivered"] == 0
    assert stats["reattempts_pending_outcome"] == stats["cost_estimate"]["open_bookings"] == 0


def test_reminder_backlog_excludes_opt_out(client, fake, tenant_key, clock, ops_headers):
    for _ in range(2):
        cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    say(client, cid, "STOP")
    clock.advance(minutes=31)
    stats = client.get("/api/ops/metrics", headers=ops_headers).json()
    assert stats["outreach"]["reminders_due"] == 1
    assert stats["outreach"]["late"] == 2
    assert stats["outreach"]["awaiting"] == 0


def test_worker_advances_expired_calls_and_email_replies(engine, monkeypatch):
    from relay.worker import process_due

    monkeypatch.setattr(engine.calls, "expire", lambda: 2)
    monkeypatch.setattr(engine.alerts, "read_answers", lambda take: 3 if take == engine._by_mail else 0)
    assert process_due(engine) == 5
