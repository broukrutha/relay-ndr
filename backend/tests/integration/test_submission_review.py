"""Safety regressions for delayed dispatch, address evidence and customer consent."""

import httpx
import pytest
from sqlalchemy import select

from relay.db.models import Action, Conversation, Message
from relay.ops import resolve
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import say, seed_ndr, start


def _open(client, fake, key, *, reason="CUSTOMER_NOT_REACHABLE", language="en"):
    awb = seed_ndr(fake, key, reason=reason, language=language)["awb"]
    cid, _ = start(client, key, awb)
    return cid, awb


def _read(fake, key, awb):
    status, _, shipment = fake.handle(
        "GET", f"/v1/shipments/{awb}", {}, {"authorization": "Bearer " + key}, None
    )
    assert status == 200
    return shipment


def _defer(client, fake, transport, key, *, before_post=False):
    cid, awb = _open(client, fake, key)
    assert say(client, cid, "today afternoon")
    method, target = ("GET", awb) if before_post else ("POST", "/reattempt")
    transport.add(FaultRule(method, target, Fault.RATE_LIMIT, retry_after=80))
    response = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "yes"})
    assert response.status_code == 503
    assert response.headers.get("Retry-After")
    assert _read(fake, key, awb)["next_attempt"] is None
    return cid, awb


@pytest.mark.parametrize(
    ("before_post", "reply"),
    [
        (True, "No, please change that to tomorrow morning"),
        (False, "Actually no, make it tomorrow evening instead"),
        (False, "Please do not book this delivery"),
    ],
    ids=["before-first-send", "change-after-429", "withdraw-after-429"],
)
def test_new_turn_can_revoke_unsent_booking(
    client, fake, engine, transport, tenant_key, clock, before_post, reply
):
    cid, awb = _defer(client, fake, transport, tenant_key, before_post=before_post)
    clock.advance(seconds=81)
    say(client, cid, reply)
    engine.runner.run_due()
    assert _read(fake, tenant_key, awb)["next_attempt"] is None, (
        "The customer changed or withdrew an unexecuted booking. Ask again before dispatch."
    )


@pytest.mark.parametrize("delay", [31, 360], ids=["inside-one-hour-lead", "slot-ended"])
def test_retry_respects_same_day_window(client, fake, engine, transport, tenant_key, clock, delay):
    _, awb = _defer(client, fake, transport, tenant_key)
    clock.advance(minutes=delay)
    engine.runner.run_due()
    assert _read(fake, tenant_key, awb)["next_attempt"] is None, (
        "The afternoon slot is no longer eligible. Reopen the conversation for a new choice."
    )


def test_partial_address_cannot_prove_a_lost_write(client, fake, transport, tenant_key, sf, monkeypatch):
    cid, awb = _open(client, fake, tenant_key, reason="ADDRESS_ISSUE")
    assert say(client, cid, "Flat 9, Main Road, near Test Park, 110042")
    transport.add(FaultRule("POST", "/address", Fault.ERROR_500_BEFORE))
    send = transport.handle_request
    other = {"line1": "Shop 99", "landmark": "Lake", "city": "Testpur", "pincode": "110042"}
    rival_sent = False

    def incomplete_read(request):
        nonlocal rival_sent
        if request.method == "GET" and request.url.path.endswith(awb) and transport.injected and not rival_sent:
            rival_sent = True
            status, _, _ = fake.handle(
                "POST", f"/v1/shipments/{awb}/address", {}, {"authorization": "Bearer " + tenant_key}, other
            )
            assert status == 200
            body = send(request).json()
            body["address"] = {"pincode": other["pincode"]}
            return httpx.Response(200, json=body)
        return send(request)

    monkeypatch.setattr(transport, "handle_request", incomplete_read)
    response = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "yes"})
    assert response.status_code in (200, 503)
    assert rival_sent
    current = _read(fake, tenant_key, awb)["address"]
    with sf() as db:
        action = db.scalars(select(Action).where(Action.conversation_id == cid, Action.kind == "address")).one()
        if current["line1"] == other["line1"]:
            assert action.status != "verified", "Same PIN and an event do not prove which address was stored."


@pytest.mark.parametrize(
    ("language", "message", "wrong_action"),
    [
        ("en", "I don't want to cancel the order", "rto"),
        ("en", "I do not want to return the parcel", "rto"),
        ("en", "I never asked to cancel this", "rto"),
        ("en", "Please don't change it to prepaid", "prepaid"),
        ("ta", "எனக்கு ஆர்டரை ரத்து செய்ய வேண்டாம்", "rto"),
        ("hi", "ऑर्डर रद्द नहीं करना है", "rto"),
        ("hinglish", "mujhe order cancel nahi karna", "rto"),
        ("hi", "प्रीपेड मत करो", "prepaid"),
        ("hinglish", "prepaid mat karna", "prepaid"),
    ],
    ids=["negated-cancel", "negated-return", "disputed-cancel", "negated-prepaid", "negated-cancel-tamil",
         "cancel-hi", "cancel-hinglish", "prepaid-hi", "prepaid-hinglish"],
)
def test_negated_action_is_not_offered(client, fake, tenant_key, sf, language, message, wrong_action):
    cid, _ = _open(client, fake, tenant_key, language=language)
    say(client, cid, "tomorrow afternoon")
    say(client, cid, message)
    with sf() as db:
        conv = db.get(Conversation, cid)
        last = db.scalar(
            select(Message.template)
            .where(Message.conversation_id == cid, Message.actor == "bot")
            .order_by(Message.id.desc()).limit(1)
        )
        assert (conv.state, conv.workflow) != ("awaiting_confirmation", wrong_action), last
        assert not db.scalar(select(Action.id).where(Action.conversation_id == cid, Action.kind == wrong_action))


