"""An operator calls the customer themselves: when it may ring, how the two devices
find each other, and what the desk and the customer's page show."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from relay.conversation.calls import ASKED_A_DAY, LOST, RING
from relay.core.capability import chat_key
from relay.db.models import Call, Conversation, Event, Subscription
from relay.notifications.alerts import chat_scope
from tests.support.factories import seed_ndr

BRAND = "Acme Test"
OFFER = "v=0\r\no=- 1 2 IN IP4 127.0.0.1\r\ns=-\r\nt=0 0\r\nm=audio 9 UDP/TLS/RTP/SAVPF 111\r\na=candidate:1 1 udp 1 203.0.113.9 5000 typ host\r\n"
ANSWER = OFFER.replace("203.0.113.9", "203.0.113.10")


class Both:
    """The operator's desk and the customer's page."""

    def __init__(self, client, engine, ops_headers, cid):
        self.client, self.engine, self.cid, self.ops = client, engine, cid, ops_headers
        self.mine = {"Authorization": "Bearer " + chat_key(engine.vault, cid)}

    def desk(self, path="", body=None):
        url = f"/api/ops/conversations/{self.cid}{path}"
        return self.client.get(url, headers=self.ops) if body is None else self.client.post(url, headers=self.ops, json=body)

    def page(self, path="", body=None):
        url = f"/api/chat/{self.cid}{path}"
        return self.client.get(url, headers=self.mine) if body is None else self.client.post(url, headers=self.mine, json=body)

    def relay_tried(self, status="ended", ago=timedelta(hours=1)):
        """A call of Relay's that settled nothing."""
        at = self.engine.clock.now() - ago
        with self.engine.sf.begin() as session:
            tenant = session.get(Conversation, self.cid).tenant_id
            session.add(Call(id=f"call_{self.cid[:12]}{ago.total_seconds():.0f}", tenant_id=tenant, conversation_id=self.cid, by="desk", status=status,
                             rang_at=at, answered_at=at if status == "ended" else None, ended_at=at, voiced=False, said_id=0, turns=0, silent=0, closing=False))

    def call(self, agent="Priya"):
        if not self.desk("").json()["calls"]:
            self.relay_tried()
        answer = self.desk("/phone", {"agent": agent, "offer": OFFER})
        assert answer.status_code == 200, answer.text
        return answer.json()["case"]

    def look(self):
        """The chat is on the customer's screen."""
        self.page(f"/updates?seen={self.page().json()['messages'][-1]['id']}")

    @property
    def shown(self):
        return self.page().json()["calls"][-1]

    def answer(self):
        line = self.page(f"/call/{self.shown['id']}/line")
        assert line.json()["offer"] == OFFER
        assert self.page(f"/call/{self.shown['id']}/line", {"answer": ANSWER}).status_code == 204


@pytest.fixture
def both(client, engine, fake, tenant_key, ops_headers):
    def build(**ndr):
        item = seed_ndr(fake, tenant_key, **{"language": "en", "brand": BRAND, **ndr})
        cid, _ = engine.start_conversation(tenant_key, item["awb"], channel="chat")
        return Both(client, engine, ops_headers, cid)

    return build


def one(sf, cid) -> Call:
    with sf() as session:
        return session.scalars(select(Call).where(Call.conversation_id == cid).order_by(Call.rang_at.desc())).first()


def test_the_operator_calls_and_the_two_devices_find_each_other(both, sf):
    case = both()
    case.relay_tried()
    assert case.desk("").json()["can_phone"]
    seen = case.call()
    assert seen["call"] == "ringing" and seen["call_by"] == "person" and seen["human_takeover"]
    ring = case.shown
    assert (ring["by"], ring["agent"], ring["status"]) == ("person", "Priya", "ringing")
    assert case.desk("/phone").json()["answer"] is None
    case.answer()
    assert case.desk("/phone").json()["answer"] == ANSWER
    assert case.desk("").json()["call"] == "live"
    assert case.desk("/phone/end", {"agent": "Priya"}).json()["case"]["call"] is None
    done = one(sf, case.cid)
    assert (done.status, done.reason, done.line) == ("ended", "put_down", None), "the addresses of both devices are gone"
    assert case.desk("").json()["human_takeover"], "the case stays with the operator"


