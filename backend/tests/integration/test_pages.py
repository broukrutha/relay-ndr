"""The pages: what they say must be what Relay does."""

import re
import tomllib
from collections import Counter
from dataclasses import replace
from pathlib import Path
from unittest.mock import ANY
from urllib.parse import urljoin

import pytest
from fastapi.testclient import TestClient

from relay.api.app import create_app
from relay.api.routes import pages
from relay.conversation import languages
from relay.core.config import _origins


@pytest.fixture
def public(settings, sf, clock):
    """The server with its demo account switched on."""
    return TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True))


def test_pages_and_their_files_load(public):
    for path in ("/", "/desk", "/ops", "/chat", "/guide"):
        page = public.get(path)
        assert page.status_code == 200 and "{{" not in page.text
        files = set(re.findall(r"/assets/[^\"')]+", page.text))
        assert files
        for file in files:
            asset = public.get(file)
            assert asset.status_code == 200, file
            assert "immutable" in asset.headers["cache-control"]
            if file.split("?")[0].endswith(".css"):  # fonts and pictures named in a style sheet
                for inner in re.findall(r'url\("(?!data:)([^"]+)"\)', asset.text):
                    assert public.get(urljoin(file, inner)).status_code == 200, inner


def test_no_two_scripts_of_a_page_declare_the_same_name(public):
    """The browser refuses the whole second script, and with it every button it runs."""
    folder = Path(pages.__file__).parents[2] / "web"
    for path in ("/", "/desk", "/chat", "/guide"):
        names = Counter()
        for file in re.findall(r'<script src="/assets/([\w/.]+)', public.get(path).text):
            code = (folder / file).read_text(encoding="utf-8")
            names.update(re.findall(r"^(?:const|let|class|(?:async )?function)\s+([\w$]+)", code, re.M))
            for several in re.findall(r"^(?:const|let)\s*[{\[]([^}\]=]*)[}\]]\s*=", code, re.M):
                names.update(re.findall(r"([\w$]+)\s*(?:,|$)", several))
        assert not [name for name, times in names.items() if times > 1], path


def test_the_chat_page_gets_its_words_in_every_language(client):
    for code in languages.supported():
        book = client.get(f"/chat/words/{code}")
        assert "immutable" in book.headers["cache-control"] and "<" not in book.text
        assert book.json()["text"]["send"]
    assert client.get("/chat/words/xx").status_code == 404
    assert f'data-version="{pages.version()}"' in client.get("/chat").text  # a new wording gets a new address


def test_a_page_nobody_uses_lets_a_free_database_sleep(settings, sf, clock):
    """Without a worker the pages do the waiting work, so an open page waits long
    enough to see the reminder and the hand-over. After that it asks no more
    until somebody comes back. With a worker of its own a desk stays live."""
    def rests(app_settings):
        app = TestClient(create_app(app_settings, session_factory=sf, clock=clock, public_demo=True))
        return {re.search(r'data-pause="(\d+)"', app.get(path).text)[1] for path in ("/", "/desk", "/ops", "/chat")}

    assert rests(settings) == {"0"}
    free = replace(settings, serverless=True)
    (minutes,) = map(int, rests(free))
    assert free.reminder_after_minutes + free.escalate_after_minutes < minutes <= 120


def test_the_demo_is_only_offered_where_it_is_switched_on(client, public):
    assert 'data-practice="false"' in client.get("/desk").text
    home = client.get("/", follow_redirects=False)
    assert (home.status_code, home.headers["location"]) == (307, "/ops")  # a real company has its own app
    assert client.get("/api/preview/orders").status_code == 404
    assert 'id="demo"' in public.get("/").text  # the bar that says it is a demo account
    assert 'data-practice="true"' in public.get("/desk").text
    assert 'data-practice="false"' in public.get("/ops").text


def test_the_guide_names_only_what_is_on_the_pages(public):
    """Somebody follows it word by word. A button that was renamed must be renamed here too."""
    guide = public.get("/guide").text
    named = set(re.findall(r"<b>(.*?)</b>", guide))
    shown = "".join(p.read_text(encoding="utf-8") for p in pages.WEB.glob("*") if p.suffix in (".html", ".js") and p.stem != "guide")
    shown += pages.words("en")
    assert len(named) > 12 and not [name for name in named if name not in shown]
    for path in ("/", "/desk"):
        assert 'href="/guide"' in public.get(path).text


def test_a_company_server_has_no_guide(client):
    assert client.get("/guide").status_code == 404


def test_the_desk_never_asks_a_visitor_for_a_key(public):
    """Only somebody who tests the evaluation API has one. The guide leads them to it, and the desk does not mention it."""
    page = public.get("/desk").text
    header = page[page.index("<header>"):page.index("</header>")]
    assert "How to try it" in header and "TMS account</button>" in header and "Open your TMS account" not in page
    assert "/desk?account" in public.get("/guide").text


def test_nobody_can_contact_a_list_that_is_not_there_yet(public):
    """The button stands for the deliveries on the page. Pressed before they had come, it sent none and answered "invalid request"."""
    assert re.search(r'<button[^>]*id="contactGo" hidden></button>', public.get("/desk").text)


def test_pages_list_every_language(public):
    for path in ("/", "/chat"):
        page = public.get(path).text
        assert all(language.native_name in page for language in languages.supported().values())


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


@pytest.mark.parametrize("path", ["/", "/desk", "/ops", "/chat", "/guide"])
def test_a_page_is_sent_once_per_release(public, path):
    first = public.get(path)
    again = public.get(path, headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304 and not again.content
    assert public.get(path, headers={"If-None-Match": '"older"'}).status_code == 200
    policy = first.headers["content-security-policy"]
    assert first.headers["permissions-policy"] == "camera=(), geolocation=(self), microphone=(self)"  # asked by a button only
    assert "default-src 'self'" in policy and "unsafe-eval" not in policy
    assert policy.endswith("frame-ancestors " + ("'self'" if path == "/chat" else "'none'"))


def test_only_the_company_may_show_the_chat_in_its_pages(settings, sf, clock):
    shop = replace(settings, app_origins=("https://www.example.com", "https://m.example.com"))
    app = TestClient(create_app(shop, session_factory=sf, clock=clock, public_demo=True))
    policy = {path: app.get(path).headers["content-security-policy"].rsplit("; ", 1)[1] for path in ("/", "/ops", "/desk", "/chat")}
    assert policy.pop("/chat") == "frame-ancestors 'self' https://www.example.com https://m.example.com"
    assert set(policy.values()) == {"frame-ancestors 'none'"}


def test_the_embed_script_is_served_to_other_sites(client):
    script = client.get("/embed.js")
    assert script.status_code == 200 and "javascript" in script.headers["content-type"]
    assert script.headers["cross-origin-resource-policy"] == "cross-origin"
    assert "immutable" not in script.headers["cache-control"]  # its address never changes


@pytest.mark.parametrize(
    ("given", "read"),
    [
        ("", ()),
        ("https://www.example.com/, https://m.example.com", ("https://www.example.com", "https://m.example.com")),
        ("http://localhost:3000", ("http://localhost:3000",)),
        ("http://www.example.com", None),  # not encrypted
        ("*", None),
        ("https://a.example.com; script-src *", None),
    ],
)
def test_the_sites_that_may_show_the_chat_are_exact_addresses(monkeypatch, given, read):
    monkeypatch.setenv("RELAY_APP_ORIGINS", given)
    problems = []
    assert _origins(problems) == (read if read is not None else ANY)
    assert bool(problems) == (read is None)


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
