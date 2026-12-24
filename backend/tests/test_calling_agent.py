from dataclasses import replace

import httpx
import pytest
from sqlalchemy import select

from relay.api.routes.pages import language_list
from relay.core.capability import chat_key
from relay.db.models import Message
from tests.support.factories import seed_ndr


def test_private_voice_note_is_review_only(client, engine, fake, tenant_key, sf, monkeypatch):
    item = seed_ndr(fake, tenant_key)
    cid, _ = engine.start_conversation(tenant_key, item["awb"], channel="chat")
    endpoint = f"/api/chat/{cid}/transcribe?language=hi-IN"
    headers = {"Authorization": "Bearer " + chat_key(engine.vault, cid), "Content-Type": "audio/webm"}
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


def _direct(engine, monkeypatch):
    """Direct Sarvam speech with the offline fake (not Sarvam) as transport."""
    from dataclasses import replace

    from relay.api.routes import calling_agent
    from relay.integrations.sarvam.client import SarvamClient
    from relay.simulators.fakesarvam import FakeSarvam

    fake = FakeSarvam()
    monkeypatch.setattr(engine, "settings", replace(engine.settings, sarvam_api_key="test-key"))
    monkeypatch.setenv("RELAY_SARVAM_SPEECH", "true")
    monkeypatch.setattr(
        calling_agent, "sarvam", lambda e, on_usage=None: SarvamClient("test-key", transport=fake.transport(), on_usage=on_usage)
    )
    monkeypatch.setattr(calling_agent, "CACHE", calling_agent._AudioCache())
    monkeypatch.setattr(calling_agent, "SPEAK_MIN_INTERVAL_S", 600.0)  # no timing flakes
    return fake


def test_direct_sarvam_transcribes_with_language_detection(client, engine, fake, tenant_key, monkeypatch):
    item = seed_ndr(fake, tenant_key)
    cid, _ = engine.start_conversation(tenant_key, item["awb"], channel="chat")
    headers = {"Authorization": "Bearer " + chat_key(engine.vault, cid), "Content-Type": "audio/ogg"}
    sarvam = _direct(engine, monkeypatch)
    sarvam.add_transcript(b"ogg-audio", "நாளை மாலை", "ta-IN")
    assert client.get(f"/api/chat/{cid}", headers=headers).json()["calling_agent"] is True
    res = client.post(f"/api/chat/{cid}/transcribe", headers=headers, content=b"ogg-audio")
    assert res.status_code == 200 and res.json() == {"text": "நாளை மாலை"}
    # Only audio left Relay: no AWB, no conversation id, auto-detected language.
    assert item["awb"] not in sarvam.sent_text() and cid not in sarvam.sent_text()
    # Unknown audio gives an empty transcript, which is refused rather than sent.
    assert client.post(f"/api/chat/{cid}/transcribe", headers=headers, content=b"noise").status_code == 503
    assert client.post(
        f"/api/chat/{cid}/transcribe", headers={**headers, "Content-Type": "video/mp4"}, content=b"x"
    ).status_code == 415
    sarvam.fail_with = 503
    assert client.post(f"/api/chat/{cid}/transcribe", headers=headers, content=b"ogg-audio").status_code == 503


def test_speak_reads_the_latest_reply_from_the_database(client, engine, fake, tenant_key, monkeypatch):
    item = seed_ndr(fake, tenant_key)
    cid, _ = engine.start_conversation(tenant_key, item["awb"], channel="chat")
    auth = {"Authorization": "Bearer " + chat_key(engine.vault, cid)}
    assert client.post(f"/api/chat/{cid}/speak", headers=auth).status_code == 404  # off by default
    sarvam = _direct(engine, monkeypatch)
    assert client.get(f"/api/chat/{cid}", headers=auth).json()["server_voice"] is True
    assert client.post(f"/api/chat/{cid}/speak").status_code in (401, 403)
    res = client.post(f"/api/chat/{cid}/speak", headers=auth, json={"text": "ignored"})
    assert res.status_code == 200 and res.headers["content-type"] == "audio/wav"
    assert res.content.startswith(b"FAKEWAV:") and b"ignored" not in res.content
    calls = len(sarvam.calls)
    assert client.post(f"/api/chat/{cid}/speak", headers=auth).content == res.content
    assert len(sarvam.calls) == calls  # replay served from cache, not paid twice
    engine.handle_customer_message(cid, "kal shaam", channel="chat")
    assert client.post(f"/api/chat/{cid}/speak", headers=auth).status_code == 429  # throttled
    engine.handle_customer_message(cid, "STOP", channel="chat")
    assert client.post(f"/api/chat/{cid}/speak", headers=auth).status_code == 403
    assert client.get(f"/api/chat/{cid}", headers=auth).json()["server_voice"] is False