def test_the_customer_hangs_up_or_declines(both, sf, clock):
    case = both()
    case.call()
    case.answer()
    assert case.page(f"/call/{case.shown['id']}/end", {}).status_code == 204
    assert (one(sf, case.cid).status, one(sf, case.cid).reason) == ("ended", "hung_up")
    clock.advance(seconds=60)
    case.call()
    assert case.page(f"/call/{case.shown['id']}/decline", {}).status_code == 204
    assert case.desk("").json()["calls"][-1]["status"] == "declined"
    assert case.page().json()["calls"][-1]["status"] == "declined"


def test_what_connects_the_devices_is_kept_encrypted_and_stays_out_of_the_views(both, sf):
    case = both()
    seen = case.call()
    assert "203.0.113.9" not in one(sf, case.cid).line
    assert "203.0.113" not in str(seen) and "203.0.113" not in case.page().text


@pytest.mark.parametrize("offer", ["", "hello", "v=0\r\nm=video 9 X\r\n", OFFER + "m=video 9 X\r\n", "v=0\r\n" + "a" * 30_000])
def test_only_an_audio_line_is_passed_on(both, offer):
    assert both().desk("/phone", {"agent": "Priya", "offer": offer}).status_code == 422


def test_nobody_calls_after_stop_or_twice_at_once(both):
    case = both()
    case.call()
    again = case.desk("/phone", {"agent": "Priya", "offer": OFFER})
    assert again.status_code == 409 and "already going on" in again.json()["detail"]
    case.page("", {"text": "STOP", "ref": "stop-0001"})
    assert case.shown["status"] == "cancelled"
    assert "STOP" in case.desk("/phone", {"agent": "Priya", "offer": OFFER}).json()["detail"]
    assert not case.desk("").json()["can_phone"]


def test_stop_ends_a_call_that_is_going_on(both, sf):
    case = both()
    case.call()
    case.answer()
    case.page("", {"text": "STOP", "ref": "stop-0001"})
    assert (one(sf, case.cid).status, one(sf, case.cid).reason) == ("ended", "stop")


def test_a_person_calls_in_the_day_and_a_few_times_only(both, clock, engine):
    case = both()
    for _ in range(ASKED_A_DAY):
        case.call()
        case.desk("/phone/end", {"agent": "Priya"})
    refused = case.desk("/phone", {"agent": "Priya", "offer": OFFER})
    assert refused.status_code == 409 and "five times" in refused.json()["detail"]
    clock.advance(seconds=timedelta(hours=11, minutes=30).total_seconds())  # 10:30 in the evening
    other = both()
    assert "9 am and 9 pm" in other.desk("/phone", {"agent": "Priya", "offer": OFFER}).json()["detail"]


def test_a_ring_nobody_answers_is_no_reminder(both, clock, engine, sf):
    case = both()
    case.call()
    clock.advance(seconds=RING.total_seconds() + 1)
    engine.calls.expire()
    assert one(sf, case.cid).status == "missed"
    with sf() as session:
        conv = session.get(Conversation, case.cid)
        assert conv.human_takeover and conv.reminder_count == 0
        assert [m for m in session.scalars(select(Event.kind).where(Event.conversation_id == case.cid)) if m == "message.sent"] == ["message.sent"]


def test_a_call_whose_page_is_gone_ends(both, clock, engine, sf):
    case = both()
    case.call()
    case.answer()
    clock.advance(seconds=LOST.total_seconds() + 1)
    engine.calls.expire()
    assert (one(sf, case.cid).status, one(sf, case.cid).reason) == ("ended", "lost")


