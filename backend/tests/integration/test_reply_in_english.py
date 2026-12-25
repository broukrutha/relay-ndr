"""An operator writes English and the customer reads their own language, after the operator has seen what it says."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from relay.api.app import create_app
from relay.db.models import UsageRecord
from relay.ops.interpreter import cover, in_english
from tests.support.factories import ADDRESS_LINE, CUSTOMER_NAME, practice_chat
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


@pytest.fixture
def case(practice, models):
    cid, desk, read, send = practice_chat(practice, "CUSTOMER_NOT_REACHABLE", "te")
    models.calls.clear()
    return {"cid": cid, "desk": desk, "read": read, "send": send, "url": f"/api/preview/conversations/{cid}"}


def ask(practice, case, text):
    return practice.post(case["url"] + "/translate", headers=case["desk"], json={"text": text})


def shown(models, n=-1):
    return models.calls[n][1]["messages"][1]["content"]


def test_the_operator_sees_the_translation_and_what_it_says(practice, models, case, sf):
    models.queue["sarvam"].append({"text": "మా రైడర్ [1] నిమిషాల ముందు మీకు ఫోన్ చేస్తారు."})
    models.queue["groq"].append({"english": "Our rider will phone you [1] minutes before."})
    answer = ask(practice, case, "Our rider will call you 10 minutes before.")
    assert answer.json() == {"text": "మా రైడర్ 10 నిమిషాల ముందు మీకు ఫోన్ చేస్తారు.", "back": "Our rider will phone you 10 minutes before."}
    assert shown(models, 0) == "Our rider will call you [1] minutes before."
    assert "10" not in json.dumps(models.calls[1][1]["messages"], ensure_ascii=False), "the check sees the hidden number neither"
    assert "Our rider" not in json.dumps(models.calls[1][1]["messages"]), "it reads only the translation"
    assert not [m for m in case["read"]()["messages"] if "రైడర్" in m["text"]], "nothing is sent yet"
    with sf() as session:
        used = session.scalars(select(UsageRecord).where(UsageRecord.operation == "reply", UsageRecord.unit == "tokens")).all()
    assert len(used) == 2 and all(u.cost_inr > 0 and u.conversation_id == case["cid"] for u in used)


def test_the_customer_reads_their_language_and_the_desk_keeps_the_english(practice, models, case):
    practice.post(case["url"] + "/takeover", headers=case["desk"], json={"agent": "Asha"})
    body = {"text": "మేము చూస్తున్నాం.", "english": "We are looking into it.", "agent": "Asha", "ref": "a" * 12}
    message = practice.post(case["url"] + "/reply", headers=case["desk"], json=body).json()["case"]["messages"][-1]
    assert (message["text"], message["english"]) == ("మేము చూస్తున్నాం.", "We are looking into it.")
    mine = case["read"]()["messages"][-1]
    assert mine["text"] == "మేము చూస్తున్నాం." and "looking" not in json.dumps(mine)


@pytest.mark.parametrize(
    "text, hidden",
    [
        ("Is this the phone of Mr Venkatesh Rao?", ["Venkatesh", "Rao"]),
        ("The rider's name is Sunny and his number is 9876543210.", ["Sunny", "9876543210"]),
        ("We deliver to Flat 12B, Rose Lane tomorrow.", ["12B", "Rose"]),
        (f"Hello {CUSTOMER_NAME}, we have changed the address and will come again tomorrow evening.", CUSTOMER_NAME.split()),
        ("Please ask for Joy at the shop.", ["Joy"]),
        ("the parcel is at our koramangala hub", ["koramangala"]),
    ],
)
def test_names_numbers_and_places_stay_here(text, hidden):
    seen, kept = cover(text, (CUSTOMER_NAME, ADDRESS_LINE))
    for word in hidden:
        assert word in kept and word.casefold() not in seen.casefold()


@pytest.mark.parametrize(
    "text",
    [
        "Our rider will call you ten minutes before arriving.",
        "Can you please share the floor and the name of the building?",
        "We have changed the address as you asked.",
        "I'm sorry, the van broke down today. We'll come on Monday evening.",
        "You will get a message when he is nearby.",
        "The box looked damaged, so we are replacing it.",
        "We tried twice but nobody answered the bell.",
        "Unfortunately that time is full. Would the evening suit you?",
        "Please keep the exact amount ready in cash, or pay online.",
        "Your parcel was sent to the wrong city by mistake. We are bringing it back.",
        "I have asked the courier to be polite. Sorry about that.",
        "Is there a neighbour who can take it for you?",
    ],
)
def test_ordinary_sentences_go_whole(text):
    assert cover(text) == (text, [])


@pytest.mark.parametrize("text", ["Write to help@example.com", "See https://example.com/x", "12.9352, 77.6245", "Zorvax Quenby Triloki Marathahalli"])
def test_what_may_hold_personal_details_is_not_translated(practice, models, case, text):
    answer = ask(practice, case, text)
    assert answer.status_code == 409 and "personal details" in answer.json()["detail"] and not models.calls


@pytest.mark.parametrize(
    "said",
    [
        {"text": "మేము వస్తాం."},  # lost the hidden number
        {"text": "We will come at [1]."},  # not in their language
        {"text": "हम [1] बजे आएंगे।"},  # another language
        {"text": "[1] గంటలకు వస్తాం https://x.example"},
        {"wrong": "shape"},
        503,
    ],
)
def test_a_poor_translation_is_asked_of_the_other_model(practice, models, case, said):
    models.queue["sarvam"] += [said, {"english": "We will come at [1] o'clock."}]  # and the read-back, by the one that did not write it
    models.queue["groq"].append({"text": "మేము [1] గంటలకు వస్తాం."})
    assert ask(practice, case, "We will come at 5 o'clock.").json() == {"text": "మేము 5 గంటలకు వస్తాం.", "back": "We will come at 5 o'clock."}


def test_without_a_check_the_operator_is_told(practice, models, case):
    models.queue["sarvam"] += [{"text": "మేము వస్తాం."}, 503]
    models.queue["groq"].append(503)
    assert ask(practice, case, "We will come.").json() == {"text": "మేము వస్తాం.", "back": None}


def test_no_model_no_translation(practice, case, models):
    models.queue["sarvam"].append(503)
    models.queue["groq"].append(429)
    answer = ask(practice, case, "We will come.")
    assert answer.status_code == 409 and answer.json()["detail"].startswith("No translation right now")


@pytest.mark.parametrize("text, places", [
    ("We will come.", ""), ("We will come at 5.", "[1] is a hidden number: "), ("Between 5 and 7.", "[1] is a hidden number, [2] is a hidden number: "),
    ("I am Priya, I will come at 5.", "[1] is a hidden name or word, [2] is a hidden number: "),
])
def test_a_model_hears_only_of_places_that_exist(practice, models, case, text, places):
    """Told of [1] and [2] in a sentence without them, the real model wrote them into its answer."""
    ask(practice, case, text)
    told = models.calls[0][1]["messages"][0]["content"]
    assert (places in told and "[3]" not in told and "Priya" not in told) if places else "[" not in told


@pytest.mark.parametrize("back", ["మేము వస్తాం.", "Memu repu vastam, meeru intlo untara?", "Amader team apnake sahajjo korbe.", 503])
def test_a_line_that_is_not_english_is_no_check(practice, models, case, back):
    models.queue["sarvam"] += [{"text": "మేము వస్తాం."}, {"english": "We will come."}]
    models.queue["groq"].append(back if back == 503 else {"english": back})
    assert ask(practice, case, "We will come.").json()["back"] == "We will come."
    assert models.asked == ["sarvam", "groq", "sarvam"], "first the one that did not write it"


@pytest.mark.parametrize("back", [
    "Your order contains items. Please keep Rs ready.", "We apologize for the inconvenience you have experienced.", "Okay, thank you.",
    "What is the identifier near your house?", "Kindly share your landmark.",
])
def test_plain_english_is_a_check(back):
    assert in_english(back)


def test_the_limits_count_translations_not_answers(practice, case, models):
    for _ in range(20):
        models.queue["sarvam"].append({"text": "మేము వస్తాం."})
        models.queue["groq"].append({"english": "We will come."})
    assert [ask(practice, case, "We will come.").status_code for _ in range(21)] == [200] * 20 + [409]


def test_a_demo_account_has_a_daily_limit(practice, case, models):
    codes = []
    for _ in range(31):
        practice.app.state.engine.clock.advance(minutes=1)
        models.queue["sarvam"].append({"text": "మేము వస్తాం."})
        models.queue["groq"].append({"english": "We will come."})
        codes.append(ask(practice, case, "We will come.").status_code)
    assert codes[0] == 200 and codes[-1] == 409


def test_after_stop_nothing_is_translated(practice, case, models):
    case["send"]("STOP")
    models.calls.clear()
    assert ask(practice, case, "We will come.").status_code == 409 and not models.calls


def test_only_the_owner_of_the_case(practice, case):
    assert practice.post(case["url"] + "/translate", headers={"Authorization": "Bearer demo_" + "c" * 32}, json={"text": "Hello"}).status_code == 404


@pytest.mark.parametrize("language, offered", [("te", True), ("hi", True), ("en", False), ("hinglish", False)])
def test_the_desk_offers_it_where_it_helps(practice, models, language, offered):
    cid, desk, _, _ = practice_chat(practice, "CUSTOMER_NOT_REACHABLE", language)
    assert practice.get(f"/api/preview/conversations/{cid}", headers=desk).json()["translates"] is offered


def test_without_a_model_the_desk_does_not_offer_it(practice):
    cid, desk, _, _ = practice_chat(practice, "CUSTOMER_NOT_REACHABLE", "te")
    assert practice.get(f"/api/preview/conversations/{cid}", headers=desk).json()["translates"] is False
