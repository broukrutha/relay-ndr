from fastapi.testclient import TestClient

from relay.api.app import create_app


def test_public_desk_isolation(settings, sf, clock):
    client = TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True))
    a = {"authorization": "Bearer demo_" + "a" * 32}
    b = {"authorization": "Bearer demo_" + "b" * 32}
    base = "/api/preview"
    assert "const preview = true" in client.get("/").text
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
        assert client.post(chat, headers=a, json={"text": text}).status_code == 200
    assert client.get(base + "/metrics", headers=a).json()["resolved"] == 1
    assert client.get(base + "/conversations/" + cid, headers=a).status_code == 200
