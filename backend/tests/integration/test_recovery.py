import pytest
from sqlalchemy import select

from relay.bootstrap import reserve
from relay.db.models import Action, Conversation, Message
from relay.integrations.tms.client import TmsRateLimited
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import say, seed_ndr, start


@pytest.mark.parametrize(
    "reason,turn,confirm,path",
    [
        ("COD_NOT_READY", "Please send the payment link", "Yes", "payment-mode"),
        ("CUSTOMER_REFUSED", "मैंने ऑर्डर नहीं किया", "हाँ", "rto"),
        ("ADDRESS_ISSUE", "Flat 9, Main Road, near Test Park, 110042", "Yes", "address"),
        ("COD_NOT_READY", "ஆன்லைனில் செலுத்தலாமா", "ஆம்", "payment-mode"),
    ],
)
def test_resolution_after_dropped_response(
    client, fake, tenant_key, transport, sf, reason, turn, confirm, path
):
    item = seed_ndr(fake, tenant_key, reason=reason, language="en")
    cid, _ = start(client, tenant_key, item["awb"])
    assert say(client, cid, turn)
    assert not fake.writes("/" + path)
    transport.add(FaultRule("POST", "/" + path, Fault.COMMIT_THEN_TIMEOUT))
    done = say(client, cid, confirm)
    assert done and say(client, cid, confirm) == done  # a second yes hears the outcome again and writes nothing
    calls = fake.writes("/" + path)
    if path == "rto":
        # Terminal read-back proves a return. No retry is necessary.
        assert len(calls) == 1
        with sf() as db:
            assert db.scalar(select(Action)).evidence == {"source": "shipment_status", "status": "RTO_CONFIRMED"}
    else:
        assert len(calls) == 2 and calls[0].idempotency_key == calls[1].idempotency_key
    with sf() as db:
        assert db.get(Conversation, cid).state == "resolved"
        if path == "address":
            assert "Main Road" not in str(db.scalar(select(Action)).payload)


def test_correct_pin_and_landmark(client, fake, tenant_key):
    fake.unserviceable_pincodes.add("110099")
    cid, _ = start(
        client, tenant_key, seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE", language="en")["awb"]
    )
    assert "landmark" in say(client, cid, "Flat 9, Main Road, 110099")[0].lower()
    assert "PIN" in say(client, cid, "near Test Park")[0]
    assert not fake.writes("/address")
    assert "110042" in say(client, cid, "110042")[0]
    say(client, cid, "Yes")
    assert fake.writes("/address")[0].payload == dict(
        line1="Flat 9, Main Road", landmark="Test Park", city="Testpur", pincode="110042"
    )


def test_reminder_across_restart(client, fake, tenant_key, engine, clock, sf, new_engine):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    clock.advance(minutes=30)
    assert engine.followups() == 1 and new_engine().followups() == 0
    clock.advance(minutes=60)
    assert new_engine().followups() == 1
    with sf() as db:
        assert db.get(Conversation, cid).escalation_reason == "no_reply"
        assert len(db.scalars(select(Message)).all()) == 2


def test_stop_covers_the_whole_contact_in_real_outreach(engine, fake, tenant_key):
    def open_one(key, channel="chat"):
        return engine.start_conversation(key, seed_ndr(fake, key)["awb"], channel=channel)

    cid, _ = open_one(tenant_key)
    other, _ = open_one(tenant_key)
    engine.handle_customer_message(cid, "STOP")
    assert engine.handle_customer_message(other, "tomorrow morning") == []
    assert not open_one(tenant_key)[1]
    assert not open_one(tenant_key, "eval")[1]  # a real STOP also binds a test run
    assert open_one(fake.create_tenant("other"))[1]


@pytest.mark.parametrize("channel", ["eval", "demo"])
def test_stop_in_a_test_shipment_leaves_the_other_test_shipments_alone(engine, fake, tenant_key, channel):
    """The sandbox gives every shipment made with POST /v1/sandbox/ndr the same
    phone number: one tested STOP must not silence every later test."""
    def open_one(channel):
        awb = seed_ndr(fake, tenant_key, language="en")["awb"]
        return awb, *engine.start_conversation(tenant_key, awb, channel=channel)

    def write(cid, text):
        return engine.handle_customer_message(cid, text, channel="demo" if channel == "demo" else None)

    awb, stopped, _ = open_one(channel)
    _, other, _ = open_one(channel)
    write(stopped, "STOP")
    assert write(stopped, "tomorrow morning") == []
    assert engine.start_conversation(tenant_key, awb, channel=channel) == (stopped, [])
    assert write(other, "tomorrow morning") and write(other, "yes")
    assert len(fake.bookings(tenant_key)) == 1
    _, later, opener = open_one(channel)
    assert opener and write(later, "day after tomorrow evening")
    assert not open_one("chat")[2]  # real outreach respects every STOP


