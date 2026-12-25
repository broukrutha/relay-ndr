"""The desk shows what a message says in English below every message in another language."""

from __future__ import annotations

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from relay.api.app import create_app
from relay.db.models import Message, UsageRecord
from relay.ops import interpreter
from tests.support.factories import ADDRESS_LINE, CUSTOMER_NAME, practice_chat, seed_ndr
from tests.support.models import Models


@pytest.fixture
def practice(settings, sf, clock, transport):
    return TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport))


@pytest.fixture
def models(practice):
    engine = practice.app.state.engine
    engine.settings = replace(engine.settings, model_mode="ai", groq_api_key="synthetic", sarvam_api_key="synthetic")
    engine.model_transport = Models()
    return engine.model_transport


def case_of(client, cid, desk):
    return client.get(f"/api/preview/conversations/{cid}", headers=desk).json()


def in_english(client, cid, desk):
    answer = client.post(f"/api/preview/conversations/{cid}/english", headers=desk, json={})
    assert answer.status_code == 200, answer.text
    return answer.json()["case"]["messages"]


def test_what_relay_wrote_has_its_english_from_the_same_template(practice):
    cid, desk, _, send = practice_chat(practice, "CUSTOMER_NOT_REACHABLE", "te")
    send("నాకు ఒక మనిషితో మాట్లాడాలి")
    said = [m for m in case_of(practice, cid, desk)["messages"] if m["actor"] == "bot"]
    assert all(m["english"] for m in said)
    assert "delivery team" in said[-1]["english"] and "డెలివరీ" in said[-1]["text"]


@pytest.mark.parametrize("language", ["en", "hinglish"])
def test_what_operators_read_anyway_gets_no_second_line(practice, models, language):
    cid, desk, _, send = practice_chat(practice, "CUSTOMER_NOT_REACHABLE", language)
    send("tomorrow evening")
    models.calls.clear()
    assert not any(m["english"] for m in in_english(practice, cid, desk))
    assert not models.calls


def test_a_customers_message_is_put_into_english_once(practice, models, sf):
    cid, desk, _, send = practice_chat(practice, "CUSTOMER_NOT_REACHABLE", "te")
    send("రేపు సాయంత్రం రండి")
    models.calls.clear()
    models.queue["sarvam"].append({"english": ["Come tomorrow evening."]})
    mine = [m for m in in_english(practice, cid, desk) if m["actor"] == "customer"]
    assert mine[-1]["english"] == "Come tomorrow evening."
    assert models.asked == ["sarvam"]
    in_english(practice, cid, desk)
    assert models.asked == ["sarvam"], "it is kept, not asked for again"
    with sf() as session:
        used = session.scalars(select(UsageRecord).where(UsageRecord.operation == "english", UsageRecord.unit == "tokens")).all()
    assert [(u.conversation_id, u.units > 0, u.cost_inr > 0) for u in used] == [(cid, True, True)]


def test_names_numbers_and_addresses_never_leave(practice, models):
    cid, desk, _, send = practice_chat(practice, "CUSTOMER_NOT_REACHABLE", "te")
    send("5 గంటలకు రండి, రవితేజ ఇంట్లో ఉంటాడు")
    send("నా చిరునామా ఇల్లు 12-3-45, గాంధీ నగర్")
    models.calls.clear()
    models.queue["sarvam"].append({"english": ["Come at [1], [2] will be home."]})
    first, second = [m["english"] for m in in_english(practice, cid, desk) if m["actor"] == "customer"]
    sent = " ".join(str(body) for _, body in models.calls)
    assert "రవితేజ" not in sent and "గాంధీ" not in sent and "12-3-45" not in sent
    assert first == "Come at 5, రవితేజ will be home."
    assert second == "", "it introduces an address, so it stays as it is"


@pytest.mark.parametrize("said", [
    {"english": ["Come at 5."]},  # the hidden word is gone
    {"english": ["Come at [1] or [2]."]},
    {"english": ["See https://example.com for [1]"]},
    {"english": [""]},
])
def test_a_translation_that_changed_what_was_hidden_is_not_shown(practice, models, said):
    cid, desk, _, send = practice_chat(practice, "CUSTOMER_NOT_REACHABLE", "te")
    send("5 గంటలకు రండి")
    models.queue["sarvam"].append(said)
    assert [m["english"] for m in in_english(practice, cid, desk) if m["actor"] == "customer"] == [""]