def test_the_customers_page_can_be_the_first_to_find_no_way_across(both, sf):
    case = both()
    case.call()
    case.answer()
    assert case.page(f"/call/{case.shown['id']}/end", {"lost": True}).status_code == 204
    assert (one(sf, case.cid).status, one(sf, case.cid).reason) == ("ended", "lost")


def test_relay_does_not_speak_in_a_persons_call(both, engine):
    case = both()
    case.call()
    ring = case.shown["id"]
    assert case.page(f"/call/{ring}/answer", {}).status_code == 409
    case.answer()
    turn = case.page(f"/call/{ring}/turn", {"text": "tomorrow evening"})
    assert '"next":"end"' in turn.text
    said = [m for m in case.page().json()["messages"] if m["actor"] == "bot"]
    case.page("", {"text": "tomorrow evening", "ref": "typed-0001"})
    assert [m for m in case.page().json()["messages"] if m["actor"] == "bot"] == said


def test_handing_back_ends_the_persons_call(both, sf):
    case = both()
    case.call()
    case.answer()
    case.desk("/release", {"agent": "Priya"})
    assert one(sf, case.cid).status == "ended"


def test_the_line_is_only_for_this_call(both, engine):
    case, other = both(), both()
    case.call()
    ring = case.shown["id"]
    assert other.page(f"/call/{ring}/line").status_code == 409
    assert other.page(f"/call/{ring}/line", {"answer": ANSWER}).status_code == 409
    case.desk("/phone/end", {"agent": "Priya"})
    assert case.page(f"/call/{ring}/line").status_code == 409
    engine.calls.ring(other.cid, "desk")  # Relay's own call has no line to a person
    assert other.page(f"/call/{other.shown['id']}/line").status_code == 409


# -- Relay calls first, a person last ------------------------------------------------
def ways(case) -> tuple[bool, bool]:
    seen = case.desk("").json()
    return seen["can_call"], seen["can_phone"]


def test_a_person_calls_only_after_relay(both):
    case = both()
    assert ways(case) == (True, False)
    refused = case.desk("/phone", {"agent": "Priya", "offer": OFFER})
    assert refused.status_code == 409 and refused.json()["detail"].startswith("Relay calls first.")
    assert not case.desk("").json()["human_takeover"], "a refused call takes nothing away from Relay"


@pytest.mark.parametrize("status", ["ended", "missed", "declined"])
def test_a_call_that_settled_nothing_opens_the_way_for_a_person(both, status):
    case = both()
    case.relay_tried(status)
    assert ways(case) == (True, True)


def test_a_call_that_the_customer_answered_in_writing_was_no_attempt(both):
    case = both()
    case.relay_tried("cancelled")
    assert ways(case) == (True, False)


def test_relay_goes_first_again_the_next_day(both):
    case = both()
    case.relay_tried(ago=timedelta(hours=25))
    assert ways(case) == (True, False)


@pytest.mark.parametrize("text", ["I want to talk to a person", "This is the worst service, I want to complain"])
def test_a_customer_who_wants_a_person_gets_one(both, text):
    case = both()
    case.page("", {"text": text, "ref": "typed-0001"})
    assert ways(case) == (True, True)


def test_a_person_calls_where_relay_may_not(both, engine):
    case = both()
    engine.handle_customer_message(case.cid, "म भोलि घरमा छैन, पर्सि पठाउनुहोस्")  # Nepali
    assert ways(case) == (False, True)


def test_after_two_calls_by_relay_it_is_a_persons_turn(both, engine, clock):
    case = both()
    for _ in range(2):
        engine.calls.ring(case.cid, "desk")
        assert case.page(f"/call/{case.shown['id']}/decline", {}).status_code == 204
        clock.advance(minutes=1)
    assert ways(case) == (False, True)


