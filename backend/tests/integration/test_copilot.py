from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from relay.api.app import create_app
from relay.api.routes.ops import Desk
from relay.db.models import Action
from relay.ops import copilot
from tests.support.factories import practice_chat, say, seed_ndr, start

URL = "/api/preview/copilot"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)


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
    ],
)
def test_local(client, ops_headers, question, topic):
    assert (
        client.post("/api/ops/copilot", json={"question": question}, headers=ops_headers).json()["topic"]
        == topic
    )


@pytest.mark.parametrize(
    "question",
    ["delivery kyun nahi hui", "is it booked", "customer kya bol raha hai", "what does the customer want",
     "what did they say", "ग्राहक क्या कह रहा है"],
)
def test_questions_about_one_case_ask_for_a_case(client, ops_headers, question):
    body = {"question": question}
    assert client.post("/api/ops/copilot", json=body, headers=ops_headers).json()["topic"] == "select"


def test_hinglish_is_read_here_and_not_sent_as_a_few_english_words(client, ops_headers, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "dummy")
    monkeypatch.setattr(copilot.httpx, "post", lambda *a, **kw: pytest.fail("sent"))
    answer = client.post("/api/ops/copilot", json={"question": "customer ka reply nahi aaya"}, headers=ops_headers).json()
    assert (answer["topic"], answer["model"]) == ("silent", None)


@pytest.mark.parametrize("q", ["", "   ", "a" * 321])
def test_bad_input(client, ops_headers, q):
    assert client.post("/api/ops/copilot", json={"question": q}, headers=ops_headers).status_code == 422


@pytest.mark.parametrize("reply", ["case", "not-a-report", "<script>", None])
def test_model_boundary(client, ops_headers, monkeypatch, reply):
    monkeypatch.setenv("GROQ_API_KEY", "dummy")

    def post(url, *, headers, json, timeout):
        assert json["messages"][1]["content"] == "why delivery fail"
        return httpx.Response(
            200, json={"choices": [{"message": {"content": reply}}]}, request=httpx.Request("POST", url)
        )

    monkeypatch.setattr(copilot.httpx, "post", post)
    q = {"question": "why delivery fail Ramesh 9876543210 500034 secret@example.com"}
    url = "/api/ops/copilot"
    answer = client.post(url, json=q, headers=ops_headers).json()
    assert answer["model"] == (copilot.MODEL if reply == "case" else None)
    assert answer["topic"] == "select"
    monkeypatch.setattr(
        copilot.httpx,
        "post",
        lambda *a, **kw: httpx.Response(503, request=httpx.Request("POST", "https://test")),
    )
    assert client.post(url, json=q, headers=ops_headers).json()["model"] is None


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
