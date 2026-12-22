from fastapi.testclient import TestClient

from relay.api.app import create_app


def test_public_desk_isolation(settings, sf, clock):
    client = TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True))
    a = {"authorization": "Bearer demo_" + "a" * 32}
    b = {"authorization": "Bearer demo_" + "b" * 32}
    base = "/api/preview"
    assert 'data-practice="true"' in client.get("/desk").text
    assert client.get(base + "/metrics").status_code == 401
    result = client.post(
        base + "/demo", headers=a, json={"reason": "CUSTOMER_NOT_REACHABLE", "language": "en"}
    )
    cid = result.json()["conversation_id"]
    assert client.get(base + "/metrics", headers=b).json()["total"] == 0
    assert client.get(base + "/conversations", headers=b).json()["items"] == []
    assert client.get(base + "/conversations/" + cid, headers=b).status_code == 404
    assert (
        client.post("/api/eval/conversations/" + cid + "/messages", json={"text": "STOP"}).status_code == 404
    )
    chat = base + "/chat/" + cid
    assert client.post(chat, headers=b, json={"text": "STOP"}).status_code == 404
    for text in ("tomorrow evening", "yes"):
        assert client.post(chat, headers=a, json={"text": text, "dictated": True}).status_code == 200
    assert client.get(chat, headers=a).json()["messages"][-2]["channel"] == "voice"
    assert client.get("/assets/speech.js").status_code == 200
    assert client.get(base + "/metrics", headers=a).json()["resolved"] == 1
    assert client.get(base + "/conversations/" + cid, headers=a).status_code == 200


def test_dictated_stop(settings, sf, clock):
    client = TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True))
    headers = {"authorization": "Bearer demo_" + "c" * 32}
    data = {"reason": "ADDRESS_ISSUE", "language": "ta"}
    cid = client.post("/api/preview/demo", headers=headers, json=data).json()["conversation_id"]
    path = "/api/preview/chat/" + cid
    d = client.post(path, headers=headers, json={"text": "STOP", "dictated": True}).json()
    assert d["opted_out"]
    assert any(m["actor"] == "customer" and m["channel"] == "voice" for m in d["messages"])
