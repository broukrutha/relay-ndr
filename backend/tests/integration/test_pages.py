"""The pages: what they say must be what Relay does."""

import json
import os
import re
import tomllib
from datetime import datetime
from urllib.parse import urljoin

import pytest
from fastapi.testclient import TestClient

from relay.api.app import create_app
from relay.api.routes import pages
from relay.conversation import consent, languages
from relay.conversation.nlu import parse
from relay.core.clock import IST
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
            if file.split("?")[0].endswith(".css"):  # fonts and pictures named in a style sheet
                for inner in re.findall(r'url\("(?!data:)([^"]+)"\)', asset.text):
                    assert client.get(urljoin(file, inner)).status_code == 200, inner


def test_the_chat_page_gets_its_words_in_every_language(client):
    for code in languages.supported():
        book = client.get(f"/chat/words/{code}")
        assert "immutable" in book.headers["cache-control"] and "<" not in book.text
        assert book.json()["text"]["send"]
    assert client.get("/chat/words/xx").status_code == 404
    assert f'data-version="{pages.version()}"' in client.get("/chat").text  # a new wording gets a new address


def test_the_open_desk_is_only_offered_where_it_is_switched_on(settings, sf, clock, client):
    assert 'data-practice="false"' in client.get("/desk").text
    public = TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True))
    assert 'data-practice="true"' in public.get("/desk").text
    assert 'data-practice="false"' in public.get("/ops").text


def test_pages_list_every_language(client):
    for language in languages.supported().values():
        assert language.native_name in client.get("/").text


def test_the_desk_has_words_for_everything_it_can_show():
    """An operator never sees an internal code: every event, reason and status has a sentence."""
    script = (pages.WEB / "words.js").read_text(encoding="utf-8")
    source = "\n".join(path.read_text(encoding="utf-8") for path in pages.WEB.parent.rglob("*.py"))
    events = set(re.findall(r'kind="([a-z_]+\.[a-z_]+)"|\("([a-z]+\.[a-z_]+)", \{', source))
    events |= {("conversation.takeover", ""), ("conversation.released", "")}
    missing = [name for pair in events for name in pair if name and f'"{name}":' not in script]
    reasons = set(re.findall(r'_escalate\([^)]*"([a-z_]+)"\)|reason = "([a-z_]+)"|"(write_[a-z]+)"', source))
    missing += [name for group in reasons for name in group if name and f"  {name}: [" not in script]
    assert len(events) > 30 and len(reasons) > 7
    assert not missing


@pytest.mark.parametrize("path", ["/", "/desk", "/ops", "/chat"])
def test_a_page_is_sent_once_per_release(client, path):
    first = client.get(path)
    again = client.get(path, headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and not again.content
    assert client.get(path, headers={"If-None-Match": '"older"'}).status_code == 200
    policy = first.headers["content-security-policy"]
    assert "default-src 'self'" in policy and "unsafe-eval" not in policy and "frame-ancestors 'none'" in policy


def test_notifications_and_the_home_screen_app_are_served(client):
    worker = client.get("/sw.js")
    assert worker.status_code == 200 and "javascript" in worker.headers["content-type"]
    assert "immutable" not in worker.headers["cache-control"]  # browsers must notice a new one
    manifest = client.get("/assets/relay.webmanifest").json()
    assert manifest["name"] and manifest["display"] == "standalone"
    for icon in manifest["icons"]:
        assert client.get("/assets/" + icon["src"]).headers["content-type"] == "image/png"


def test_every_file_the_pages_need_is_in_the_installed_package():
    """An image installs the package; a folder missing here breaks only there."""
    root = pages.WEB.parent
    listed = tomllib.loads((root.parent / "pyproject.toml").read_text())["tool"]["setuptools"]["package-data"]["relay"]
    packed = {file for pattern in listed for file in root.glob(pattern)}
    needed = {f for f in root.rglob("*") if f.is_file() and f.suffix not in (".py", ".pyc", ".mako") and "__pycache__" not in f.parts}
    assert needed <= packed, sorted(str(f.relative_to(root)) for f in needed - packed)


def test_the_replies_on_the_product_page_do_what_the_page_says(client):
    """"Nothing changes without a yes": each example is read by the real rules."""
    block = re.search(r'<ul class="replies".*?</ul>', client.get("/").text, re.S).group()
    shown = re.findall(r"<q(?: lang=\"(\w+)\")?>(.*?)</q> <em>(.*?)</em>", block)
    assert {result for _, _, result in shown} == {"Nothing written", "Written once"}
    for language, reply, result in shown:
        said = parse(reply, datetime(2026, 12, 23, 7, 30, tzinfo=IST), language or "en")
        assert consent.agrees(said, "rto") == (result == "Written once"), reply


def test_the_door_on_the_product_page_quotes_the_recorded_conversation(client):
    page = client.get("/").text
    asks, told = (re.sub(r"<.*?>", "", re.search(rf'<p class="{name}">(.*?)</p>', page).group(1)) for name in ("asks", "told"))
    said = json.loads(SAMPLES.read_text(encoding="utf-8"))["en"]
    assert asks in said[1][1] and told == said[-1][1]
