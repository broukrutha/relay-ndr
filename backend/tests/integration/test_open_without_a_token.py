"""Somebody who reviews RELAY has no token: not on the live site, and not on their own computer."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from relay.api import app as api
from relay.api.routes import pages
from relay.conversation import languages
from relay.core.config import load_settings
from relay.core.crypto import Vault

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def local(monkeypatch, sf):
    """What docker compose and `make api` start, with nothing filled in."""
    values = dict(re.findall(r"^    (\w+): \$\{\1:-(.+)\}$", (ROOT / "docker-compose.yml").read_text(), re.M))
    for name in ("OPS_TOKEN", "VERCEL", "TMS_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(api, "make_session_factory", lambda *_, **__: sf)
    return TestClient(api.create_demo())


def test_the_app_and_the_desk_open_without_a_sign_in(local):
    assert "My orders" in local.get("/", follow_redirects=False).text
    assert 'data-practice="true"' in local.get("/desk").text
    demo = {"Authorization": "Bearer demo_" + "a" * 32}
    assert local.get("/api/preview/metrics", headers=demo).status_code != 401


@pytest.mark.parametrize("address", ["/ops", "/ops?staff=1"])
def test_the_staff_address_leads_to_the_open_desk_where_no_staff_desk_is_set_up(local, address, monkeypatch):
    assert local.get(address, follow_redirects=False).headers["location"] == "/desk"
    monkeypatch.setenv("OPS_TOKEN", "a-staff-token")
    assert 'data-practice="false"' in TestClient(api.create_demo()).get(address, follow_redirects=False).text


def test_the_evaluator_routes_are_on(local):
    assert local.post("/api/eval/conversations", json={}).status_code == 422  # there, and asking for its two fields


def test_the_staff_desk_stays_closed_without_a_token(local):
    """No token set means nobody gets in, not everybody."""
    assert local.get("/api/ops/metrics").status_code in (401, 404, 503)
    assert local.post("/api/ops/session", json={}).status_code == 503


def test_the_local_key_is_accepted_and_says_that_it_is_only_local(local):
    key = load_settings().secret_key
    Vault(key)
    assert "this-computer-only" in key


def test_the_example_settings_ask_for_no_operations_token():
    assert re.search(r"^OPS_TOKEN=$", (ROOT / ".env.example").read_text(), re.M)


def test_an_empty_chat_page_leads_to_the_orders(local):
    text = local.get("/chat").text
    assert re.search(r'<main id="nothing" hidden>.*?<a [^>]*href="/"[^>]*data-t="my_orders"', text, re.S)
    assert all(pages.phrases(code)["my_orders"] for code in languages.supported())
