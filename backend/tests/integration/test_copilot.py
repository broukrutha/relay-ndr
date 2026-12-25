from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from relay.api.app import create_app
from relay.api.routes.ops import Desk
from relay.db.models import Action
from relay.ops import copilot
from tests.support.factories import practice_chat, say, seed_ndr, start
from tests.support.models import Models

URL = "/api/preview/copilot"


@pytest.fixture
def models(engine):
    engine.settings = replace(engine.settings, model_mode="ai", groq_api_key="synthetic", sarvam_api_key="synthetic")
    engine.model_transport = Models()
    return engine.model_transport


def test_scope_and_no_writes(client, ops_headers, settings, sf, clock, transport):
    c = TestClient(
        create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport)
    )
    cid, a, _, send = practice_chat(c, "CUSTOMER_NOT_REACHABLE", "en")
    _, b, _, _ = practice_chat(c, "ADDRESS_ISSUE", "ta", browser="b" * 32)
    q = {"question": "why did this fail?", "conversation_id": cid}
    assert c.post(URL, json=q).status_code == 401
    assert c.post(URL, json=q, headers=b).status_code == 404
    assert client.post("/api/ops/copilot", json=q, headers=ops_headers).status_code == 404
    assert c.post(URL, json=q, headers=a).json()["step"] == "slot"
    assert c.post(URL, json={"question": "no replies"}, headers=a).json()["count"] == 1
    send("tomorrow morning")
    assert c.post(URL, json=q, headers=a).json()["step"] == "confirm"
    assert c.post(URL, json=q | {"question": "Book it"}, headers=a).json()["topic"] == "readonly"
    assert c.post(URL, json=q | {"question": "latest message"}, headers=a).json()["meaning"] == "timing"
    with sf() as db:
        assert db.scalar(select(func.count()).select_from(Action)) == 0
    send("STOP")
    assert c.post(URL, json=q, headers=a).json()["step"] == "stop"


@pytest.mark.parametrize(
    "question,topic",
    [
        ("कितने केस", "performance"),
        ("யாருக்கு முதலில் உதவ வேண்டும்", "priority"),
        ("kitne resolved", "performance"),
        ("how much saved", "cost"),
        ("who needs help", "priority"),
        ("no replies", "silent"),
        ("how to use demo", "guide"),
        ("which customers did not reply", "silent"),
        ("kiska reply nahi aaya", "silent"),
        ("kaun wait kar raha hai", "priority"),
        ("which chats need me", "priority"),
        ("kitna kharcha hua", "cost"),
        ("return rate", "performance"),
        ("who says nobody came?", "disputed"),
        ("any fake attempts by the courier", "disputed"),
        ("kaun bola ki koi nahi aaya", "disputed"),
        ("किसने कहा कि कोई नहीं आया?", "disputed"),
        ("யாரும் வரவில்லை என்று சொன்னவர்கள் யார்?", "disputed"),
    ],
)
def test_local(client, ops_headers, question, topic):
    assert (
        client.post("/api/ops/copilot", json={"question": question}, headers=ops_headers).json()["topic"]
        == topic
    )


# Asked in the desk's own words, with no model to help. "select" is a question about one case.
ASKED = {
    "priority": [
        "Which cases require a human?", "which ones need an agent", "who should I call first", "any escalated cases?", "what is stuck",
        "kisko insaan chahiye", "which customers are waiting", "what needs my attention", "who is waiting for a reply from us",
    ],
    "silent": [
        "Who hasn't replied?", "Who hasn\u2019t replied?", "who has not responded yet", "customers with no reply", "kisne reply nahi kiya",
        "who didn't answer", "who never replied",
    ],
    "cost": ["How much did we save?", "what are the savings", "how much money have we saved", "kitna paisa bacha"],
    "performance": [
        "Total bookings?", "total deliveries", "how many are resolved", "how are we doing", "number of returns", "kitne deliver hue",
        "how many bookings did we make",
    ],
    "select": [
        "What went wrong?", "What did the customer say?", "what happened here", "what is the reason", "what should I do next", "what did they reply",
        "what is the customer asking", "kya problem hai", "customer ne kya kaha",
    ],
}


def test_the_desks_own_questions_are_answered_without_a_model(client, ops_headers):
    wrong = []
    for topic, questions in ASKED.items():
        for question in questions:
            answer = client.post("/api/ops/copilot", json={"question": question}, headers=ops_headers).json()
            if (answer["topic"], answer["model"]) != (topic, None):
                wrong.append((question, answer["topic"], topic))
    assert wrong == []


@pytest.mark.parametrize(
    "question",
    ["delivery kyun nahi hui", "is it booked", "customer kya bol raha hai", "what does the customer want",
     "what did they say", "ग्राहक क्या कह रहा है"],
)
def test_questions_about_one_case_ask_for_a_case(client, ops_headers, question):
    body = {"question": question}
    assert client.post("/api/ops/copilot", json=body, headers=ops_headers).json()["topic"] == "select"


def test_hinglish_is_read_here_and_not_sent_as_a_few_english_words(client, ops_headers, models):
    answer = client.post("/api/ops/copilot", json={"question": "customer ka reply nahi aaya"}, headers=ops_headers).json()
    assert (answer["topic"], answer["model"]) == ("silent", None) and models.calls == []


@pytest.mark.parametrize("q", ["", "   ", "a" * 321])
def test_bad_input(client, ops_headers, q):
    assert client.post("/api/ops/copilot", json={"question": q}, headers=ops_headers).status_code == 422


@pytest.mark.parametrize("reply", ["case", "not-a-report", "<script>", None, 5])
def test_the_model_only_picks_a_report_and_sees_listed_words(client, ops_headers, models, reply):
    models.queue["groq"].append({"report": reply})
    q = {"question": "why delivery fail Ramesh 9876543210 500034 secret@example.com"}
    answer = client.post("/api/ops/copilot", json=q, headers=ops_headers).json()
    [(who, body)] = models.calls
    assert who == "groq" and body["messages"][1]["content"] == "why delivery fail"
    assert answer["model"] == ("openai/gpt-oss-120b" if reply == "case" else None) and answer["topic"] == "select"


def test_the_desk_is_answered_when_a_model_is_down(client, ops_headers, models):
    q = {"question": "why delivery fail"}
    models.queue["groq"].append(503)
    models.queue["sarvam"].append({"report": "case"})
    assert client.post("/api/ops/copilot", json=q, headers=ops_headers).json()["model"] == "sarvam-105b"
    models.queue["groq"].append(429)
    models.queue["sarvam"].append(503)
    answer = client.post("/api/ops/copilot", json=q, headers=ops_headers).json()
    assert (answer["topic"], answer["model"]) == ("select", None)


def test_budget_is_atomic(engine):
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert sum(pool.map(lambda _: copilot.reserve(Desk(engine)), range(14))) == 12


def test_staff_priority_and_totals(client, ops_headers, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    say(client, cid, "can a person help me?")

    def ask(q):
        return client.post("/api/ops/copilot", json={"question": q}, headers=ops_headers).json()

    assert ask("needs attention")["links"][0]["cid"] == cid
    assert ask("how many")["metrics"]["total"] == 1


def test_the_desk_lists_the_customers_who_contradict_the_courier(client, ops_headers, transport, tenant_key, fake):
    disputed, other = (start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])[0] for _ in range(2))
    say(client, disputed, "I was at home, nobody came")
    say(client, other, "tomorrow evening")
    answer = client.post("/api/ops/copilot", json={"question": "who says nobody came?"}, headers=ops_headers).json()
    assert answer["count"] == 1 and [link["cid"] for link in answer["links"]] == [disputed]
