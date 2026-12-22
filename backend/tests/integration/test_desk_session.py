"""Signing in to the desk: the token is typed once, the page then holds a
session it cannot read, and nothing but that session or the token opens it."""

import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from relay.api import deps
from relay.api.app import create_app
from tests.support.factories import say, seed_ndr, start

QUEUE = "/api/ops/conversations"


@pytest.fixture
def browser(settings, sf, clock, ops_headers):
    """A browser that has signed in to a deployment reached over HTTPS."""
    home = "https://desk.example.com"
    page = TestClient(create_app(replace(settings, public_url=home), session_factory=sf, clock=clock), base_url=home)
    answer = page.post("/api/ops/session", headers=ops_headers, json={})
    assert answer.status_code == 204
    page.said = answer.headers["set-cookie"]
    return page


def test_the_session_opens_the_desk_and_scripts_cannot_read_it(browser, settings):
    flags = browser.said.lower()
    assert "httponly" in flags and "samesite=strict" in flags and "secure" in flags and "path=/api/ops" in flags
    assert settings.ops_token not in browser.said
    assert browser.get(QUEUE).status_code == 200


def test_signing_in_needs_the_token(client):
    for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer "}):
        answer = client.post("/api/ops/session", headers=headers, json={})
        assert answer.status_code == 401 and "set-cookie" not in answer.headers


def test_signing_out_ends_it_for_this_browser(browser):
    assert browser.post("/api/ops/session/end", json={}).status_code == 204
    assert browser.get(QUEUE).status_code == 401


def test_a_session_ends_after_twelve_hours(browser, monkeypatch):
    now = time.time()
    monkeypatch.setattr(deps.time, "time", lambda: now + deps.DESK_SESSION_S - 60)
    assert browser.get(QUEUE).status_code == 200
    monkeypatch.setattr(deps.time, "time", lambda: now + deps.DESK_SESSION_S + 60)
    assert browser.get(QUEUE).status_code == 401


@pytest.mark.parametrize(
    "change",
    [
        lambda good: "",
        lambda good: "." + good.partition(".")[2],
        lambda good: str(int(good.partition(".")[0]) + 60) + "." + good.partition(".")[2],  # a longer life
        lambda good: good[:-1] + ("0" if good[-1] != "0" else "1"),
        lambda good: "9" * 400 + "." + good.partition(".")[2],
        lambda good: "-1." + good.partition(".")[2],
    ],
)
def test_a_changed_session_opens_nothing(browser, client, change):
    good = browser.cookies[deps.DESK_COOKIE]
    assert client.get(QUEUE, headers={"Cookie": f"{deps.DESK_COOKIE}={good}"}).status_code == 200
    assert client.get(QUEUE, headers={"Cookie": f"{deps.DESK_COOKIE}={change(good)}"}).status_code == 401


def test_a_new_token_ends_every_session(browser, settings, sf, clock):
    changed = create_app(replace(settings, ops_token="a-new-operations-token-0123456789"), session_factory=sf, clock=clock)
    other = TestClient(changed, base_url="https://desk.example.com", cookies=browser.cookies)
    assert other.get(QUEUE).status_code == 401


def test_another_site_cannot_act_with_the_session(browser, fake, tenant_key, client):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    act = f"{QUEUE}/{cid}/takeover"
    for site in ("cross-site", "same-site", "none"):
        assert browser.post(act, headers={"Sec-Fetch-Site": site}, json={}).status_code == 401
    assert browser.get(f"{QUEUE}/{cid}").json()["human_takeover"] is False
    assert browser.post(act, headers={"Sec-Fetch-Site": "same-origin"}, json={}).status_code == 200


def test_a_wrong_token_is_not_covered_by_a_good_session(browser):
    assert browser.get(QUEUE, headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_the_session_does_not_open_other_parts(browser, fake, tenant_key, client):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    assert browser.get(f"/api/chat/{cid}").status_code in (401, 403)
    assert browser.get("/api/preview/conversations").status_code in (401, 404)


def test_the_queue_shows_the_last_words_and_whether_they_were_read(client, browser, fake, tenant_key):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    row = lambda: browser.get(QUEUE).json()["items"][0]["last"]  # noqa: E731
    assert row()["actor"] == "bot" and row()["unread"] is False
    say(client, cid, "I want to talk to a person")
    browser.post(f"{QUEUE}/{cid}/takeover", json={})
    say(client, cid, "please call me " + "x" * 300)
    last = row()
    assert last["actor"] == "customer" and last["unread"] is True and len(last["text"]) == 120
    newest = browser.get(f"{QUEUE}/{cid}").json()["messages"][-1]["id"]
    browser.get("/api/ops/updates", params={"case": cid, "seen": newest})
    assert row()["unread"] is False
