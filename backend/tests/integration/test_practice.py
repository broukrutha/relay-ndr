"""Practice desks run on the TMS sandbox, one tenant per browser."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from relay.core.config import SANDBOX_TMS_URL
from relay.db.models import Conversation, Tenant
from relay.ops import practice
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import practice_chat, seed_ndr, start

BASE = "/api/preview"
A = {"Authorization": "Bearer demo_" + "a" * 32}
B = {"Authorization": "Bearer demo_" + "b" * 32}
NEW = {"reason": "CUSTOMER_NOT_REACHABLE", "language": "en"}


@pytest.fixture
def public(settings, sf, clock, transport):
    from relay.api.app import create_app

    return TestClient(create_app(settings, session_factory=sf, clock=clock, public_demo=True, tms_transport=transport))


def test_a_practice_booking_is_written_to_the_tms(public, fake, sf):
    cid, desk, read, send = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en")
    assert read()["practice"] and read()["shipment"]["brand"]
    send("tomorrow evening")
    shown = send("yes", dictated=True)
    assert shown["delivery"] == {"state": "booked", "date": "2027-01-09", "slot": "evening",
                                 "address_updated": False, "payment_link": False}
    assert [m["voice"] for m in shown["messages"]][-2:] == [True, False]
    [tms_key] = [key for key, tenant in fake._tenants.items() if tenant.ndrs]
    assert [b["slot"] for b in fake.bookings(tms_key)] == ["evening"]
    assert public.get(BASE + "/metrics", headers=desk).json()["resolved"] == 1


def test_each_browser_sees_only_its_own_shipments(public, client, fake, tenant_key, ops_headers):
    cid, desk, _, _ = practice_chat(public, "ADDRESS_ISSUE", "ta")
    real, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    assert public.get(BASE + "/conversations", headers=A).json()["counts"]["all"] == 1
    for stranger in (B, {"Authorization": "Bearer demo_" + "g" * 32}, {"Authorization": "Bearer ops-test-token"}, {}):
        blocked = 404 if stranger is B else 401
        for method, path in (
            ("GET", f"/conversations/{cid}"), ("GET", f"/conversations/{cid}/link"),
            ("POST", f"/conversations/{cid}/takeover"), ("POST", f"/conversations/{cid}/refresh"),
            ("POST", f"/conversations/{cid}/presence"),
        ):
            assert public.request(method, BASE + path, headers=stranger, json={}).status_code == blocked, path
    assert public.get(BASE + "/metrics", headers=B).json()["total"] == 0
    assert public.get(BASE + "/conversations", headers=B).json()["items"] == []
    assert public.get(BASE + "/updates", headers=B, params={"case": cid}).json()["case"] is None
    # The practice key opens no real case, and the company desk lists no practice case.
    assert public.get(f"{BASE}/conversations/{real}", headers=A).status_code == 404
    assert public.get(f"/api/ops/conversations/{cid}", headers=ops_headers).status_code == 404
    assert public.get("/api/ops/conversations", headers=ops_headers).json()["counts"]["all"] == 1
    # The evaluator routes do not reach practice chats either.
    assert public.post(f"/api/eval/conversations/{cid}/messages", json={"text": "STOP"}).status_code == 404


def test_a_stop_ends_one_practice_chat_and_no_other(public):
    _, _, _, stop = practice_chat(public, "ADDRESS_ISSUE", "ta")
    ended = stop("STOP", dictated=True)
    assert ended["opted_out"] and ended["messages"][-1]["voice"]
    _, _, read, _ = practice_chat(public, "ADDRESS_ISSUE", "ta")
    assert not read()["opted_out"] and read()["messages"]


def test_the_sandbox_may_fail_a_few_times(public, transport, monkeypatch):
    monkeypatch.setattr("relay.integrations.tms.sandbox.time.sleep", lambda s: None)
    transport.add(FaultRule("POST", "/sandbox/tenants", Fault.ERROR_500_BEFORE, times=2))
    transport.add(FaultRule("POST", "/sandbox/ndr", Fault.NOT_SENT, times=2))
    assert public.post(BASE + "/demo", headers=A, json=NEW).status_code == 200


def test_a_sandbox_that_is_down_is_said_so_and_leaves_nothing_behind(public, transport, monkeypatch, sf):
    monkeypatch.setattr("relay.integrations.tms.sandbox.time.sleep", lambda s: None)
    transport.add(FaultRule("POST", "/sandbox/ndr", Fault.ERROR_500_BEFORE, times=99))
    failed = public.post(BASE + "/demo", headers=A, json=NEW)
    assert failed.status_code == 503 and "sandbox did not answer" in failed.json()["detail"]
    assert public.get(BASE + "/conversations", headers=A).json()["counts"]["all"] == 0
    transport.rules.clear()
    assert public.post(BASE + "/demo", headers=A, json=NEW).status_code == 200
    with sf() as db:
        assert db.scalar(select(func.count()).select_from(Tenant)) == 1  # the first tenant was kept


def test_a_sandbox_that_was_reset_gives_a_new_tenant(public, fake, sf):
    old, _, _, _ = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en")
    fake._tenants.clear()
    new, _, _, send = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en")
    send("tomorrow evening")
    assert send("yes")["delivery"]["state"] == "booked"
    items = public.get(BASE + "/conversations", headers=A).json()["items"]
    assert [i["conversation_id"] for i in items] == [new]
    with sf() as db:
        assert db.get(Tenant, db.get(Conversation, old).tenant_id).practice_tag.startswith("retired:")


def test_an_old_practice_desk_works_again_after_a_week(public, clock):
    _, _, _, send = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en")
    clock.advance(minutes=7 * 24 * 60)
    _, _, _, send = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en")
    send("tomorrow evening")
    assert send("yes")["delivery"]["state"] == "booked"


def test_two_first_clicks_at_once_share_one_tenant(public, sf):
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(lambda _: public.post(BASE + "/demo", headers=A, json=NEW), range(4)))
    assert [a.status_code for a in answers] == [200] * 4
    assert public.get(BASE + "/conversations", headers=A).json()["counts"]["all"] == 4


def test_daily_limits(public, monkeypatch, clock):
    monkeypatch.setattr(practice, "SHIPMENTS_PER_DESK", 2)
    monkeypatch.setattr(practice, "NEW_DESKS", ((timedelta(hours=24), 1),))
    assert [public.post(BASE + "/demo", headers=A, json=NEW).status_code for _ in range(3)] == [200, 200, 429]
    assert "tomorrow" in public.post(BASE + "/demo", headers=B, json=NEW).json()["detail"]
    clock.advance(minutes=24 * 60 + 1)
    assert public.post(BASE + "/demo", headers=B, json=NEW).status_code == 200
    assert public.post(BASE + "/demo", headers=A, json=NEW).status_code == 200


def test_a_busy_hour_does_not_close_the_demo_for_the_day(public, monkeypatch, clock):
    monkeypatch.setattr(practice, "NEW_DESKS", ((timedelta(hours=1), 1), (timedelta(hours=24), 3)))
    assert public.post(BASE + "/demo", headers=A, json=NEW).status_code == 200
    refused = public.post(BASE + "/demo", headers=B, json=NEW)
    assert refused.status_code == 429 and "in an hour" in refused.json()["detail"]
    assert public.post(BASE + "/demo", headers=A, json=NEW).status_code == 200  # who is in stays in
    clock.advance(minutes=61)
    assert public.post(BASE + "/demo", headers=B, json=NEW).status_code == 200


def test_the_sandbox_request_limit_is_respected(public):
    codes = [public.post(BASE + "/demo", headers=A, json=NEW).status_code for _ in range(32)]
    assert codes == [200] * 30 + [429] * 2


def test_practice_never_touches_a_production_tms(settings, sf, clock, fake):
    """With a custom TMS configured, practice traffic still goes to the sandbox."""
    from dataclasses import replace

    import httpx

    from relay.api.app import create_app
    from relay.simulators.faketms.transport import fake_tms_transport

    hosts = []
    inner = fake_tms_transport(fake)

    class Watch(httpx.BaseTransport):
        def handle_request(self, request):
            hosts.append(f"{request.url.scheme}://{request.url.host}")
            return inner.handle_request(request)

    app = create_app(
        replace(settings, tms_base_url="https://tms.example.com"), session_factory=sf, clock=clock, public_demo=True,
        tms_transport=Watch(),
    )
    public = TestClient(app)
    cid, desk, _, send = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en")
    send("tomorrow evening")
    assert send("yes")["delivery"]["state"] == "booked"
    assert public.post(f"{BASE}/conversations/{cid}/refresh", headers=desk).status_code == 200
    app.state.engine.maintain()
    assert set(hosts) == {SANDBOX_TMS_URL}
    assert public.get(BASE + "/metrics", headers=desk).json()["tms_mode"] == "sandbox"


def test_demo_brand_settings_stay_in_this_browser(public, ops_headers):
    base = BASE + "/brands"
    assert public.get(base).status_code == 401
    assert public.get(base, headers=A).json()["items"] == []
    assert public.post(BASE + "/demo", headers=A, json=NEW).status_code == 200
    [first] = public.get(base, headers=A).json()["items"]
    url = base + "/" + first["brand"]
    settings = first["settings"] | {"display_name":"North Star", "tone":"concise"}
    assert public.put(url, headers=B, json=settings).status_code == 404
    assert public.delete(url, headers=B).status_code == 404
    assert public.put(base+"/Unknown", headers=A, json=settings).status_code == 404
    saved = public.put(url, headers=A, json=settings)
    assert saved.json()["items"][0]["settings"] == settings
    assert public.get("/api/ops/brands",headers=ops_headers).json()["items"] == []
    assert public.get("/api/ops/brands",headers=A).status_code == 401
    assert public.post(BASE + "/demo", headers=B, json=NEW).status_code == 200
    assert not public.get(base, headers=B).json()["items"][0]["custom"]
    assert public.delete(url, headers=B).status_code == 200
    assert public.get(base, headers=A).json()["items"][0]["custom"]
    assert not public.delete(url, headers=A).json()["items"][0]["custom"]



def test_public_entry_and_sandbox_policies_are_separate(public, ops_headers):
    home = public.get("/").text
    assert 'href="/desk"' in home and "/ops" not in home  # the app leads to the demo desk, never to the staff one
    _, _, read, _ = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en")
    brand = read()["shipment"]["brand"]
    options = public.get(BASE + "/brands", headers=A).json()["items"][0]["settings"]
    staff = "/api/ops/brands/" + brand
    assert public.put(staff, headers=ops_headers, json=options | {"display_name":"Private Company"}).is_success
    assert public.put(BASE + "/brands/" + brand, headers=A, json=options | {"display_name":"Demo Shop"}).is_success
    _, _, own, _ = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en")
    _, _, other, _ = practice_chat(public, "CUSTOMER_NOT_REACHABLE", "en", browser="b"*32)
    assert "Demo Shop" in own()["messages"][0]["text"]
    assert brand in other()["messages"][0]["text"]
    assert public.get("/api/ops/brands", headers=ops_headers).json()["items"][0]["settings"]["display_name"] == "Private Company"


@pytest.mark.parametrize(("picked", "word"), [("hi", "डिलीवरी"), ("hinglish", "delivery"), ("ta", "டெலிவரி"), ("en", "deliver")])
def test_a_demo_case_opens_in_the_language_that_was_picked(public, picked, word):
    """Customers from the TMS marked "hi" get Hinglish first. Here a person chose Hindi by name."""
    _, _, read, _ = practice_chat(public, "CUSTOMER_NOT_REACHABLE", picked)
    chat = read()
    assert chat["language"] == picked
    assert word in chat["messages"][0]["text"]
