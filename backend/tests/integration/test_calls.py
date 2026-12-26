"""Voice calls inside the app. The speech service is the offline stand-in, the
TMS is the simulator, and nobody is ever called."""

from __future__ import annotations

import base64
import contextlib
import json
import os
import random
import threading
from dataclasses import replace
from datetime import datetime

import pytest
from sqlalchemy import select

from relay.api.routes import calls as routes
from relay.conversation import spoken
from relay.conversation.calls import ASKED_A_DAY, MAX_TURNS, VOICED_FOR_A_DEMO, NoCall
from relay.conversation.languages import supported
from relay.core.capability import chat_key
from relay.core.clock import IST
from relay.db.models import BrandSetting, Call, Conversation, Event, Message, Ndr, Notice, UsageRecord
from relay.ops.orders import orders
from relay.simulators.fakesarvam import FakeSarvam
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import ADDRESS_LINE, say, seed_ndr, start

BRAND = "Acme Test"


def wav(seconds: float = 1.0, sound: int = 1) -> bytes:
    data = sound.to_bytes(2, "little") * int(16_000 * seconds)
    fmt = (1).to_bytes(2, "little") * 2 + (16_000).to_bytes(4, "little") + (32_000).to_bytes(4, "little")
    fmt += (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
    head = b"RIFF" + (36 + len(data)).to_bytes(4, "little") + b"WAVEfmt " + (16).to_bytes(4, "little") + fmt
    return head + b"data" + len(data).to_bytes(4, "little") + data


class Phone:
    """The customer's page during a call."""

    def __init__(self, client, engine, cid):
        self.client, self.cid = client, cid
        self.base = f"/api/chat/{cid}/call"
        self.headers = {"Authorization": "Bearer " + chat_key(engine.vault, cid)}
        self.call_id = None
        self.said: list[str] = []

    def post(self, path="", **kwargs):
        headers = {**self.headers, **kwargs.pop("headers", {})}
        return self.client.post(self.base + path, headers=headers, **kwargs)

    def play(self, response) -> str:
        assert response.status_code == 200, response.text
        self.rows = [json.loads(line) for line in response.text.splitlines()]
        self.call_id = next((r["call"]["id"] for r in self.rows if r.get("call")), self.call_id)
        self.said = [r["say"] for r in self.rows if "say" in r]
        return self.rows[-1]["next"]

    def dial(self) -> str:
        return self.play(self.post())

    def ring(self) -> Call | None:
        shown = self.client.get(f"/api/chat/{self.cid}", headers=self.headers).json()["calls"]
        ringing = [c for c in shown if c["status"] == "ringing"]
        self.call_id = ringing[0]["id"] if ringing else None
        return ringing[0] if ringing else None

    def answer(self) -> str:
        assert self.ring()
        return self.play(self.post(f"/{self.call_id}/answer"))

    def say(self, text: str, **extra) -> str:
        return self.play(self.post(f"/{self.call_id}/turn", json={"text": text, **extra}))

    def speak(self, audio: bytes):
        return self.post(f"/{self.call_id}/turn", content=audio, headers={"Content-Type": "audio/wav"})

    def note(self, step: str) -> int:
        return self.post(f"/{self.call_id}/{step}").status_code


@pytest.fixture
def chat(client, engine, fake, tenant_key, monkeypatch):
    monkeypatch.setattr(routes, "PATIENCE_S", 60)  # a busy test machine is no slow TMS

    def build(**ndr):
        item = seed_ndr(fake, tenant_key, **{"language": "en", "brand": BRAND, **ndr})
        cid, _ = engine.start_conversation(tenant_key, item["awb"], channel="chat")
        return Phone(client, engine, cid)

    return build


@pytest.fixture
def calls_first(engine, sf, monkeypatch):
    """The brand follows up by call, and the customer has a device that can ring."""

    def build(**settings):
        monkeypatch.setattr(engine.alerts, "can_ring", lambda *_: True)
        with sf.begin() as session:
            tenant = session.scalars(select(Conversation.tenant_id)).first()
            now = datetime(2027, 1, 8, 10, 30, tzinfo=IST)
            session.add(BrandSetting(
                tenant_id=tenant, brand=BRAND, display_name=BRAND, voice_enabled=True, created_at=now, updated_at=now,
                actions_enabled=["reattempt", "address", "prepaid", "rto"], **settings
            ))

    return build


@pytest.fixture
def speech(engine, monkeypatch):
    fake = FakeSarvam()
    monkeypatch.setattr(engine, "settings", replace(engine.settings, sarvam_api_key="test-key"))
    monkeypatch.setattr(engine, "speech_transport", fake.transport())
    monkeypatch.setattr(routes, "VOICES", routes._Voices())
    monkeypatch.setenv("RELAY_SARVAM_SPEECH", "true")
    return fake


def conv(sf, cid) -> Conversation:
    with sf() as session:
        found = session.get(Conversation, cid)
        session.expunge(found)
        return found


def the_calls(sf, cid) -> list[tuple[str, str, str | None]]:
    with sf() as session:
        return [tuple(row) for row in session.execute(
            select(Call.by, Call.status, Call.reason).where(Call.conversation_id == cid).order_by(Call.rang_at, Call.id)
        )]


def templates_sent(sf, cid) -> list[str]:
    with sf() as session:
        return list(session.scalars(select(Message.template).where(Message.conversation_id == cid, Message.actor == "bot").order_by(Message.id)))


# -- the conversation ----------------------------------------------------------
def test_a_booking_by_voice_from_hello_to_goodbye(chat, sf, fake, tenant_key):
    phone = chat()
    assert phone.dial() == "listen"
    assert phone.said[0].startswith("Hello! This is the automatic assistant") and BRAND in phone.said[0]
    assert "day" in " ".join(phone.said[1:])
    assert phone.say("tomorrow evening") == "listen"
    assert " ".join(phone.said) == (
        "So, delivery on Saturday, 9 January, tomorrow, evening. Is that right? Say yes, or tell me another day or time."
    )
    assert fake.bookings(tenant_key) == []  # nothing before the yes
    assert phone.say("yes") == "listen"
    [booking] = fake.bookings(tenant_key)
    assert (booking["date"], booking["slot"]) == ("2027-01-09", "evening")
    assert "booked" in phone.said[0] and phone.said[-1] == "Is there anything else?"
    assert phone.say("no thanks") == "end"
    assert phone.said == ["Thank you. Goodbye."]
    assert the_calls(sf, phone.cid) == [("customer", "ended", "finished")]
    assert len(fake.bookings(tenant_key)) == 1
    with sf() as session:
        words = session.execute(select(Message.actor, Message.channel).where(Message.actor == "customer")).all()
    assert words == [("customer", "voice")] * 2  # the goodbye is not a message to the team


def test_a_new_day_after_the_booking_is_still_heard(chat, fake, tenant_key):
    phone = chat()
    phone.dial()
    phone.say("tomorrow evening")
    phone.say("yes")
    phone.say("no wait, sunday")  # not "nothing else"
    assert phone.rows[-1]["next"] != "end" or "team" in " ".join(phone.said).lower()
    assert len(fake.bookings(tenant_key)) == 1


def test_the_same_answer_sent_twice_counts_once(chat, sf):
    phone = chat()
    phone.dial()
    for _ in range(2):
        phone.say("tomorrow evening", ref="answer-0001")
    with sf() as session:
        assert len(session.scalars(select(Message).where(Message.actor == "customer")).all()) == 1


def test_stop_ends_the_call_and_nobody_rings_again(chat, engine, sf):
    phone = chat()
    phone.dial()
    assert phone.say("stop calling me") == "end"
    assert phone.said[-1] == "Thank you. Goodbye."
    assert conv(sf, phone.cid).opted_out
    assert the_calls(sf, phone.cid) == [("customer", "ended", "stop")]
    assert phone.post().status_code == 409
    with pytest.raises(NoCall, match="STOP"):
        engine.calls.ring(phone.cid, "desk")


@pytest.mark.parametrize(("language", "stop", "confirmed"), [
    ("en", "Stop. Do not contact me again.", "Okay, you won't receive any more messages from us about this delivery."),
    ("hi", "मुझे कॉल मत करो, स्टॉप", "ठीक है, इस डिलीवरी के बारे में अब आपको कोई संदेश नहीं भेजा जाएगा।"),
])
def test_a_spoken_stop_is_confirmed_aloud(chat, engine, monkeypatch, language, stop, confirmed):
    monkeypatch.setattr(engine, "settings", replace(engine.settings, stop_acknowledgement="confirm_once"))
    phone = chat(language=language)
    phone.dial()
    assert phone.say(stop) == "end"
    assert phone.said[0] == confirmed and len(phone.said) == 2  # then the goodbye


def test_stop_is_heard_after_anything_else(chat, sf):
    phone = chat()
    phone.dial()
    phone.say("tomorrow evening")
    phone.say("yes")
    assert phone.say("no, stop") == "end"
    assert conv(sf, phone.cid).opted_out


def test_a_person_who_takes_over_ends_the_call(chat, engine, sf):
    phone = chat()
    phone.dial()
    engine.set_takeover(phone.cid, "desk", True)
    assert the_calls(sf, phone.cid) == [("customer", "ended", "takeover")]
    assert phone.say("tomorrow evening") == "end"
    assert phone.post().status_code == 409


def test_asking_for_a_person_ends_the_call_with_the_team(chat, sf):
    phone = chat()
    phone.dial()
    assert phone.say("I want to talk to a person") == "end"
    assert conv(sf, phone.cid).state == "escalated"
    assert the_calls(sf, phone.cid)[0][2] == "handed_over"


def test_silence_repeats_the_question_once_then_says_goodbye(chat, sf):
    phone = chat()
    phone.dial()
    phone.say("tomorrow evening")
    assert phone.say("") == "listen"
    assert phone.said[0].startswith("Sorry, I did not hear you.")
    assert "Is that right?" in " ".join(phone.said)
    assert phone.say("") == "end"
    assert the_calls(sf, phone.cid) == [("customer", "ended", "silence")]
    assert conv(sf, phone.cid).state == "awaiting_confirmation"  # the chat goes on where the call ended
    assert conv(sf, phone.cid).followup_due_at


def test_relay_asks_for_a_moment_when_the_answer_takes_long(chat, fake, tenant_key, monkeypatch):
    phone = chat()
    phone.dial()
    phone.say("tomorrow evening")
    monkeypatch.setattr(routes, "PATIENCE_S", 0)
    assert phone.say("yes") == "listen"
    assert phone.said[0] == spoken.line("moment", "en") and "booked" in phone.said[1]
    assert len(fake.bookings(tenant_key)) == 1


def test_a_booking_the_tms_confirms_late_is_said_when_it_is_known(chat, engine, transport, sf, fake, tenant_key, clock):
    phone = chat()
    phone.dial()
    phone.say("tomorrow evening")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    transport.add(FaultRule("GET", "", Fault.ERROR_500_BEFORE, times=50))
    assert phone.say("yes") == "wait"
    assert "booked" not in " ".join(phone.said)  # never claimed before the TMS says so
    transport.rules.clear()
    clock.advance(seconds=60)
    phone.note("alive")
    clock.advance(seconds=60)
    engine.maintain()
    assert phone.play(phone.post(f"/{phone.call_id}/more")) == "listen"
    assert "booked" in " ".join(phone.said)
    assert len(fake.bookings(tenant_key)) == 1


def test_a_call_has_a_limit(chat, sf):
    phone = chat()
    phone.dial()
    for n in range(MAX_TURNS):
        if phone.say(["tomorrow evening", "day after tomorrow morning"][n % 2]) == "end":
            break
    assert the_calls(sf, phone.cid) == [("customer", "ended", "time")]


def test_a_page_that_is_gone_ends_the_call(chat, engine, sf, clock):
    phone = chat()
    phone.dial()
    clock.advance(seconds=60)
    assert phone.note("alive") == 204
    clock.advance(seconds=60)
    engine.maintain()
    assert the_calls(sf, phone.cid)[0][1] == "live"
    clock.advance(seconds=20)
    engine.maintain()
    assert the_calls(sf, phone.cid) == [("customer", "ended", "lost")]


def test_dialling_again_replaces_a_call_left_open(chat, sf, clock):
    phone = chat()
    phone.dial()
    clock.advance(seconds=5)
    phone.dial()
    assert the_calls(sf, phone.cid) == [("customer", "ended", "lost"), ("customer", "live", None)]


def test_two_pages_dialling_at_once_leave_one_call(chat, sf):
    phone = chat()
    threads = [threading.Thread(target=phone.post) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [status for _, status, _ in the_calls(sf, phone.cid)].count("live") == 1


def test_a_call_belongs_to_its_own_chat(chat):
    one, other = chat(), chat()
    one.dial()
    other.call_id = one.call_id
    assert other.post(f"/{one.call_id}/turn", json={"text": "yes"}).json() == {"next": "end", "why": "over"}
    assert other.note("end") == 409
    assert one.client.post(one.base).status_code == 403  # no key
    assert one.note("nonsense") == 404


# -- when Relay rings ------------------------------------------------------------
def test_a_brand_may_call_instead_of_sending_the_reminder(chat, calls_first, engine, sf, clock):
    phone = chat()
    calls_first()
    before = templates_sent(sf, phone.cid)
    clock.advance(minutes=30)
    engine.maintain()
    assert phone.ring()["by"] == "relay"
    assert templates_sent(sf, phone.cid) == before  # the ring is the reminder
    assert phone.note("received") == 204
    clock.advance(seconds=46)
    engine.maintain()
    assert the_calls(sf, phone.cid) == [("relay", "missed", None)]
    assert conv(sf, phone.cid).state != "escalated"
    clock.advance(minutes=61)
    engine.maintain()
    assert (conv(sf, phone.cid).state, conv(sf, phone.cid).escalation_reason) == ("escalated", "no_reply")
    assert templates_sent(sf, phone.cid) == before and len(the_calls(sf, phone.cid)) == 1


def test_a_ring_that_reached_no_device_becomes_the_reminder_message(chat, calls_first, engine, sf, clock):
    phone = chat()
    calls_first()
    clock.advance(minutes=30)
    engine.maintain()
    clock.advance(seconds=46)
    engine.maintain()
    assert the_calls(sf, phone.cid) == [("relay", "missed", "not_shown")]
    assert templates_sent(sf, phone.cid)[-1] == "reminder"
    clock.advance(minutes=61)
    engine.maintain()
    assert conv(sf, phone.cid).escalation_reason == "no_reply"
    assert templates_sent(sf, phone.cid).count("reminder") == 1


def test_an_answered_ring_talks_and_is_the_only_reminder(chat, calls_first, engine, sf, clock):
    phone = chat()
    calls_first()
    clock.advance(minutes=30)
    engine.maintain()
    assert phone.answer() == "listen"
    assert "We could not deliver your order." in " ".join(phone.said)
    assert phone.say("tomorrow evening") == "listen"
    assert phone.note("end") == 204
    assert the_calls(sf, phone.cid) == [("relay", "ended", "hung_up")]
    clock.advance(minutes=200)
    engine.maintain()
    assert conv(sf, phone.cid).escalation_reason == "no_reply"  # no second reminder, no second ring
    assert len(the_calls(sf, phone.cid)) == 1


def test_nobody_is_handed_over_while_they_talk(chat, engine, sf, clock):
    phone = chat()
    phone.dial()
    for _ in range(40):
        clock.advance(minutes=1)
        phone.note("alive")
        engine.maintain()
    assert conv(sf, phone.cid).state != "escalated" and the_calls(sf, phone.cid)[0][1] == "live"


def test_a_declined_ring_counts_as_the_reminder(chat, calls_first, engine, sf, clock):
    phone = chat()
    calls_first()
    clock.advance(minutes=30)
    engine.maintain()
    phone.ring()
    assert phone.note("decline") == 204
    assert the_calls(sf, phone.cid) == [("relay", "declined", None)]
    clock.advance(minutes=61)
    engine.maintain()
    assert conv(sf, phone.cid).escalation_reason == "no_reply"


def test_a_written_answer_stops_the_ringing(chat, calls_first, engine, sf, clock):
    phone = chat()
    calls_first()
    clock.advance(minutes=30)
    engine.maintain()
    assert phone.ring()
    engine.handle_customer_message(phone.cid, "tomorrow evening", channel="chat")
    assert the_calls(sf, phone.cid) == [("relay", "cancelled", "wrote")]
    assert conv(sf, phone.cid).state == "awaiting_confirmation"


def test_nobody_is_rung_at_night(chat, calls_first, engine, sf, clock):
    phone = chat()
    calls_first(quiet_start_hour=0, quiet_end_hour=0)
    clock.set(datetime(2027, 1, 8, 21, 15, tzinfo=IST))
    engine.maintain()
    assert the_calls(sf, phone.cid) == []
    assert templates_sent(sf, phone.cid)[-1] == "reminder"  # a message may be read in the morning


def test_evaluator_chats_are_never_rung(client, engine, fake, tenant_key, calls_first, sf, clock):
    cid, _ = engine.start_conversation(tenant_key, seed_ndr(fake, tenant_key, language="en", brand=BRAND)["awb"])
    calls_first()
    clock.advance(minutes=30)
    engine.maintain()
    assert the_calls(sf, cid) == [] and templates_sent(sf, cid)[-1] == "reminder"


# -- the desk asks Relay to call ----------------------------------------------------
def test_the_desk_can_let_relay_call_someone_who_did_not_reply(chat, engine, sf, clock):
    phone = chat()
    clock.advance(minutes=30)
    engine.maintain()
    clock.advance(minutes=61)
    engine.maintain()
    assert conv(sf, phone.cid).escalation_reason == "no_reply"
    engine.calls.ring(phone.cid, "desk")
    assert phone.answer() == "listen"
    phone.say("tomorrow evening")
    assert conv(sf, phone.cid).state == "awaiting_confirmation"


def test_a_missed_desk_call_goes_back_to_the_desk(chat, engine, sf, clock):
    phone = chat()
    clock.advance(minutes=30)
    engine.maintain()
    clock.advance(minutes=61)
    engine.maintain()
    engine.calls.ring(phone.cid, "desk")
    phone.ring()
    phone.note("received")
    clock.advance(seconds=46)
    engine.maintain()
    assert (conv(sf, phone.cid).state, conv(sf, phone.cid).escalation_reason) == ("escalated", "no_reply")


def test_the_desk_cannot_call_too_often(chat, engine, clock):
    phone = chat()
    for _ in range(2):
        engine.calls.ring(phone.cid, "desk")
        phone.ring()
        with pytest.raises(NoCall, match="going on"):
            engine.calls.ring(phone.cid, "desk")
        phone.note("decline")
        clock.advance(minutes=1)
        engine.set_takeover(phone.cid, "desk", False)
    with pytest.raises(NoCall, match="twice"):
        engine.calls.ring(phone.cid, "desk")


def test_the_desk_does_not_call_about_a_finished_delivery(chat, engine, sf):
    phone = chat()
    with sf.begin() as session:
        session.get(Conversation, phone.cid).state = "closed"
    with pytest.raises(NoCall, match="no reason"):
        engine.calls.ring(phone.cid, "desk")


def test_relay_never_calls_about_a_booking_by_itself(chat, engine, sf):
    """An operator may let it: then it says what is booked and asks whether anything is left to do."""
    phone = chat()
    for text in ("tomorrow evening", "yes"):
        engine.handle_customer_message(phone.cid, text, channel="chat")
    with sf() as session:
        now = session.get(Conversation, phone.cid)
        assert engine.calls.why_not(session, now, session.get(Ndr, now.ndr_pk), "relay") == "finished"
    engine.calls.ring(phone.cid, "desk")
    assert phone.answer() == "listen"
    assert any("evening" in line for line in phone.said) and "anything else" in phone.said[-1].lower(), phone.said
    phone.say("monday morning please")
    assert (conv(sf, phone.cid).state, conv(sf, phone.cid).escalation_reason) == ("escalated", "change_after_booking"), "never booked twice"


@pytest.mark.parametrize("language", ["en", "te"])
def test_a_call_after_the_payment_was_changed_asks_for_the_day(chat, engine, sf, language):
    phone = chat(language=language, payment_mode="COD")
    for text in ("I want to pay online", "yes"):
        engine.handle_customer_message(phone.cid, text, channel="chat")
    engine.calls.ring(phone.cid, "desk")
    assert phone.answer() == "listen"
    assert "?" in phone.said[-1], phone.said
    phone.say("tomorrow evening")
    phone.say("yes")
    assert conv(sf, phone.cid).proposal_slot == "evening"


def test_two_wishes_in_one_sentence_are_heard_and_asked_one_after_the_other(chat, fake, tenant_key):
    phone = chat(reason="COD_NOT_READY", payment_mode="COD")
    phone.dial()
    assert phone.say("I'll pay online, bring it tomorrow evening") == "listen"
    assert "pay online" in " ".join(phone.said) and "evening" not in " ".join(phone.said)
    assert phone.say("yes") == "listen"
    said = " ".join(phone.said)
    assert said.endswith("Say yes, or tell me another day or time.") and "evening" in said and "anything else" not in said
    assert not fake.bookings(tenant_key)
    assert phone.say("yes") == "listen" and phone.said[-1] == "Is there anything else?"
    [booking] = fake.bookings(tenant_key)
    assert (booking["date"], booking["slot"]) == ("2027-01-09", "evening")


def test_nobody_is_called_about_a_parcel_that_goes_back(chat, engine):
    phone = chat()
    for text in ("cancel the order, send it back", "yes"):
        engine.handle_customer_message(phone.cid, text, channel="chat")
    with pytest.raises(NoCall, match="no reason"):
        engine.calls.ring(phone.cid, "desk")


# -- speech --------------------------------------------------------------------------
def test_speech_goes_through_the_service_and_is_metered(chat, speech, sf):
    phone = chat()
    phone.dial()
    assert all(base64.b64decode(r["audio"]).startswith(b"FAKEWAV:en-IN") for r in phone.rows if "say" in r)
    speech.add_transcript(wav(1.0, 7), "tomorrow evening", "en-IN")
    assert phone.play(phone.speak(wav(1.0, 7))) == "listen"
    assert phone.rows[0] == {"heard": "tomorrow evening"}
    with sf() as session:
        rows = {(u.operation, u.unit): u for u in session.scalars(select(UsageRecord)) if u.operation == "stt"}
        spoken_chars = sum(u.units for u in session.scalars(select(UsageRecord).where(UsageRecord.operation == "tts")))
        cost = sum(u.cost_inr for u in session.scalars(select(UsageRecord)))
    assert rows[("stt", "seconds")].units == 1.0
    assert spoken_chars > 50 and cost == pytest.approx(1 / 120 + spoken_chars * 0.002)


def test_a_sentence_is_paid_for_once(chat, speech):
    chat().dial()
    paid = len(speech.calls)
    chat().dial()
    assert len(speech.calls) == paid


def test_an_address_is_typed_and_never_reaches_the_speech_service(chat, speech, sf, fake, tenant_key):
    phone = chat(reason="ADDRESS_ISSUE")
    assert phone.dial() == "type"
    assert "type your address" in " ".join(phone.said).lower()
    before = len(speech.calls)
    refused = phone.speak(wav())
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "type"
    assert len(speech.calls) == before
    assert phone.say("12 Rose Garden Road, near Lake View School, Testpur 110042") == "type"
    assert "check the address on your screen" in " ".join(phone.said).lower()
    phone.say("yes")
    assert "Rose Garden" not in speech.sent_text() and ADDRESS_LINE not in speech.sent_text()
    with sf() as session:
        assert not any("Rose Garden" in (m or "") for m in session.scalars(select(Message.spoken)))


def test_a_voice_note_is_refused_while_an_address_is_given(chat, speech):
    phone = chat(reason="ADDRESS_ISSUE")
    before = len(speech.calls)
    response = phone.client.post(
        f"/api/chat/{phone.cid}/transcribe", headers={**phone.headers, "Content-Type": "audio/webm"}, content=b"x"
    )
    assert response.status_code == 409 and len(speech.calls) == before
    assert phone.client.get(f"/api/chat/{phone.cid}", headers=phone.headers).json()["calling_agent"] is False


def test_a_call_goes_on_when_the_speech_service_is_down(chat, speech, sf):
    phone = chat()
    phone.dial()
    speech.fail_with = 503
    assert phone.play(phone.speak(wav())) == "listen"
    assert all(r["audio"] is None for r in phone.rows if "say" in r)
    assert next(r["call"] for r in phone.rows if "call" in r)["voiced"] is False
    assert phone.say("tomorrow evening") == "listen"  # the browser listens itself
    assert conv(sf, phone.cid).state == "awaiting_confirmation"


def test_only_a_short_plain_recording_is_accepted(chat, speech):
    phone = chat()
    phone.dial()
    before = len(speech.calls)
    assert phone.speak(b"").status_code == 422
    assert phone.speak(b"RIFF" + b"0" * 100).status_code == 415
    assert phone.speak(wav(21)).status_code == 413
    assert phone.speak(b"0" * 1_100_000).status_code == 413
    assert phone.post(f"/{phone.call_id}/turn", content=b"x", headers={"Content-Type": "audio/webm"}).status_code == 415
    assert phone.post(f"/{phone.call_id}/turn", json={"text": "x" * 4001}).status_code == 422
    assert len(speech.calls) == before


def test_paid_speech_has_a_daily_limit(chat, speech, engine, monkeypatch, clock):
    monkeypatch.setattr(engine, "settings", replace(engine.settings, call_daily_limit=1))
    one, two = chat(), chat()
    one.dial()
    assert one.rows[-2].get("audio")
    two.dial()  # still a call, with the device's own voice
    assert two.rows[-1] == {"next": "listen"} and not any(r.get("audio") for r in two.rows)
    clock.advance(hours=25)
    three = chat()
    three.dial()
    assert three.rows[-2].get("audio")


def test_a_language_without_a_paid_voice_uses_the_device(chat, speech):
    phone = chat(language="ur")
    phone.dial()
    assert {r["locale"] for r in phone.rows if "say" in r} == {"ur-IN"}
    assert not any(r.get("audio") for r in phone.rows)


def test_a_hinglish_chat_is_spoken_in_hindi_and_heard_in_roman_letters(chat, speech, sf):
    phone = chat(language="hinglish")
    phone.dial()
    assert {r["locale"] for r in phone.rows if "say" in r} == {"hi-IN"}
    assert "नमस्ते" in phone.said[0]
    speech.add_transcript(wav(1, 3), "kal shaam ko", "hi-IN")
    phone.play(phone.speak(wav(1, 3)))
    assert conv(sf, phone.cid).language == "hinglish"
    assert conv(sf, phone.cid).state == "awaiting_confirmation"


def asked_in(speech) -> list[str]:
    return [c.body["language_code"] for c in speech.calls if c.path == "/speech-to-text"]


@pytest.mark.parametrize(("language", "code", "guessed", "really"), [
    ("hi", "hi-IN", "Kalsham.", "कल शाम को"),  # what the live service made of these when it had to guess
    ("ta", "ta-IN", "La Rai Ma Rai.", "நாளை மாலை"),
    ("te", "te-IN", "Rebus yantra.", "రేపు సాయంత్రం"),
])
def test_an_answer_is_heard_in_the_language_of_the_chat(chat, speech, sf, language, code, guessed, really):
    phone = chat(language=language)
    phone.dial()
    speech.add_transcript(wav(3.0, 5), guessed, "en-IN", asked="unknown")
    speech.add_transcript(wav(3.0, 5), really, code, asked=code)
    phone.play(phone.speak(wav(3.0, 5)))
    assert phone.rows[0] == {"heard": really} and asked_in(speech) == [code]
    assert conv(sf, phone.cid).state == "awaiting_confirmation"


def test_a_customer_who_speaks_another_language_is_heard_too(chat, speech, sf):
    phone = chat(language="hi")
    phone.dial()
    speech.add_transcript(wav(3.0, 6), "नल मल", "hi-IN", asked="hi-IN")
    speech.add_transcript(wav(3.0, 6), "நாளை மாலை", "ta-IN", asked="unknown")
    phone.play(phone.speak(wav(3.0, 6)))
    assert asked_in(speech) == ["hi-IN", "unknown"]
    assert (conv(sf, phone.cid).language, conv(sf, phone.cid).state) == ("ta", "awaiting_confirmation")


@pytest.mark.parametrize(("seconds", "asked"), [(3.0, ["te-IN", "unknown"]), (1.0, ["te-IN"])])
def test_what_nobody_understands_is_asked_again(chat, speech, sf, seconds, asked):
    """A sound too short to tell its language is not guessed at."""
    phone = chat(language="te")
    phone.dial()
    speech.add_transcript(wav(seconds, 8), "ఆ మూలం", "te-IN", asked="te-IN")
    speech.add_transcript(wav(seconds, 8), "Ah moolam", "en-IN", asked="unknown")
    phone.play(phone.speak(wav(seconds, 8)))
    assert phone.rows[0] == {"heard": "ఆ మూలం"} and asked_in(speech) == asked
    assert conv(sf, phone.cid).state != "awaiting_confirmation"


@pytest.mark.parametrize(("seconds", "said", "language"), [(3.0, "రేపు సాయంత్రం", "te"), (1.4, "நாளை மாலை", "ta"), (3.0, "कल शाम को", "hi")])
def test_words_the_service_misses_in_one_language_are_listened_to_in_any(chat, speech, sf, seconds, said, language):
    """Telugu spoken in an English chat came back as nothing at all, and Relay took it for silence."""
    phone = chat(language="en")
    phone.dial()
    speech.add_transcript(wav(seconds, 9), "", "en-IN", asked="en-IN")
    speech.add_transcript(wav(seconds, 9), said, "xx-IN", asked="unknown")
    phone.play(phone.speak(wav(seconds, 9)))
    assert phone.rows[0] == {"heard": said} and asked_in(speech) == ["en-IN", "unknown"]
    assert (conv(sf, phone.cid).language, conv(sf, phone.cid).state) == (language, "awaiting_confirmation")


@pytest.mark.parametrize("guess", ["Yes.", "हाँ", "అవును", "ஆமா"])
def test_a_noise_is_never_taken_for_a_yes(chat, speech, sf, guess):
    """Nothing was heard in the chat's language, so a bare yes in any other is asked again."""
    phone = chat(language="en")
    phone.dial()
    phone.say("tomorrow evening")
    speech.add_transcript(wav(3.0, 10), "", "en-IN", asked="en-IN")
    speech.add_transcript(wav(3.0, 10), guess, "xx-IN", asked="unknown")
    phone.play(phone.speak(wav(3.0, 10)))
    assert "heard" not in phone.rows[0] and conv(sf, phone.cid).state == "awaiting_confirmation"


def test_a_long_answer_in_another_language_reaches_relay_even_if_the_rules_cannot_read_it(chat, speech, sf):
    phone = chat(language="en")
    phone.dial()
    speech.add_transcript(wav(4.0, 11), "Manow Rilo Warsham", "en-IN", asked="en-IN")
    speech.add_transcript(wav(4.0, 11), "మన ఊరిలో వర్షం పడింది", "te-IN", asked="unknown")
    phone.play(phone.speak(wav(4.0, 11)))
    assert phone.rows[0] == {"heard": "మన ఊరిలో వర్షం పడింది"} and conv(sf, phone.cid).language == "te"


@pytest.mark.parametrize(("heard", "language"), [("कॅन यू प्लीज सेंड इट", None), ("मला उद्या संध्याकाळी पाहिजे", "mr")])
def test_one_odd_word_does_not_change_the_language_of_a_call(chat, speech, sf, heard, language):
    """Speech is written in the letters of the language Relay listens for, so one word proves nothing."""
    phone = chat(language="hi")
    phone.dial()
    before = conv(sf, phone.cid).language
    speech.add_transcript(wav(3.0, 12), heard, "hi-IN", asked="hi-IN")
    phone.play(phone.speak(wav(3.0, 12)))
    assert conv(sf, phone.cid).language == (language or before)


def test_a_customer_who_speaks_is_asked_twice_before_relay_says_goodbye(chat, speech, sf):
    phone = chat(language="en")
    phone.dial()
    for seed in (13, 14):
        speech.add_transcript(wav(3.0, seed), "", "en-IN")
        assert phone.play(phone.speak(wav(3.0, seed))) == "listen"
    speech.add_transcript(wav(3.0, 15), "", "en-IN")
    assert phone.play(phone.speak(wav(3.0, 15))) == "end"


# -- a notification for a ring ---------------------------------------------------------
def test_a_ring_sends_a_push_and_no_email(chat, engine, sf):
    from relay.db.models import Subscription

    phone = chat()
    with sf.begin() as session:
        for channel in ("push", "email"):
            session.add(Subscription(
                id=f"sub-{channel}", scope="chat:" + phone.cid, channel=channel, status="active", target_enc="x",
                target_tag=channel, created_at=engine.clock.now(), updated_at=engine.clock.now(),
            ))
    engine.calls.ring(phone.cid, "desk")
    with sf() as session:
        assert session.scalars(select(Notice.subscription_id).where(Notice.kind == "call")).all() == ["sub-push"]


# -- in any order ------------------------------------------------------------------------
@pytest.mark.parametrize("seed", range(int(os.getenv("RELAY_CALL_FROM", "0")), int(os.getenv("RELAY_CALL_RUNS", "25"))))
def test_calls_keep_their_rules_in_any_order(seed, chat, calls_first, engine, sf, clock, fake, tenant_key):
    """Random calls, answers, silences, takeovers and waits. What must never happen, never does."""
    dice = random.Random(seed)
    phone = chat(reason=dice.choice(["CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "COD_NOT_READY", "CUSTOMER_REFUSED"]))
    if dice.random() < 0.7:
        calls_first(quiet_start_hour=0, quiet_end_hour=0)
    answers = ["tomorrow evening", "yes", "no", "", "saturday morning", "who are you", "call me later", "ok thanks", "12 MG Road 110042"]
    yes_heard = 0

    def ring():
        with contextlib.suppress(NoCall):
            engine.calls.ring(phone.cid, "desk")

    def pick_up():
        if phone.ring():
            dice.choice([lambda: phone.play(phone.post(f"/{phone.call_id}/answer")), lambda: phone.note("received"), lambda: phone.note("decline")])()

    def talk():
        nonlocal yes_heard
        if phone.call_id and the_calls(sf, phone.cid)[-1][1] == "live":
            text = dice.choice(answers)
            yes_heard += text in ("yes", "ok thanks")
            phone.say(text)

    def write():
        nonlocal yes_heard
        text = dice.choice([*answers[:3], "call me", "i want to talk to a person"])
        yes_heard += text == "yes"
        engine.handle_customer_message(phone.cid, text, channel="chat")

    def wait():
        clock.advance(seconds=dice.choice([5, 50, 90, 1800, 3700]))
        engine.maintain()

    def dial():
        response = phone.post()
        if response.status_code == 200:
            phone.play(response)

    def desk():
        engine.set_takeover(phone.cid, "desk", dice.random() < 0.5)

    stopped = None
    for _ in range(30):
        dice.choices([ring, pick_up, talk, write, wait, dial, desk], weights=[2, 3, 8, 2, 4, 2, 1])[0]()
        if dice.random() < 0.02:
            engine.handle_customer_message(phone.cid, "STOP", channel="chat")
        now, rows = conv(sf, phone.cid), the_calls(sf, phone.cid)
        still_open = [row for row in rows if row[1] in ("ringing", "live")]
        assert len(still_open) <= 1
        assert not now.opted_out or not still_open
        assert not now.human_takeover or all(row[:2] == ("desk", "ringing") for row in still_open)  # let by the operator who has the chat
        assert len(fake.bookings(tenant_key)) <= yes_heard
        sent = templates_sent(sf, phone.cid)
        reminders = sum(name.startswith("reminder") for name in sent)
        assert reminders + sum(by == "relay" and reason != "not_shown" for by, _, reason in rows) <= 1, (rows, sent)
        if stopped is not None:
            assert (len(sent), len(rows)) == stopped  # nothing at all after STOP
        elif now.opted_out:
            stopped = (len(sent), len(rows))


# -- the desk and the order page -----------------------------------------------------------
def test_an_operator_presses_call_and_follows_it(chat, client, ops_headers, sf):
    phone = chat()
    case = f"/api/ops/conversations/{phone.cid}"
    assert client.get(case, headers=ops_headers).json()["can_call"] is True
    assert client.post(case + "/call", json={"agent": "Asha"}).status_code == 401
    shown = client.post(case + "/call", headers=ops_headers, json={"agent": "Asha"}).json()["case"]
    assert (shown["call"], shown["can_call"], shown["calls"][0]["by"]) == ("ringing", False, "desk")
    assert client.get("/api/ops/conversations", headers=ops_headers).json()["items"][0]["call"] == "ringing"
    again = client.post(case + "/call", headers=ops_headers, json={"agent": "Ravi"})
    assert again.status_code == 409 and again.json()["detail"] == "A call is already going on."

    phone.answer()
    phone.say("tomorrow evening")
    assert client.get(case, headers=ops_headers).json()["call"] == "live"
    phone.note("end")
    shown = client.get(case, headers=ops_headers).json()
    assert shown["call"] is None and shown["calls"][0]["status"] == "ended"
    rang = next(e for e in shown["timeline"] if e["kind"] == "call.ringing")
    assert (rang["actor"], rang["detail"]["agent"]) == ("agent", "Asha")


@pytest.mark.parametrize(
    ("before", "why"),
    [
        (lambda engine, cid: engine.handle_customer_message(cid, "STOP"), "The customer wrote STOP, so Relay will not call."),
        (lambda engine, cid: engine.handle_customer_message(cid, "म भोलि घरमा छैन, पर्सि पठाउनुहोस्"), "Only a person can settle this case, so Relay does not call."),
    ],
)
def test_the_desk_cannot_ring_everyone(chat, client, engine, ops_headers, sf, before, why):
    phone = chat()
    before(engine, phone.cid)
    refused = client.post(f"/api/ops/conversations/{phone.cid}/call", headers=ops_headers, json={"agent": "Asha"})
    assert (refused.status_code, refused.json()["detail"]) == (409, why)
    assert the_calls(sf, phone.cid) == []


def test_the_order_page_learns_that_its_chat_rings(chat, engine, sf):
    phone = chat()

    def ringing() -> bool:
        with sf() as session:
            return orders(session, engine, Conversation.id == phone.cid)[0]["ringing"]

    assert ringing() is False
    engine.calls.ring(phone.cid, "Asha")
    assert ringing() is True
    phone.answer()
    assert ringing() is False


def test_what_is_typed_in_a_call_is_not_marked_as_spoken(chat, sf):
    phone = chat()
    phone.dial()
    phone.say("tomorrow evening", typed=True)
    phone.say("yes")
    with sf() as session:
        channels = session.scalars(select(Message.channel).where(Message.conversation_id == phone.cid, Message.actor == "customer").order_by(Message.id)).all()
    assert channels == ["chat", "voice"]


def test_the_page_knows_whether_a_call_has_the_speech_service(chat, client, speech, engine, sf, monkeypatch):
    phone = chat()

    def service() -> bool:
        return client.get(f"/api/chat/{phone.cid}", headers=phone.headers).json()["call_voice"]

    assert service() is True
    monkeypatch.setattr(engine, "settings", replace(engine.settings, call_daily_limit=0))
    assert service() is False


# -- the words ---------------------------------------------------------------------------
def test_every_language_can_hold_a_call():
    english = spoken._wording()["en"]
    for language in supported():
        words = spoken._wording()[spoken.voice_language(language)]
        assert words.keys() == english.keys()
        assert all(value.strip() for value in words.values())
        for key, text in words.items():
            assert {"{brand}", "{date}", "{slot}"} & set(_fields(text)) == {"{brand}", "{date}", "{slot}"} & set(_fields(english[key])), (language, key)


def test_a_spoken_sentence_needs_nothing_the_written_one_lacks():
    """"Hello" in a call once took the opening line, which names the brand, and failed."""
    from relay.conversation import templates

    for language in supported():
        for key, text in spoken._wording()[spoken.voice_language(language)].items():
            if key in templates._T:
                assert set(_fields(text)) <= set(_fields(templates._T[key]["en"])), (language, key)


@pytest.mark.parametrize("language", supported())
def test_hello_is_answered_in_a_call(chat, language):
    hello = {
        "en": "hello?", "hinglish": "haan hello", "hi": "हेलो", "ta": "ஹலோ", "te": "హలో", "kn": "ಹಲೋ", "ml": "ഹലോ", "mr": "हॅलो",
        "gu": "હેલો", "bn": "হ্যালো", "as": "হেল্লো", "or": "ହେଲୋ", "pa": "ਹੈਲੋ", "ur": "ہیلو",
    }
    phone = chat(language=language)
    phone.dial()
    question = phone.said[-1]
    assert phone.say(hello[language]) == "listen"
    assert phone.said and question in " ".join(phone.said), phone.said  # and the open question again


PICKED_UP = {  # "yes, tell me", "say that again", "one minute", "I will talk later"
    "en": ("yes, tell me", "sorry, I can't hear you", "one minute", "I'm driving, call me later"),
    "hinglish": ("haan boliye", "awaaz nahi aa rahi, phir se boliye", "ek minute ruko", "baad mein baat karte hain"),
    "hi": ("हाँ बोलिए", "फिर से बोलिए", "एक मिनट रुकिए", "बाद में बात करते हैं"),
    "ta": ("சொல்லுங்க", "மறுபடியும் சொல்லுங்க", "ஒரு நிமிஷம்", "அப்புறம் பேசலாம்"),
    "te": ("చెప్పండి", "వినపడటం లేదు, మళ్ళీ చెప్పండి", "ఒక్క నిమిషం", "తర్వాత మాట్లాడతాను"),
    "kn": ("ಹೇಳಿ", "ಕೇಳಿಸ್ತಿಲ್ಲ, ಮತ್ತೆ ಹೇಳಿ", "ಒಂದು ನಿಮಿಷ", "ಆಮೇಲೆ ಮಾತಾಡ್ತೀನಿ"),
    "ml": ("പറയൂ", "കേൾക്കുന്നില്ല, വീണ്ടും പറയൂ", "ഒരു മിനിറ്റ്", "പിന്നെ സംസാരിക്കാം"),
    "mr": ("हो बोला", "ऐकू येत नाही, पुन्हा सांगा", "एक मिनिट थांबा", "नंतर बोलू"),
    "gu": ("હા બોલો", "સંભળાતું નથી, ફરી બોલો", "એક મિનિટ", "પછી વાત કરીએ"),
    "bn": ("হ্যাঁ বলুন", "শুনতে পাচ্ছি না, আবার বলুন", "এক মিনিট", "পরে কথা বলব"),
    "pa": ("ਹਾਂ ਦੱਸੋ", "ਆਵਾਜ਼ ਨਹੀਂ ਆ ਰਹੀ, ਫਿਰ ਦੱਸੋ", "ਇੱਕ ਮਿੰਟ", "ਬਾਅਦ ਵਿੱਚ ਗੱਲ ਕਰਦੇ ਹਾਂ"),
    "or": ("ହଁ କୁହନ୍ତୁ", "ଶୁଣାଯାଉ ନାହିଁ, ପୁଣି କୁହନ୍ତୁ", "ଗୋଟିଏ ମିନିଟ", "ପରେ କଥା ହେବା"),
    "as": ("হয় কওক", "শুনা নাই, আকৌ কওক", "এক মিনিট", "পিছত কথা পাতিম"),
    "ur": ("جی بولیں", "آواز نہیں آ رہی، پھر سے کہیں", "ایک منٹ", "بعد میں بات کرتے ہیں"),
}


@pytest.mark.parametrize("language", supported())
def test_what_people_say_when_they_pick_up(chat, sf, fake, tenant_key, language):
    go_on, again, moment, later = PICKED_UP[language]
    phone = chat(language=language)
    phone.dial()
    for asks in (go_on, again):  # nothing is counted against them: a bad line is not their fault
        for _ in range(2):
            assert phone.say(asks) == "listen"
            assert templates_sent(sf, phone.cid)[-1] in ("ask_both", "when"), asks  # the open question, not in the same words twice
    assert phone.say(moment) == "listen"
    assert phone.said[0].startswith(spoken.reply([("no_problem", {})], language, datetime(2027, 1, 8, tzinfo=IST))), phone.said
    assert phone.say(later) == "end"
    assert " ".join(phone.said) == spoken.line("later", language)
    assert conv(sf, phone.cid).state in ("opened", "collecting") and fake.bookings(tenant_key) == []


@pytest.mark.parametrize("words", ["yes, tell me", "haan boliye", "can you repeat that", "sorry?"])
def test_asking_to_hear_a_proposal_again_books_nothing(chat, sf, fake, tenant_key, words):
    phone = chat()
    phone.dial()
    phone.say("tomorrow evening")
    assert phone.say(words) == "listen"
    assert templates_sent(sf, phone.cid)[-1] == "reconfirm" and fake.bookings(tenant_key) == []
    phone.say("yes")
    assert len(fake.bookings(tenant_key)) == 1
    phone.say("say that again")
    assert templates_sent(sf, phone.cid)[-1] == "already_booked" and len(fake.bookings(tenant_key)) == 1
    assert phone.say("ok bye") == "end"


@pytest.mark.parametrize(
    ("words", "not_ended_by"),
    [
        ("leave the phone with security, bye", "a delivery note"),
        ("tomorrow evening, bye", "a day"),
        ("tell me the price", "a question"),
        ("bring it one minute from the temple", "a place"),
    ],
)
def test_a_goodbye_beside_something_else_ends_no_call(chat, words, not_ended_by):
    phone = chat()
    phone.dial()
    assert phone.say(words) == "listen", not_ended_by


def _fields(text: str) -> list[str]:
    import re

    return re.findall(r"\{\w+\}", text)


@pytest.mark.parametrize(
    ("written", "said"),
    [
        ("Pay ₹1,499 ✅ at https://x.test/a", "Pay 1,499 rupees at"),
        ("Fri, 25 Dec (tomorrow)", "Friday, 25 December, tomorrow"),
        ("Sun Pharma, 3 May", "Sun Pharma, 3 May"),
        ("*Mon*day", "Monday"),
    ],
)
def test_signs_and_short_forms_are_not_read_out(written, said):
    assert spoken.plain(written) == said


def test_events_of_a_call_hold_no_words(chat, sf):
    phone = chat()
    phone.dial()
    phone.say("tomorrow evening")
    phone.note("end")
    with sf() as session:
        events = session.execute(select(Event.kind, Event.detail).where(Event.kind.like("call.%")).order_by(Event.id)).all()
    assert [kind for kind, _ in events] == ["call.answered", "call.ended"]
    assert "evening" not in json.dumps([detail for _, detail in events])


def test_a_test_account_has_a_smaller_share_of_the_paid_speech(sf, engine, clock, fake, tenant_key):
    """Also one that was opened with a TMS key, which has no browser of its own."""
    cid, _ = engine.start_conversation(tenant_key, seed_ndr(fake, tenant_key)["awb"], channel="demo")
    with sf.begin() as session:
        conv = session.get(Conversation, cid)
        assert engine.calls.speech_left(session, conv)
        for n in range(VOICED_FOR_A_DEMO):
            session.add(Call(id=f"call_{n}", tenant_id=conv.tenant_id, conversation_id=cid, by="customer", status="ended",
                             voiced=True, rang_at=clock.now(), said_id=0, turns=1, silent=0, closing=False))
        session.flush()
        assert not engine.calls.speech_left(session, conv)
        conv.channel = "chat"  # a real customer is not cut short by it
        assert engine.calls.speech_left(session, conv)


# -- the customer asks for a call ------------------------------------------------------------
ASKS_FOR_A_CALL = [
    ("en", "Call"), ("en", "call me"), ("en", "please call me now"), ("en", "i want a call"), ("en", "can you call me"), ("en", "voice call please"),
    ("hinglish", "mujhe call karo"), ("hi", "मुझे कॉल करो"), ("hi", "फोन कीजिए"), ("ta", "கால் பண்ணுங்க"), ("te", "Call"), ("te", "కాల్ చేయండి"),
    ("te", "naaku call cheyandi"), ("kn", "ಕಾಲ್ ಮಾಡಿ"), ("ml", "എന്നെ വിളിക്കൂ"), ("mr", "मला कॉल करा"), ("gu", "મને કૉલ કરો"), ("bn", "আমাকে কল করুন"),
    ("pa", "ਮੈਨੂੰ ਕਾਲ ਕਰੋ"), ("or", "ମୋତେ କଲ କରନ୍ତୁ"), ("as", "মোক কল কৰক"), ("ur", "مجھے کال کریں"),
]
ANOTHER_WISH = [
    "don't call me", "call me later", "baad mein call karna", "call before coming", "ask the delivery boy to call me", "nobody called me", "i am on a call", "call me tomorrow",
    "call me at 6 pm", "i want to talk to a person", "ask your manager to call me", "customer care number", "delivery boy number to call",
]


@pytest.mark.parametrize(("language", "text"), ASKS_FOR_A_CALL)
def test_a_customer_who_asks_for_a_call_is_rung_at_once(chat, engine, sf, language, text):
    phone = chat(language=language)
    [reply] = engine.handle_customer_message(phone.cid, text, channel="chat")
    with sf() as session:
        said = session.scalars(select(Message.template).where(Message.conversation_id == phone.cid).order_by(Message.id.desc()).limit(1)).one()
    assert said == "calling" and reply
    assert the_calls(sf, phone.cid) == [("asked", "ringing", None)]
    assert conv(sf, phone.cid).state != "escalated"
    assert phone.answer() == "listen"


@pytest.mark.parametrize("text", ANOTHER_WISH)
def test_other_words_about_calls_ring_nobody(chat, engine, sf, text):
    phone = chat()
    engine.handle_customer_message(phone.cid, text, channel="chat")
    assert the_calls(sf, phone.cid) == []


def test_a_call_that_was_asked_for_books_like_any_other(chat, engine, fake, tenant_key, sf):
    phone = chat()
    engine.handle_customer_message(phone.cid, "call", channel="chat")
    phone.answer()
    assert "We could not deliver your order." not in phone.said  # they know: they asked
    phone.say("tomorrow evening")
    phone.say("yes")
    assert len(fake.bookings(tenant_key)) == 1 and conv(sf, phone.cid).state == "resolved"


def test_who_waits_for_a_person_can_still_have_a_call_and_keeps_the_place(chat, engine, sf):
    phone = chat()
    engine.handle_customer_message(phone.cid, "I want to talk to a person", channel="chat")
    engine.handle_customer_message(phone.cid, "Call", channel="chat")
    assert conv(sf, phone.cid).state == "escalated"  # until they answer, the team has the case
    assert phone.answer() == "listen"
    phone.note("end")
    now = conv(sf, phone.cid)
    assert (now.state, now.escalation_reason) == ("escalated", "requested_agent")


def test_a_call_that_was_asked_for_and_reached_no_device_goes_to_the_team(chat, engine, sf, clock):
    phone = chat()
    engine.handle_customer_message(phone.cid, "call me", channel="chat")
    clock.advance(seconds=46)
    engine.maintain()
    assert (conv(sf, phone.cid).state, conv(sf, phone.cid).escalation_reason) == ("escalated", "requested_agent")
    assert templates_sent(sf, phone.cid)[-1] == "handoff"


def test_asking_again_and_again_has_a_limit(chat, engine, sf):
    phone = chat()
    for _ in range(8):
        engine.handle_customer_message(phone.cid, "call me", channel="chat")
    assert len(the_calls(sf, phone.cid)) == ASKED_A_DAY
    assert conv(sf, phone.cid).escalation_reason == "requested_agent"


def test_relay_does_not_ring_while_an_operator_has_the_chat(chat, engine, client, ops_headers, sf):
    phone = chat()
    engine.set_takeover(phone.cid, "Asha", True)
    assert engine.handle_customer_message(phone.cid, "Call me", channel="chat") == []
    assert the_calls(sf, phone.cid) == []
    case = client.get(f"/api/ops/conversations/{phone.cid}", headers=ops_headers).json()
    assert (case["asks_for_call"], case["can_call"]) == (True, True)
    engine.calls.ring(phone.cid, "Asha")
    case = client.get(f"/api/ops/conversations/{phone.cid}", headers=ops_headers).json()
    assert (case["asks_for_call"], case["human_takeover"]) == (False, True)  # hers until the customer answers
    assert phone.answer() == "listen"
    assert conv(sf, phone.cid).human_takeover is False


def test_an_evaluator_who_writes_call_me_gets_the_team(client, fake, tenant_key, sf):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    assert say(client, cid, "call me") == ["I've passed this to our delivery team. They will reply to you here."]
    assert the_calls(sf, cid) == []


@pytest.mark.parametrize("asked", ["I want to talk to a person", "your delivery boy was rude"])
def test_the_desk_can_ring_someone_who_asked_for_a_person(chat, engine, client, ops_headers, sf, clock, asked):
    phone = chat()
    engine.handle_customer_message(phone.cid, asked, channel="chat")
    reason = conv(sf, phone.cid).escalation_reason
    case = client.get(f"/api/ops/conversations/{phone.cid}", headers=ops_headers).json()
    assert case["can_call"] is True
    engine.calls.ring(phone.cid, "Asha")
    phone.ring()
    phone.note("received")
    clock.advance(seconds=46)
    engine.maintain()
    assert (conv(sf, phone.cid).state, conv(sf, phone.cid).escalation_reason) == ("escalated", reason)
    engine.calls.ring(phone.cid, "Asha")
    phone.answer()
    phone.note("end")
    assert (conv(sf, phone.cid).state, conv(sf, phone.cid).escalation_reason) == ("escalated", reason)
