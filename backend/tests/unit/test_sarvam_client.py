"""Sarvam client against the deterministic fake. Not live evidence."""

from __future__ import annotations

import pytest

from relay.integrations.llm import json_object
from relay.integrations.sarvam.client import (
    SarvamClient,
    SarvamNotConfigured,
    SarvamRejected,
    SarvamUnavailable,
)
from relay.integrations.sarvam.languages import LANGUAGES, script_language, to_sarvam
from relay.simulators.fakesarvam import FakeSarvam


def _client(fake: FakeSarvam, usage: list | None = None) -> SarvamClient:
    return SarvamClient("dummy-key", base_url="http://sarvam.test", transport=fake.transport(),
                        on_usage=(usage.append if usage is not None else None))


@pytest.mark.parametrize("text,tag", [
    ("రేపు ఉదయం", "te"), ("நாளை காலை", "ta"), ("कल सुबह", "hi"), ("ನಾಳೆ ಬೆಳಿಗ್ಗೆ", "kn"),
    ("നാളെ രാവിലെ", "ml"), ("আগামীকাল সকালে", "bn"), ("ਕੱਲ੍ਹ ਸਵੇਰੇ", "pa"), ("કાલે સવારે", "gu"),
    ("କାଲି ସକାଳେ", "or"), ("kal subah", None), ("ok 👍", None),
])
def test_script_detection_is_offline_and_deterministic(text, tag):
    assert script_language(text) == tag


def test_language_codes():
    assert to_sarvam("hinglish") == "hi-IN" and to_sarvam("te") == "te-IN" and to_sarvam(None) == "en-IN"


def test_missing_key_is_explicit():
    with pytest.raises(SarvamNotConfigured):
        SarvamClient("")


def test_translate_lid_and_usage_metering():
    fake, usage = FakeSarvam(phrasebook={("రేపు ఉదయం", "en-IN"): "tomorrow morning"}), []
    with _client(fake, usage) as client:
        assert client.identify_language("రేపు ఉదయం").language_code == "te-IN"
        assert client.translate("రేపు ఉదయం", source="te-IN", target="en-IN") == "tomorrow morning"
    assert [u.operation for u in usage] == ["lid", "translate"]
    assert fake.calls[1].body["model"] == "sarvam-translate:v1"


def test_chat_requests_json_schema_and_parses_answer():
    fake = FakeSarvam()
    fake.queue_chat('<think>reasoning</think>```json\n{"intent": "reschedule"}\n```')
    with _client(fake) as client:
        result = client.chat([{"role": "user", "content": "hi"}], json_schema={"title": "nlu", "type": "object"})
    assert json_object(result.text) == {"intent": "reschedule"}
    sent = fake.calls[0].body
    assert sent["model"] == "sarvam-105b" and sent["response_format"]["type"] == "json_schema"


def test_speech_round_trip():
    fake = FakeSarvam()
    fake.add_transcript(b"RIFF-audio", "నాళె ఉదయం", "te-IN")
    with _client(fake) as client:
        heard = client.transcribe(b"RIFF-audio", audio_codec="wav")
        audio = client.synthesize("సరే", language_code="te-IN")
    assert (heard.text, heard.language_code) == ("నాళె ఉదయం", "te-IN")
    assert audio.startswith(b"FAKEWAV:te-IN")


@pytest.mark.parametrize("language", [lang for lang in LANGUAGES.values() if lang.tts], ids=lambda lang: lang.tag)
def test_a_sentence_is_read_by_a_voice_of_its_own_language(language):
    fake = FakeSarvam()
    with _client(fake) as client:
        assert client.synthesize("x", language_code=language.sarvam)
    [sent] = [call.body for call in fake.calls]
    if language.tag in ("ml", "or"):
        assert (sent["model"], sent["speaker"]) == ("bulbul:v3", "shubh")
    else:
        code = "enhi" if language.tag == "en" else language.sarvam[:2]  # English as spoken in India
        assert sent["model"] == "bulbul:v4-flash" and sent["speaker"].split("_")[1] == code


def test_the_older_voice_speaks_when_the_faster_one_is_refused():
    fake, usage = FakeSarvam(), []
    fake.withdrawn.add("bulbul:v4-flash")
    with _client(fake, usage) as client:
        assert client.synthesize("सही", language_code="hi-IN").startswith(b"FAKEWAV:hi-IN")
        fake.withdrawn.add("bulbul:v3")
        with pytest.raises(SarvamRejected):
            client.synthesize("सही", language_code="hi-IN")
    assert [call.body["model"] for call in fake.calls] == ["bulbul:v4-flash", "bulbul:v3"] * 2
    assert [u.model for u in usage] == ["bulbul:v3"]


def test_outage_is_reported_as_unavailable():
    fake = FakeSarvam(fail_with=503)
    with _client(fake) as client, pytest.raises(SarvamUnavailable):
        client.translate("x", source="en-IN", target="hi-IN")
