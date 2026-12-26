"""Silence, STOP acknowledgement, reason-aware openers and recovery without a
resident worker. Synthetic data, fake TMS, frozen IST clock."""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from relay.db.models import Action, Conversation, Event, Message
from relay.simulators.faketms.transport import Fault, FaultRule
from relay.writeback.runner import MAX_READ_CHECKS
from tests.support.factories import expect_deferred, say, seed_ndr, start


def _conv(sf, conv_id) -> Conversation:
    with sf() as session:
        conv = session.get(Conversation, conv_id)
        session.expunge(conv)
        return conv


def _bot(sf, conv_id) -> list[tuple[str, str]]:
    with sf() as session:
        return list(
            session.execute(
                select(Message.template, Message.text)
                .where(Message.conversation_id == conv_id, Message.actor == "bot")
                .order_by(Message.id)
            ).all()
        )


def _action(sf, kind="reattempt") -> Action:
    with sf() as session:
        return session.scalars(select(Action).where(Action.kind == kind)).one()


# -- silence -----------------------------------------------------------------
def test_empty_turn_gets_one_reminder_then_goes_to_the_desk(client, fake, tenant_key, sf):
    conv_id, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    [reminder] = say(client, conv_id, "")
    assert "Still need help" in reminder
    assert say(client, conv_id, "   ") == []  # second silence: hand over, say nothing
    conv = _conv(sf, conv_id)
    assert (conv.state, conv.escalation_reason) == ("escalated", "no_reply")
    assert fake.writes("") == [] and fake.bookings(tenant_key) == []


def test_silence_timer_reminds_once_then_escalates(engine, client, fake, tenant_key, sf, clock):
    conv_id, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="hi")["awb"])
    assert engine.followups() == 0
    clock.advance(minutes=29)
    assert engine.followups() == 0
    clock.advance(minutes=1)
    assert engine.followups() == 1
    assert _bot(sf, conv_id)[-1][0] == "reminder"
    clock.advance(minutes=59)
    assert engine.followups() == 0
    clock.advance(minutes=1)
    assert engine.followups() == 1
    assert _bot(sf, conv_id)[-1][0] == "reminder"  # no second message
    assert _conv(sf, conv_id).state == "escalated"
    assert fake.bookings(tenant_key) == []


def test_reminder_repeats_the_pending_proposal(engine, client, fake, tenant_key, sf, clock):
    conv_id, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, conv_id, "tomorrow afternoon")
    clock.advance(minutes=30)
    assert engine.maintain()["followups"] == 1
    template, text = _bot(sf, conv_id)[-1]
    assert template == "reminder_proposal" and "Sat, 9 Jan" in text and "afternoon" in text
    assert fake.bookings(tenant_key) == []  # a reminder never books


def test_a_reply_disarms_the_silence_timer(engine, client, fake, tenant_key, sf, clock):
    conv_id, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    clock.advance(minutes=20)
    say(client, conv_id, "tomorrow")  # bot asks for a slot: timer re-armed from now
    clock.advance(minutes=20)
    assert engine.followups() == 0
    clock.advance(minutes=10)
    assert engine.followups() == 1


def test_no_reminders_after_stop_or_takeover(engine, client, fake, tenant_key, sf, clock, ops_headers):
    stopped, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    taken, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    say(client, stopped, "STOP")
    assert client.post(f"/api/ops/conversations/{taken}/takeover", headers=ops_headers, json={}).status_code == 200
    clock.advance(hours=3)
    engine.followups()
    assert all(t != "reminder" for t, _ in _bot(sf, stopped))
    assert all(t != "reminder" for t, _ in _bot(sf, taken))
    assert say(client, stopped, "") == []


# -- STOP ----------------------------------------------------------------------
def test_stop_is_silent_by_default(client, fake, tenant_key):
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    assert say(client, conv_id, "STOP") == []
    assert fake.opt_outs(tenant_key) == [ndr["awb"]]


