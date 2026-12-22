"""The pages: what they say must be what Relay does."""

import json
import os
import re

import pytest
from fastapi.testclient import TestClient

from relay.api.app import create_app
from relay.api.routes import pages
from relay.conversation import languages
from tests.acceptance.utterances import t
from tests.support.factories import say, seed_ndr, start

SAMPLES = pages.WEB / "samples.json"


@pytest.mark.parametrize("language", languages.supported())
def test_the_product_page_shows_a_conversation_relay_really_has(client, fake, tenant_key, language):
    """samples.json is a recording. RELAY_WRITE_SAMPLES=1 records it again."""
    awb = seed_ndr(fake, tenant_key, language=language)["awb"]
    cid, opener = start(client, tenant_key, awb)
    said = [["relay", text] for text in opener]
    for key in ("01.request", "01.confirm"):
        said.append(["customer", t(key, language)])
        said += [["relay", text] for text in say(client, cid, said[-1][1])]
    [write] = fake.writes("/reattempt")
    assert (write.payload["date"], write.payload["slot"]) == ("2027-01-09", "morning")
    said = [[who, text.replace(awb[-4:], "4127").replace("Acme Test", "Acme")] for who, text in said]
    if os.getenv("RELAY_WRITE_SAMPLES"):
        saved = json.loads(SAMPLES.read_text(encoding="utf-8")) if SAMPLES.exists() else {}
        saved[language] = said
        SAMPLES.write_text(json.dumps(saved, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    assert json.loads(SAMPLES.read_text(encoding="utf-8"))[language] == said


def test_pages_and_their_files_load(client):
    for path in ("/", "/desk", "/ops", "/chat"):
        page = client.get(path)
        assert page.status_code == 200 and "{{" not in page.text
        files = set(re.findall(r"/assets/[^\"')]+", page.text))
        assert files
        for file in files:
            asset = client.get(file)
            assert asset.status_code == 200, file
            assert "immutable" in asset.headers["cache-control"]


def test_the_open_desk_is_only_offered_where_it_is_switched_on(settings, sf, clock, client):
    assert 'data-practice="false"' in client.get("/desk").text
    public = TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True))
    assert 'data-practice="true"' in public.get("/desk").text
    assert 'data-practice="true"' in public.get("/chat?practice").text
    for private in ("/ops", "/chat"):
        assert 'data-practice="false"' in public.get(private).text


def test_pages_list_every_language(client):
    for language in languages.supported().values():
        assert language.native_name in client.get("/").text