def test_shared_budget_reserves_six_for_active_traffic(client, fake, tenant_key, sf, clock):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    with sf() as db:
        tid = db.get(Conversation, cid).tenant_id
    for _ in range(23):
        reserve(sf, clock, tid, True)
    with pytest.raises(TmsRateLimited):
        reserve(sf, clock, tid, True)
    for _ in range(6):
        reserve(sf, clock, tid, False)
    with pytest.raises(TmsRateLimited):
        reserve(sf, clock, tid, False)
    clock.advance(seconds=60)
    reserve(sf, clock, tid, True)


def test_chat_capability_and_takeover(client, ops_headers, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    path = f"/api/ops/conversations/{cid}"
    link = client.get(path + "/link", headers=ops_headers).json()["link"]
    headers = {"Authorization": "Bearer " + link.split(".")[-1]}
    assert client.get("/api/chat/" + cid).status_code == 403
    assert client.post(path + "/reply", json={"text": "hello"}, headers=ops_headers).status_code == 409
    client.post(path + "/takeover", headers=ops_headers, json={})
    client.post(path + "/reply", headers=ops_headers, json={"text": "hello"})
    assert client.get("/api/chat/" + cid, headers=headers).json()["messages"][-1]["actor"] == "agent"
    client.post("/api/chat/" + cid, headers=headers, json={"text": "STOP"})
    assert client.post(path + "/reply", json={"text": "hello"}, headers=ops_headers).status_code == 409


def test_poll_creates_one_chat_per_ndr(fake, tenant_key, engine, sf):
    seed_ndr(fake, tenant_key)
    engine.poll_page(tenant_key, 1)
    engine.poll_page(tenant_key, 1)
    with sf() as db:
        assert len(db.scalars(select(Message)).all()) == 1


def test_conditional_yes_does_not_book(client, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    say(client, cid, "tomorrow morning")
    say(client, cid, "Yes but only if you can call first")
    assert not fake.bookings(tenant_key)


def test_final_status_must_come_from_tms(client, fake, tenant_key, ops_headers, monkeypatch):
    from relay.integrations.tms.client import TmsClient

    item = seed_ndr(fake, tenant_key)
    cid, _ = start(client, tenant_key, item["awb"])
    say(client, cid, "tomorrow morning")
    say(client, cid, "yes")
    assert client.get("/api/ops/metrics", headers=ops_headers).json()["rescued_pct"] is None
    monkeypatch.setattr(TmsClient, "get_shipment", lambda self, awb: {"awb": awb, "status": "DELIVERED"})
    for _ in range(2):
        assert client.post(f"/api/ops/conversations/{cid}/refresh", headers=ops_headers).status_code == 200
    stats = client.get("/api/ops/metrics", headers=ops_headers).json()
    assert stats["delivered"] == stats["final_shipments"] == 1
    assert stats["rescued_pct"] == 100


def test_an_operator_does_not_see_one_failed_answer_of_the_tms(client, fake, transport, tenant_key, ops_headers):
    """Seen live: "Check in TMS" asked once and showed an error for one injected 500."""
    item = seed_ndr(fake, tenant_key)
    cid, _ = start(client, tenant_key, item["awb"])
    check = f"/api/ops/conversations/{cid}/refresh"
    transport.add(FaultRule("GET", f"/v1/shipments/{item['awb']}", Fault.ERROR_500_BEFORE, times=2))
    assert client.post(check, headers=ops_headers).status_code == 200
    transport.add(FaultRule("GET", f"/v1/shipments/{item['awb']}", Fault.ERROR_500_BEFORE, times=5))
    assert client.post(check, headers=ops_headers).status_code == 503


def test_returned_shipments_stay_in_the_rescue_denominator(client, fake, tenant_key, ops_headers, monkeypatch):
    """Live returns read RTO_CONFIRMED. Dropping them from the checked cohort
    would report 100% rescued when half the shipments went back."""
    from relay.integrations.tms.client import TmsClient

    statuses = {}
    monkeypatch.setattr(TmsClient, "get_shipment", lambda self, awb: {"awb": awb, "status": statuses[awb]})
    for status in ("DELIVERED", "RTO_CONFIRMED"):
        item = seed_ndr(fake, tenant_key)
        statuses[item["awb"]] = status
        cid, _ = start(client, tenant_key, item["awb"])
        assert client.post(f"/api/ops/conversations/{cid}/refresh", headers=ops_headers).json()["status"] == status
    stats = client.get("/api/ops/metrics", headers=ops_headers).json()
    assert (stats["delivered"], stats["final_shipments"], stats["rescued_pct"]) == (1, 2, 50.0)
    assert stats["rto_pct"] == 50.0
    assert stats["reattempt_success_pct"] is None
    assert stats["within_30m_pct"] == 0


def test_brand_policy_blocks_a_confirmed_return(client, fake, tenant_key, sf, clock):
    from relay.db.models import BrandSetting

    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, reason="CUSTOMER_REFUSED")["awb"])
    with sf.begin() as db:
        conv = db.get(Conversation, cid)
        db.add(
            BrandSetting(
                tenant_id=conv.tenant_id,
                brand="Acme Test",
                display_name="Test",
                actions_enabled=["reattempt"],
                languages=[],
                created_at=clock.now(),
                updated_at=clock.now(),
            )
        )
    say(client, cid, "please return")
    say(client, cid, "yes")
    assert not fake.writes("/rto")
    with sf() as db:
        assert db.get(Conversation, cid).escalation_reason == "brand_policy"