def test_after_a_booking_relay_calls_even_when_an_operator_has_the_chat(both, engine):
    """Whatever the operator wants to ask about a booking, Relay can ask it."""
    case = both()
    case.relay_tried()
    case.page("", {"text": "tomorrow evening", "ref": "typed-0001"})
    case.page("", {"text": "yes", "ref": "typed-0002"})
    assert case.desk("").json()["state"] == "resolved"
    case.desk("/takeover", {"agent": "Priya"})
    assert ways(case) == (True, False), "the earlier call no longer counts: the delivery is booked"
    assert case.desk("/call", {"agent": "Priya"}).status_code == 200
    said = case.page(f"/call/{case.shown['id']}/answer", {}).text
    assert "evening" in said and '"next":"listen"' in said
    assert not case.desk("").json()["human_takeover"], "Relay has the chat while they talk"
    assert case.desk("").json()["state"] == "resolved"


# -- the brief ------------------------------------------------------------------
def test_the_brief_says_what_relay_did_and_what_is_open(both, engine, clock):
    case = both()
    assert case.desk("").json()["brief"] == {"call": None, "said": None, "open": "a day and a time"}
    engine.calls.ring(case.cid, "desk")
    case.page(f"/call/{case.shown['id']}/received", {})
    clock.advance(seconds=RING.total_seconds() + 1)
    engine.calls.expire()
    assert case.desk("").json()["brief"]["call"].startswith("Relay called at 10:")
    assert case.desk("").json()["brief"]["call"].endswith("Nobody answered.")
    engine.calls.ring(case.cid, "desk")
    case.page(f"/call/{case.shown['id']}/answer", {})
    case.page(f"/call/{case.shown['id']}/turn", {"text": "tomorrow evening"})
    clock.advance(seconds=65)
    case.page(f"/call/{case.shown['id']}/end", {})
    brief = case.desk("").json()["brief"]
    assert "talked with the customer for 1:05" in brief["call"]
    assert brief["said"] == "tomorrow evening"
    assert brief["open"] == "their yes to Sat, 9 Jan (tomorrow), evening"


def test_the_brief_speaks_english(both):
    case = both(language="te")
    case.page("", {"text": "రేపు సాయంత్రం", "ref": "typed-0001"})
    assert case.desk("").json()["brief"]["open"] == "their yes to Sat, 9 Jan (tomorrow), evening"


def quiet(clock, engine):
    clock.advance(minutes=engine.settings.reminder_after_minutes)
    engine.followups()


def test_somebody_who_is_quiet_with_the_chat_open_is_called_by_relay(both, engine, clock):
    case = both()
    clock.advance(minutes=engine.settings.reminder_after_minutes)
    case.look()
    engine.maintain()
    assert (case.shown["by"], case.shown["status"]) == ("relay", "ringing")
    assert [m["actor"] for m in case.page().json()["messages"]] == ["bot"], "the ring is the reminder"


def test_somebody_whose_app_is_closed_gets_a_message_at_once(both, engine, clock):
    case = both()
    quiet(clock, engine)
    assert case.page().json()["calls"] == []
    assert [m["actor"] for m in case.page().json()["messages"]] == ["bot", "bot"]


def test_a_device_with_notifications_can_ring(both, engine, clock, sf):
    case = both()
    with sf.begin() as session:
        session.add(Subscription(id="sub-1", scope=chat_scope(case.cid), channel="push", target_enc="x", target_tag="x", status="active",
                                 created_at=clock.now(), updated_at=clock.now()))
    quiet(clock, engine)
    assert case.shown["by"] == "relay"


def test_a_brand_can_choose_a_message(both, engine, clock, client, ops_headers):
    case = both()
    settings = next(b for b in client.get("/api/ops/brands", headers=ops_headers).json()["items"] if b["brand"] == BRAND)["settings"]
    client.put(f"/api/ops/brands/{BRAND}", headers=ops_headers, json={**settings, "remind_by": "message"}).raise_for_status()
    clock.advance(minutes=engine.settings.reminder_after_minutes)
    case.look()
    engine.maintain()
    assert case.page().json()["calls"] == []