@pytest.mark.parametrize(
    ("language", "stop", "expected"),
    [
        ("en", "STOP", "won't receive any more messages"),
        ("hi", "stop karo", "message nahi"),
    ],
)
def test_confirm_once_acknowledges_exactly_once(make_app, settings, fake, tenant_key, language, stop, expected):
    with TestClient(make_app(settings, stop_acknowledgement="confirm_once")) as c:
        ndr = seed_ndr(fake, tenant_key, language=language)
        conv_id, _ = start(c, tenant_key, ndr["awb"])
        [ack] = say(c, conv_id, stop)
        assert expected in ack
        assert say(c, conv_id, "hello?") == []
        assert say(c, conv_id, "STOP") == []
        assert fake.opt_outs(tenant_key) == [ndr["awb"]]


# -- openers -------------------------------------------------------------------
@pytest.mark.parametrize(
    ("reason", "remark", "expected"),
    [
        ("ADDRESS_ISSUE", "Address incomplete, house number missing", "house number was missing"),
        ("ADDRESS_ISSUE", "Could not locate, landmark needed", "landmark"),
        ("ADDRESS_ISSUE", "Pincode mismatch", "PIN"),
        ("COD_NOT_READY", "Customer did not have cash", "cash"),
        ("CUSTOMER_REFUSED", "Customer says not ordered", "not recognised"),
        ("CUSTOMER_REFUSED", "Refused at door", "door"),
    ],
)
def test_openers_explain_the_courier_reason(client, fake, tenant_key, reason, remark, expected):
    ndr = seed_ndr(fake, tenant_key, language="en", reason=reason, remark=remark)
    _, [opener] = start(client, tenant_key, ndr["awb"])
    assert expected.lower() in opener.lower() and ndr["awb"][-4:] in opener


@pytest.mark.parametrize("language", ["en", "hi", "ta"])
@pytest.mark.parametrize("reason", ["ADDRESS_ISSUE", "COD_NOT_READY", "CUSTOMER_REFUSED"])
def test_openers_render_in_every_language(client, fake, tenant_key, language, reason):
    ndr = seed_ndr(fake, tenant_key, language=language, reason=reason)
    _, [opener] = start(client, tenant_key, ndr["awb"])
    assert "{" not in opener and ndr["awb"][-4:] in opener


# -- recovery without a resident worker --------------------------------------------
def test_next_turn_finishes_an_orphaned_write_and_reports_it(make_app, settings, fake, transport, tenant_key, sf, clock):
    # Deadline 0: the confirming request returns after one failed send, as if the instance stopped.
    c = TestClient(make_app(settings, eval_write_deadline_s=0))
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(c, tenant_key, ndr["awb"])
    say(c, conv_id, "tomorrow afternoon")
    transport.add(FaultRule("POST", "/reattempt", Fault.NOT_SENT))
    expect_deferred(c, conv_id, "yes")
    assert _action(sf).status == "pending" and fake.bookings(tenant_key) == []

    clock.advance(seconds=5)
    replies = say(c, conv_id, "ok thanks")
    assert any("booked" in r.lower() for r in replies)  # the confirmation leads this turn
    assert _action(sf).status == "verified"
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1
    assert len({r.idempotency_key for r in fake.writes("/reattempt")}) == 1


def test_cron_tick_recovers_writes_and_followups(make_app, settings, fake, transport, tenant_key, sf, clock):
    c = TestClient(make_app(settings, eval_write_deadline_s=0, cron_secret="cron-test-secret"))
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(c, tenant_key, ndr["awb"])
    say(c, conv_id, "tomorrow afternoon")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    expect_deferred(c, conv_id, "yes")
    assert _action(sf).status == "uncertain"

    clock.advance(seconds=5)
    assert c.get("/api/cron/tick").status_code == 401
    assert c.get("/api/cron/tick", headers={"Authorization": "Bearer wrong"}).status_code == 401
    result = c.get("/api/cron/tick", headers={"Authorization": "Bearer cron-test-secret"})
    assert result.status_code == 200 and result.json()["actions"] >= 1
    action = _action(sf)
    assert action.status == "verified" and action.evidence["source"] == "timeline_reconcile"
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1  # reconciled, never resent
    assert _bot(sf, conv_id)[-1][0] == "booked"
    # The ops token also works (for an uptime pinger), POST as well as GET.
    assert c.post("/api/cron/tick", headers={"Authorization": "Bearer ops-test-token"}).status_code == 200