def test_one_failed_pin_check_is_retried_while_the_customer_waits(client, fake, transport, tenant_key, sf):
    """Seen live: the sandbox injects transient 500s on reads. One failed PIN
    check must not cost the customer a turn."""
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE", language="en")["awb"])
    transport.add(FaultRule("GET", "/v1/pincodes/560034", Fault.ERROR_500_BEFORE, times=1))
    [reply] = say(client, cid, "Flat 12B, Test Lane 4, near Green Park Metro, 560034")
    assert "Flat 12B" in reply and transport.injected == [Fault.ERROR_500_BEFORE]


def test_a_pin_check_that_keeps_failing_asks_again_and_writes_nothing(client, fake, transport, tenant_key, sf):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE", language="en")["awb"])
    transport.add(FaultRule("GET", "/v1/pincodes/560034", Fault.ERROR_500_BEFORE, times=5))
    say(client, cid, "Flat 12B, Test Lane 4, near Green Park Metro, 560034")
    say(client, cid, "yes")
    assert fake.writes("/address") == []
    with sf() as db:
        templates = db.scalars(select(Message.template).where(Message.conversation_id == cid, Message.actor == "bot")).all()
    assert "pin_wait" in templates and "done_address" not in templates


def test_pilot_rates_preserve_checked_status_on_feed_replay(client, fake, tenant_key, ops_headers, engine, monkeypatch):
    from relay.integrations.tms.client import TmsClient

    def metrics():
        return client.get("/api/ops/metrics", headers=ops_headers).json()

    assert metrics()["within_30m_pct"] is None
    assert metrics()["reattempt_success_pct"] is None
    item = seed_ndr(fake, tenant_key)
    item.update(attempted_at="2027-01-08T10:00:00+05:30", status="open")
    fake.seed_ndr(tenant_key, item)
    cid, _ = start(client, tenant_key, item["awb"])
    say(client, cid, "tomorrow morning")
    say(client, cid, "yes")
    pending = metrics()
    assert pending["rto_pct"] is None
    assert pending["reattempts_pending_outcome"] == 1
    assert pending["within_30m_pct"] == 100
    monkeypatch.setattr(TmsClient, "get_shipment", lambda self, awb: {"awb": awb, "status": "DELIVERED"})
    assert client.post(f"/api/ops/conversations/{cid}/refresh", headers=ops_headers).status_code == 200
    engine.poll_page(tenant_key, 1)
    stats = metrics()
    assert stats["reattempt_success_pct"] == 100
    assert stats["reattempts_pending_outcome"] == 0
    assert stats["rto_pct"] == 0
    assert stats["final_shipments"] == stats["delivered"] == 1


def test_city_correction_is_read_back_before_one_address_write(client, fake, tenant_key):
    item = seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE", language="en")
    cid, _ = start(client, tenant_key, item["awb"])
    say(client, cid, "Flat 7, City Road, near Test Park, 110042")
    corrected = " ".join(say(client, cid, "City: New Delhi"))
    assert "New Delhi" in corrected and "Testpur" not in corrected
    assert not fake.writes("/address")
    say(client, cid, "yes")
    assert len(fake.writes("/address")) == 1
