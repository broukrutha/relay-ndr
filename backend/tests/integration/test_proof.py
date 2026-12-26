"""How a booking came about, one press on the desk: what was said, agreed and sent, what the TMS has now, and where two of these differ."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from relay.api.app import create_app
from relay.conversation import languages
from relay.db.models import Action
from relay.simulators.faketms.transport import Fault, FaultRule
from relay.writeback import runner
from tests.support.factories import practice_chat


@pytest.fixture
def practice(settings, sf, clock, transport):
    app = create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport)
    return TestClient(app)


class Case:
    def __init__(self, client, clock, sf, fake, language="en"):
        self.client, self.clock, self.sf, self.fake = client, clock, sf, fake
        self.cid, self.desk, self.read, self._send = practice_chat(client, "CUSTOMER_NOT_REACHABLE", language)
        self.url = f"/api/preview/conversations/{self.cid}"

    def say(self, *texts):
        for text in texts:
            self.clock.advance(seconds=20)
            self._send(text)
        self.clock.advance(seconds=20)

    @property
    def action(self):
        with self.sf() as session:
            return session.scalars(select(Action).where(Action.conversation_id == self.cid)).one()

    def shipment(self):
        awb = self.action.awb
        return next(t.shipments[awb] for t in self.fake._tenants.values() if awb in t.shipments)

    def proof(self, **headers):
        return self.client.get(f"{self.url}/proof/{self.action.id}", headers=headers or self.desk)

    def steps(self):
        answer = self.proof()
        assert answer.status_code == 200, answer.text
        return answer.json(), {step["step"]: step for step in answer.json()["steps"]}


@pytest.fixture
def case(practice, clock, sf, fake):
    return Case(practice, clock, sf, fake)


def test_from_the_customers_words_to_the_tms(case):
    case.say("tomorrow morning", "no, monday evening", "yes")
    proof, steps = case.steps()
    booked = case.action.payload
    assert [s["step"] for s in proof["steps"]] == ["asked", "read_back", "agreed", "sent", "tms"]
    assert steps["asked"]["text"] == "tomorrow morning\nno, monday evening", "the correction last"
    assert "evening" in steps["read_back"]["text"] and steps["read_back"]["day"] == booked["date"]
    assert steps["agreed"]["text"] == "yes"
    assert (steps["sent"]["day"], steps["sent"]["slot"], steps["sent"]["times"]) == (booked["date"], "evening", 1)
    assert steps["sent"]["reference"] == booked["note"].rpartition(" ")[2]
    assert (steps["tms"]["day"], steps["tms"]["slot"]) == (booked["date"], "evening")
    assert proof["verdict"] == "matches" and "still has" in proof["says"]


def test_the_day_and_the_time_said_in_two_messages(case):
    case.say("tomorrow", "in the evening", "yes")
    _, steps = case.steps()
    assert steps["asked"]["text"] == "tomorrow\nin the evening"


def test_a_correction_of_the_time_keeps_the_day_said_before(case):
    case.say("monday", "evening", "no, morning", "yes")
    proof, steps = case.steps()
    assert steps["asked"]["text"] == "monday\nevening\nno, morning"
    assert steps["read_back"]["slot"] == "morning" and proof["verdict"] == "matches"


def test_a_question_before_the_yes_is_not_the_yes(case):
    case.say("tomorrow evening", "how much do I have to pay?", "yes")
    _, steps = case.steps()
    assert steps["agreed"]["text"] == "yes" and steps["asked"]["text"] == "tomorrow evening"


def test_changed_in_the_tms_by_somebody_else(case):
    case.say("tomorrow evening", "yes")
    case.clock.advance(minutes=40)
    shipment, day = case.shipment(), case.action.payload["date"]
    shipment["next_attempt"] = {"date": day, "slot": "morning"}
    shipment["timeline"].append({"at": case.clock.now().isoformat(), "event": "REATTEMPT_SCHEDULED", "detail": f"{day} morning: Hub 14"})
    proof, steps = case.steps()
    assert proof["verdict"] == "changed_in_tms" and (steps["tms"]["slot"], steps["sent"]["slot"]) == ("morning", "evening")
    assert "not by Relay" in proof["says"] and "Hub 14" not in proof["report"], "somebody else's note stays in the TMS"


def test_changed_without_a_trace(case):
    case.say("tomorrow evening", "yes")
    case.shipment()["next_attempt"] = {"date": case.action.payload["date"], "slot": "morning"}
    assert case.proof().json()["verdict"] == "changed_in_tms"


def test_relay_sent_something_else_than_agreed(case, sf):
    """Cannot happen by the code of today. The proof must still find it, or it proves nothing."""
    case.say("tomorrow evening", "yes")
    with sf.begin() as session:
        action = session.get(Action, case.action.id)
        action.payload = {**action.payload, "slot": "morning"}
    proof = case.proof().json()
    assert proof["verdict"] == "relay_sent_other" and "fault in Relay" in proof["says"]


def test_the_parcel_has_arrived_since(case):
    case.say("tomorrow evening", "yes")
    case.shipment()["status"] = "DELIVERED"
    proof = case.proof().json()
    assert proof["verdict"] == "over" and "delivered" in proof["says"].lower()


@pytest.mark.parametrize("status, said", [("DELIVERY_FAILED", "delivery failed"), ("OUT_FOR_DELIVERY", "out for delivery"), ("", "nothing about it")])
def test_the_courier_has_come_since(case, status, said):
    """Nobody changed the booking: it was used, and no next attempt is planned."""
    case.say("tomorrow evening", "yes")
    case.shipment().update(status=status, next_attempt=None)
    proof, steps = case.steps()
    assert proof["verdict"] == "over" and proof["says"].endswith(f"the TMS says {said}.") and steps["tms"]["day"] is None


def test_the_tms_does_not_answer(case, transport):
    case.say("tomorrow evening", "yes")
    transport.add(FaultRule("GET", case.action.awb, Fault.ERROR_500_BEFORE, times=50))
    proof, steps = case.steps()
    assert proof["verdict"] == "unknown" and steps["tms"]["slot"] is None and steps["sent"]["slot"] == "evening"


def test_entered_by_an_operator(case, practice):
    practice.post(case.url + "/takeover", headers=case.desk, json={"agent": "Priya"})
    case.clock.advance(seconds=20)
    days = practice.get(case.url, headers=case.desk).json()["desk"]["dates"]
    made = practice.post(case.url + "/resolve", headers=case.desk, json={"action": "reattempt", "customer_agreed": True, "date": days[0]["date"], "slot": "evening", "agent": "Priya"})
    assert made.status_code == 200, made.text
    proof, steps = case.steps()
    assert [s["step"] for s in proof["steps"]] == ["entered", "sent", "tms"]
    assert steps["entered"]["by"] == "Priya" and proof["verdict"] == "matches"


def test_the_report_holds_nothing_the_customer_wrote(case):
    case.say("tomorrow evening", "yes")
    proof = case.proof().json()
    assert case.action.awb in proof["report"] and "RL-" in proof["report"] and "evening" in proof["report"]
    assert "tomorrow evening" not in proof["report"]


def test_only_on_the_own_desk(case):
    case.say("tomorrow evening", "yes")
    assert case.proof(Authorization="Bearer demo_" + "b" * 32).status_code == 404


def test_a_telugu_case_has_its_english(practice, clock, sf, fake):
    case = Case(practice, clock, sf, fake, "te")
    case.say("రేపు సాయంత్రం", "అవును")
    _, steps = case.steps()
    assert "సాయంత్రం" in steps["read_back"]["text"] and "evening" in steps["read_back"]["english"]


@pytest.mark.parametrize("language", languages.supported())
def test_every_language_by_tapping(practice, clock, sf, fake, language):
    case = Case(practice, clock, sf, fake, language)
    taps = []
    for pick in (-1, -1, 0):  # the last day, the last time, yes
        taps.append(case.read()["choices"][pick]["text"])
        case.say(taps[-1])
    proof, steps = case.steps()
    assert proof["verdict"] == "matches" and [s["step"] for s in proof["steps"]] == ["asked", "read_back", "agreed", "sent", "tms"]
    assert steps["asked"]["text"] == "\n".join(taps[:2]) and steps["agreed"]["text"] == taps[2]


def test_chosen_on_the_order_page(case, practice):
    awb = practice.get("/api/preview/orders", headers=case.desk).json()["orders"][0]["awb"]
    day = practice.get(case.url, headers=case.desk).json()["desk"]["dates"][-1]["date"]
    case.clock.advance(seconds=20)
    made = practice.post(f"/api/preview/orders/{awb}/changes", headers=case.desk, json={"change": "reattempt", "date": day, "slot": "evening"})
    assert made.status_code == 200, made.text
    proof, steps = case.steps()
    assert [s["step"] for s in proof["steps"]] == ["chosen", "sent", "tms"] and proof["verdict"] == "matches"
    assert "order page" in proof["report"] and steps["chosen"]["day"] == day


def test_a_booking_whose_answer_was_lost(case, transport):
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_500))
    case.say("tomorrow evening", "yes")
    proof, steps = case.steps()
    assert proof["verdict"] == "matches" and steps["tms"]["slot"] == "evening"


def test_not_confirmed_by_the_tms_yet(case, transport, monkeypatch):
    monkeypatch.setattr(runner, "REFUSED_FOR_GOOD", 99)  # a demo order would go on in the test TMS, a real one never does
    transport.add(FaultRule("POST", "/reattempt", Fault.ERROR_500_BEFORE, times=50))
    case.say("tomorrow evening", "yes")
    proof, steps = case.steps()
    assert proof["verdict"] == "open" and steps["tms"]["day"] is None and steps["agreed"]["text"] == "yes"


def test_what_is_written_after_the_booking_changes_nothing(case):
    case.say("tomorrow evening", "yes", "actually, make it morning", "yes")
    proof, steps = case.steps()
    assert steps["agreed"]["text"] == "yes" and steps["asked"]["text"] == "tomorrow evening" and proof["verdict"] == "matches"