def test_speech_text_is_cleaned_and_locale_follows_script():
    from relay.api.routes.calling_agent import spoken_locale
    from relay.conversation.spoken import plain

    assert plain("Pay ₹499 ✅ at https://x.test/a") == "Pay 499 rupees at"
    assert spoken_locale("நாளை") == "ta-IN" and spoken_locale("कल") == "hi-IN"
    assert spoken_locale("kal shaam") == "en-IN"


def test_agent_url_must_be_https(monkeypatch):
    from relay.api.routes import calling_agent

    monkeypatch.setenv("RELAY_VOICE_TOKEN", "x" * 40)
    monkeypatch.setenv("RELAY_CALLING_AGENT_ENABLED", "true")
    monkeypatch.setenv("RELAY_CALLING_AGENT_URL", "http://insecure.test/relay/transcribe")
    assert calling_agent.agent_enabled() is False
    monkeypatch.setenv("RELAY_CALLING_AGENT_URL", "https://agent.test/relay/transcribe")
    assert calling_agent.agent_enabled() is True


@pytest.mark.parametrize("value, on", [("true", True), ("True", True), ("1", True), ("yes", True), (" on ", True), ("false", False), ("", False), ("0", False)])
def test_speech_switches_accept_the_usual_spellings(engine, monkeypatch, value, on):
    from relay.api.routes import calling_agent

    monkeypatch.setattr(engine, "settings", replace(engine.settings, sarvam_api_key="test-key"))
    monkeypatch.setenv("RELAY_SARVAM_SPEECH", value)
    monkeypatch.setenv("RELAY_CALLING_AGENT_ENABLED", value)
    monkeypatch.setenv("RELAY_VOICE_TOKEN", "x" * 32)
    monkeypatch.delenv("RELAY_CALLING_AGENT_URL", raising=False)
    assert calling_agent.sarvam_enabled(engine) is on
    assert calling_agent.agent_enabled() is on


@pytest.mark.parametrize("locale", sorted({row["locale"] for row in language_list()}))
def test_a_voice_note_can_be_sent_in_every_language_the_page_offers(
    client, engine, fake, tenant_key, monkeypatch, locale
):
    item = seed_ndr(fake, tenant_key)
    cid, _ = engine.start_conversation(tenant_key, item["awb"], channel="chat")
    headers = {"Authorization": "Bearer " + chat_key(engine.vault, cid), "Content-Type": "audio/ogg"}
    sarvam = _direct(engine, monkeypatch)
    sarvam.add_transcript(b"ogg-audio", "ok", locale.replace("or-IN", "od-IN"))
    res = client.post(f"/api/chat/{cid}/transcribe?language={locale}", headers=headers, content=b"ogg-audio")
    assert res.status_code == 200, res.text


def test_a_language_without_a_server_voice_does_not_offer_one(client, engine, fake, tenant_key, monkeypatch):
    item = seed_ndr(fake, tenant_key, language="ur")
    cid, _ = engine.start_conversation(tenant_key, item["awb"], channel="chat")
    headers = {"Authorization": "Bearer " + chat_key(engine.vault, cid)}
    _direct(engine, monkeypatch)
    assert client.get(f"/api/chat/{cid}", headers=headers).json()["server_voice"] is False


@pytest.mark.parametrize("agent", [False, True])
def test_private_replies_never_reach_cloud_speech(client, engine, fake, tenant_key, monkeypatch, sf, agent):
    item = seed_ndr(fake, tenant_key, reason="ADDRESS_ISSUE", language="en")
    cid, _ = engine.start_conversation(tenant_key, item["awb"], channel="chat")
    headers = {"Authorization": "Bearer " + chat_key(engine.vault, cid)}
    sarvam = _direct(engine, monkeypatch)
    if agent:
        with sf.begin() as db:
            db.add(Message(conversation_id=cid, actor="agent", text="Near the garden", created_at=engine.clock.now()))
    else:
        engine.handle_customer_message(cid, "Flat 9, Main Road, near Test Park, 110042", channel="chat")
    url = f"/api/chat/{cid}"
    reply = client.get(url, headers=headers).json()["messages"][-1]
    assert reply["local_voice_only"] is True
    assert "garden" in reply["text"] if agent else "110042" in reply["text"]
    assert client.post(url + "/speak", headers=headers).status_code == 403
    assert not sarvam.calls