def test_cron_tick_needs_a_configured_secret(make_app, settings):
    c = TestClient(make_app(settings, ops_token=None, cron_secret=None))
    assert c.get("/api/cron/tick", headers={"Authorization": "Bearer anything"}).status_code == 503


# -- bounded timeline reads -------------------------------------------------------------
def test_acknowledged_write_missing_from_timeline_stops_polling(engine, client, fake, tenant_key, sf, clock):
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "tomorrow afternoon")
    fake.timeline_lag_reads = 10_000  # the TMS acknowledges but never shows the entry
    replies = say(client, conv_id, "yes")
    assert any("booked" in r.lower() for r in replies)  # a 2xx is enough to tell the customer
    reads_before = sum(1 for r in fake.request_log if r.method == "GET" and "/shipments/" in r.path)
    for _ in range(40):
        clock.advance(minutes=15)
        engine.runner.run_due()
    action = _action(sf)
    assert action.status == "acknowledged" and action.escalated
    assert action.evidence["verify_checks"] == MAX_READ_CHECKS
    reads = sum(1 for r in fake.request_log if r.method == "GET" and "/shipments/" in r.path)
    assert reads - reads_before == MAX_READ_CHECKS - 1  # the first check ran inside the send
    conv = _conv(sf, conv_id)
    # The desk queue must show it; the customer gets no second message and no false failure.
    assert (conv.state, conv.escalation_reason) == ("escalated", "write_not_in_timeline")
    assert [t for t, _ in _bot(sf, conv_id)].count("booked") == 1
    with sf() as session:
        details = session.scalars(select(Event.detail).where(Event.kind == "action.escalated")).all()
    assert [d["reason"] for d in details] == ["not_in_timeline"]


def test_unreadable_timeline_escalates_instead_of_resending(engine, client, fake, transport, tenant_key, sf, clock):
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "tomorrow afternoon")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_500))
    # Reads work for the pre-write check, then fail from the moment the write lands.
    original, written = transport.handle_request, []

    def reads_fail_after_write(request):
        if request.method == "POST" and request.url.path.endswith("/reattempt"):
            written.append(True)
        elif request.method == "GET" and request.url.path.endswith(f"/shipments/{ndr['awb']}") and written:
            return httpx.Response(500, json={"error": {"code": "INTERNAL"}}, request=request)
        return original(request)

    transport.handle_request = reads_fail_after_write
    expect_deferred(client, conv_id, "yes")
    for _ in range(40):
        clock.advance(minutes=15)
        engine.runner.run_due()
    action = _action(sf)
    assert action.status == "uncertain" and action.escalated
    assert action.evidence["reconcile_checks"] == MAX_READ_CHECKS
    assert len(fake.writes("/reattempt")) == 1  # never resent without evidence
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1
    conv = _conv(sf, conv_id)
    assert (conv.state, conv.escalation_reason) == ("escalated", "write_unconfirmed")


def test_write_is_never_sent_blind_when_the_shipment_cannot_be_read(engine, client, fake, transport, tenant_key, sf, clock):
    """No pre-write read, no write: after the bounded attempts it goes to the desk unsent."""
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(client, tenant_key, ndr["awb"])
    say(client, conv_id, "tomorrow afternoon")
    transport.add(FaultRule("GET", f"/shipments/{ndr['awb']}", Fault.ERROR_500_BEFORE, times=1_000))
    expect_deferred(client, conv_id, "yes")
    for _ in range(40):
        clock.advance(minutes=15)
        engine.runner.run_due()
    action = _action(sf)
    assert action.escalated and action.status == "pending"
    assert (action.last_error or "").startswith("pre-write check failed")
    assert fake.writes("/reattempt") == [] and fake.bookings(tenant_key) == []
    assert _conv(sf, conv_id).state == "escalated"