def test_the_other_model_stands_in_and_a_failure_is_tried_again_later(practice, models):
    cid, desk, _, send = practice_chat(practice, "CUSTOMER_NOT_REACHABLE", "te")
    send("రేపు సాయంత్రం రండి")
    models.calls.clear()
    models.queue["sarvam"].append(503)
    models.queue["groq"].append(503)
    assert [m["english"] for m in in_english(practice, cid, desk) if m["actor"] == "customer"] == [None]
    models.queue["sarvam"].append({"english": []})  # one text is missing
    models.queue["groq"].append({"english": ["Come tomorrow evening."]})
    assert [m["english"] for m in in_english(practice, cid, desk) if m["actor"] == "customer"] == ["Come tomorrow evening."]


def test_only_the_desk_that_has_the_case_can_ask(practice, models):
    cid, _, _, send = practice_chat(practice, "CUSTOMER_NOT_REACHABLE", "te")
    send("రేపు సాయంత్రం రండి")
    other = {"Authorization": "Bearer demo_" + "c" * 32}
    assert practice.post(f"/api/preview/conversations/{cid}/english", headers=other, json={}).status_code == 404


@pytest.mark.parametrize("text", [
    "కొరియర్ వాడు చాలా కోపంగా మాట్లాడాడు, నేను ఇంట్లోనే ఉన్నాను",
    "நான் ஊருக்கு போயிருக்கேன், பக்கத்து வீட்டில் கொடுக்க முடியுமா?",
    "मेरी बेटी का जन्मदिन है, क्या पार्सल जल्दी आ सकता है?",
    "डिलीवरी वाले ने बदतमीज़ी की और झूठ बोला",
    "আমি অফিসে ছিলাম, কেউ ফোন করেনি",
    "ಕೊರಿಯರ್ ಅವರು ಕೋಪದಿಂದ ಮಾತನಾಡಿದರು",
    "delivery vadu kopanga matladadu, nenu intlo unnanu",
    "delivery wale ne bahut gusse se baat ki",
])
def test_everyday_words_reach_the_model_whole(text):
    seen, hidden = interpreter.veil(text)
    assert hidden == [], seen


@pytest.mark.parametrize("name", [
    "రవితేజ", "అన్నపూర్ణ", "వెంకటేశ్వర్లు", "சுப்பிரமணியன்", "அண்ணாமலை", "दुर्गेश", "नवीन", "रागिनी", "ಮಂಜುನಾಥ್", "മഞ്ജു", "অন্নপূর্ণা", "ਗੁਰਪ੍ਰੀਤ", "Annapurna", "Thangaraj", "Pattabhi", "Vachaspati",
])
def test_a_name_beside_everyday_words_is_hidden(name):
    seen, hidden = interpreter.veil(f"{name} call me tomorrow please")
    assert hidden == [name] and name not in seen


@pytest.mark.parametrize("text", ["", "?", "mail me at a@b.in", "my name is Karan", ADDRESS_LINE, "x " * 80])
def test_what_stays_here(text):
    assert interpreter.veil(text, [CUSTOMER_NAME]) is None


@pytest.mark.parametrize("language", ["te", "mr", "ta", "ur"])
@pytest.mark.parametrize(
    ("reason", "remark"),
    [("ADDRESS_ISSUE", "address problem"), ("ADDRESS_ISSUE", "house number missing"), ("COD_NOT_READY", "no cash"), ("CUSTOMER_REFUSED", "refused at the door")],
)
def test_the_english_of_the_first_message_is_english_throughout(engine, fake, tenant_key, sf, language, reason, remark):
    """The courier's reason stands inside that message, and stayed in the customer's language."""
    item = seed_ndr(fake, tenant_key, language=language, reason=reason, remark=remark)
    cid, _ = engine.start_conversation(tenant_key, item["awb"], channel="chat")
    with sf() as session:
        first = session.scalars(select(Message).where(Message.conversation_id == cid)).first()
        assert first.english.isascii(), first.english
        assert not first.text.isascii()
