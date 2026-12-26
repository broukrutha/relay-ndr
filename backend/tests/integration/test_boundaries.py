"""Synthetic data crossing a provider, log or customer boundary."""

import io
import logging

import pytest

from relay.conversation.model import Asked
from relay.conversation.opening import checked
from relay.core.privacy import RedactingFilter, redact
from relay.ops.interpreter import cover, veil
from tests.support.factories import say, seed_ndr, start


@pytest.mark.parametrize("words", [
    "nine eight seven six five four three two one zero",
    "nine-eight-seven-six five four triple two one",
    "नौ आठ सात छह पाँच चार तीन दो एक शून्य",
    "nau aath saat chhe paanch chaar teen do ek zero",
    "ஒன்பது எட்டு ஏழு ஆறு ஐந்து நான்கு மூன்று இரண்டு ஒன்று பூஜ்ஜியம்",
])
def test_spoken_digits_stay_out_of_models_and_logs(words):
    text = "my number is " + words
    assert Asked(text).shown() is None
    assert Asked("where is my parcel", earlier=(text,)).shown()["earlier"] == []
    assert veil(text) is None and cover(text) is None
    assert words not in redact(text)


def test_exception_text_is_never_formatted_into_a_log():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactingFilter())
    logger = logging.Logger("isolated")
    logger.addHandler(handler)
    try:
        raise ValueError("private street from external response 9000004242")
    except ValueError:
        logger.exception("Shipment read failed")
    assert "private street" not in stream.getvalue() and "9000004242" not in stream.getvalue()
    assert "ValueError" in stream.getvalue()


@pytest.mark.parametrize("lang, claim", [
    ("en", "Shipping is complimentary."), ("en", "You get half off."),
    ("en", "You get a full rebate."), ("en", "It costs you absolutely nothing."),
    ("hi", "डिलीवरी मुफ्त है।"), ("hinglish", "Delivery bilkul muft hai."),
    ("ta", "இலவச டெலிவரி உங்களுக்கு."),
])
def test_no_financial_commitments_in_model_openings(lang, claim, clock):
    assert checked(claim, lang, clock.now()) is None


def test_takeover_checks_the_sent_text_and_source(client, fake, tenant_key, ops_headers):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    url = "/api/ops/conversations/" + cid
    assert client.post(url + "/takeover", json={}, headers=ops_headers).status_code == 200
    for body in ({"text": "We will refund you"}, {"text": "डिलीवरी मुफ्त है।"},
                 {"text": "இலவச டெலிவரி உங்களுக்கு."}, {"text": "OK", "english": "You get half off."}):
        assert client.post(url + "/reply", json=body, headers=ops_headers).status_code == 422
    assert client.post(url + "/reply", json={"text": "I cannot offer a refund."}, headers=ops_headers).status_code == 200
    assert say(client, cid, "STOP") == []


@pytest.mark.parametrize("reject", [False, True])
def test_tms_echoed_private_fields_never_become_desk_evidence(
    client, fake, tenant_key, ops_headers, transport, monkeypatch, reject,
):
    import httpx

    awb = seed_ndr(fake, tenant_key, language="en")["awb"]
    cid, _ = start(client, tenant_key, awb)
    say(client, cid, "tomorrow morning")
    original = transport.handle_request
    canary = "Sample Private Lane 9000004242"

    def with_extra_fields(request):
        if request.method == "POST" and request.url.path.endswith("/reattempt"):
            if reject:
                return httpx.Response(422, json={"error": {"code": canary}})
            body = original(request).json()
            body["next_attempt"]["contact"] = canary
            body["reattempt_id"] = canary
            return httpx.Response(200, json=body)
        return original(request)

    monkeypatch.setattr(transport, "handle_request", with_extra_fields)
    say(client, cid, "yes")
    response = client.get(f"/api/ops/conversations/{cid}", headers=ops_headers)
    assert canary not in response.text
    [action] = response.json()["actions"]
    assert action["status"] == ("failed" if reject else "verified")
    if not reject:
        assert action["evidence"]["response"]["next_attempt"] == {"date": "2027-01-09", "slot": "morning"}
