import httpx
from sqlalchemy import select

from relay.api.routes.desk import chat_key
from relay.db.models import Message
from tests.support.factories import seed_ndr


def test_private_voice_note_is_review_only(client, engine, fake, tenant_key, sf, monkeypatch):
    item = seed_ndr(fake, tenant_key)
    cid, _ = engine.start_conversation(tenant_key, item["awb"], channel="chat")
    endpoint = f"/api/chat/{cid}/transcribe?language=hi-IN"
    headers = {"Authorization": "Bearer " + chat_key(engine, cid), "Content-Type": "audio/webm"}
    assert client.post(endpoint, headers=headers).status_code == 404
    monkeypatch.setenv("RELAY_VOICE_TOKEN", "x" * 40)
    monkeypatch.setenv("RELAY_CALLING_AGENT_ENABLED", "true")
    assert client.post(endpoint).status_code == 403
    assert client.post(endpoint, headers=headers, content=b"x" * 1000001).status_code == 413

    async def fake_post(self, url, *, params, content, headers):
        assert content == b"audio" and params == {"language": "hi-IN"}
        assert headers["Authorization"] == "Bearer " + "x" * 40
        assert cid not in url and item["awb"] not in url
        return httpx.Response(200, json={"text": "कल शाम"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)
    assert client.post(endpoint, headers=headers, content=b"audio").json() == {"text": "कल शाम"}
    with sf() as db:
        assert not db.scalar(select(Message).where(Message.actor == "customer"))
    engine.set_takeover(cid, "desk", True)
    assert client.post(endpoint, headers=headers, content=b"a").status_code == 403
    engine.set_takeover(cid, "desk", False)
    engine.handle_customer_message(cid, "STOP", channel="chat")
    assert client.post(endpoint, headers=headers, content=b"a").status_code == 403