def test_stop_still_wins_during_cooldown(client, fake, engine, transport, tenant_key, clock):
    cid, awb = _defer(client, fake, transport, tenant_key)
    clock.advance(seconds=81)
    say(client, cid, "STOP")
    engine.runner.run_due()
    current = _read(fake, tenant_key, awb)
    assert current["next_attempt"] is None
    assert current["opted_out"] is True
    assert say(client, cid, "hello") == []


def test_lost_reply_and_repeat_yes_have_one_effect(client, fake, transport, tenant_key):
    cid, awb = _open(client, fake, tenant_key)
    say(client, cid, "tomorrow evening")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    say(client, cid, "yes")
    say(client, cid, "yes")
    current = _read(fake, tenant_key, awb)
    assert Fault.COMMIT_THEN_TIMEOUT in transport.injected
    assert current["next_attempt"]["slot"] == "evening"
    assert sum("REATTEMPT" in e["event"] for e in current["timeline"]) == 1


def test_correction_needs_a_fresh_yes(client, fake, tenant_key, transport, clock):
    cid, awb = _defer(client, fake, transport, tenant_key, before_post=True)
    clock.advance(seconds=81)
    assert "evening" in " ".join(say(client, cid, "make it tomorrow evening instead")).lower()
    assert _read(fake, tenant_key, awb)["next_attempt"] is None
    say(client, cid, "yes")
    assert _read(fake, tenant_key, awb)["next_attempt"] == {"date": "2027-01-09", "slot": "evening"}


def test_correction_during_preflight_cancels_lease(client, engine, fake, tenant_key, transport, monkeypatch):
    cid, awb = _open(client, fake, tenant_key)
    say(client, cid, "today afternoon")
    original = transport.handle_request
    changes = []

    def during_read(request):
        if request.method == "GET" and request.url.path.endswith(awb) and not changes:
            changes.append(True)
            engine.handle_customer_message(cid, "no, tomorrow morning instead")
        return original(request)

    monkeypatch.setattr(transport, "handle_request", during_read)
    say(client, cid, "yes")
    assert changes and not fake.writes("/reattempt")


def test_uncertain_booking_cannot_be_resent_after_withdrawal(client, engine, fake, tenant_key, transport, clock, sf):
    cid, awb = _open(client, fake, tenant_key)
    say(client, cid, "tomorrow morning")
    transport.add(FaultRule("POST", "/reattempt", Fault.ERROR_500_BEFORE))
    engine.handle_customer_message(cid, "yes", wait_s=0)
    clock.advance(minutes=2)
    say(client, cid, "Please do not book this delivery")
    engine.runner.run_due()
    assert _read(fake, tenant_key, awb)["next_attempt"] is None
    with sf() as db:
        assert db.get(Conversation, cid).state == "escalated"
        assert db.scalar(select(Action).where(Action.conversation_id == cid)).escalated


def test_the_same_time_again_is_only_a_second_yes(client, fake, tenant_key, transport, clock):
    cid, awb = _defer(client, fake, transport, tenant_key)
    clock.advance(seconds=81)
    say(client, cid, "yes, today afternoon")
    assert _read(fake, tenant_key, awb)["next_attempt"] == {"date": "2027-01-08", "slot": "afternoon"}


def test_a_time_after_an_address_without_an_answer_finishes_the_address_first(client, fake, tenant_key, transport, clock):
    cid, awb = _open(client, fake, tenant_key, reason="ADDRESS_ISSUE")
    say(client, cid, "Flat 9, Main Road, near Test Park, 110042")
    transport.add(FaultRule("POST", "/address", Fault.RATE_LIMIT, retry_after=80))
    assert client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "yes"}).status_code == 503
    clock.advance(seconds=81)
    assert "monday" in " ".join(say(client, cid, "monday evening")).lower().replace("mon,", "monday")
    say(client, cid, "yes")
    shipment = _read(fake, tenant_key, awb)
    assert shipment["address"]["line1"] == "Flat 9, Main Road"
    assert shipment["next_attempt"] == {"date": "2027-01-11", "slot": "evening"}


@pytest.mark.parametrize("made", [False, True], ids=["never-made", "made-and-reply-lost"])
def test_the_desk_only_looks_after_a_booking_was_taken_back(client, engine, fake, tenant_key, transport, clock, sf, made):
    cid, awb = _open(client, fake, tenant_key)
    say(client, cid, "tomorrow morning")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT if made else Fault.ERROR_500_BEFORE))
    engine.handle_customer_message(cid, "yes", wait_s=0)
    clock.advance(minutes=2)
    say(client, cid, "no, make it monday evening instead")
    before = len(fake.writes("/reattempt"))
    action = resolve.recheck(engine, cid, agent="Asha")
    assert len(fake.writes("/reattempt")) == before  # nothing is sent for a time the customer no longer wants
    assert action.status == ("verified" if made else "uncertain")
    with sf() as db:
        conv = db.get(Conversation, cid)
        assert (conv.state, conv.escalation_reason) == ("escalated", "consent_changed")


def test_the_other_wish_waits_while_the_time_is_changed(client, engine, fake, tenant_key, transport, clock):
    cid, awb = _open(client, fake, tenant_key)
    say(client, cid, "i'll pay online, bring it today afternoon")
    transport.add(FaultRule("POST", "", Fault.RATE_LIMIT, retry_after=80))
    client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "yes"})
    clock.advance(seconds=81)
    for text in ("no, monday evening instead", "yes", "yes"):
        say(client, cid, text)
    shipment = _read(fake, tenant_key, awb)
    assert shipment["next_attempt"] == {"date": "2027-01-11", "slot": "evening"}
    assert "PREPAID" in shipment["payment_mode"].upper()
