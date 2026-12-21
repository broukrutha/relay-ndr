"""The evaluator contract, tenant isolation and access control."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.support.factories import say, seed_ndr, start


def test_contract_shapes(client, fake, tenant_key):
    ndr = seed_ndr(fake, tenant_key)
    r = client.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": tenant_key})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"conversation_id", "messages"}
    assert len(body["conversation_id"]) >= 28 and body["conversation_id"].startswith("cnv_")
    assert all(set(m) == {"text"} for m in body["messages"])
    r = client.post(f"/api/eval/conversations/{body['conversation_id']}/messages", json={"text": "kal subah"})
    assert r.status_code == 200 and set(r.json()) == {"messages"}


def test_eval_routes_are_off_unless_enabled(make_app, settings, fake, tenant_key):
    client = TestClient(make_app(settings, enable_eval_endpoints=False))
    ndr = seed_ndr(fake, tenant_key)
    r = client.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": tenant_key})
    assert r.status_code == 404


def test_validation_errors_never_echo_the_key(client):
    r = client.post("/api/eval/conversations", json={"tms_api_key": "tk_super_secret_value"})
    assert r.status_code == 422
    assert "tk_super_secret_value" not in r.text
    assert r.json()["fields"] == ["awb"]


def test_unknown_awb_and_conversation(client, tenant_key):
    r = client.post("/api/eval/conversations", json={"awb": "NOPE123", "tms_api_key": tenant_key})
    assert r.status_code == 404
    r = client.post("/api/eval/conversations/cnv_doesnotexist/messages", json={"text": "hi"})
    assert r.status_code == 404


def test_bad_tms_key_is_rejected(client, fake, tenant_key):
    ndr = seed_ndr(fake, tenant_key)
    r = client.post("/api/eval/conversations", json={"awb": ndr["awb"], "tms_api_key": "tk_wrong"})
    assert r.status_code == 401


def test_starting_twice_returns_the_same_conversation(client, fake, tenant_key):
    ndr = seed_ndr(fake, tenant_key)
    first, _ = start(client, tenant_key, ndr["awb"])
    second, _ = start(client, tenant_key, ndr["awb"])
    assert first == second


def test_tenants_are_isolated(client, fake):
    key_a, key_b = fake.create_tenant("a"), fake.create_tenant("b")
    ndr_a = seed_ndr(fake, key_a)
    # Tenant B cannot open tenant A's shipment with its own key.
    r = client.post("/api/eval/conversations", json={"awb": ndr_a["awb"], "tms_api_key": key_b})
    assert r.status_code == 404
    conv_a, _ = start(client, key_a, ndr_a["awb"])
    say(client, conv_a, "kal subah")
    say(client, conv_a, "haan")
    tags = {r.key_tag for r in fake.request_log if r.path.startswith("/v1/shipments/")}
    assert len(tags) == 1  # every TMS call for conversation A used A's key
    assert len(fake.bookings(key_a)) == 1 and fake.bookings(key_b) == []


def test_ops_routes_require_the_ops_token(client, make_app, settings):
    assert client.get("/api/ops/conversations").status_code == 401
    assert client.get("/api/ops/conversations", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/ops/conversations", headers={"Authorization": "Bearer ops-test-token"}).status_code == 200
    closed = TestClient(make_app(settings, ops_token=None))
    assert closed.get("/api/ops/conversations", headers={"Authorization": "Bearer x"}).status_code == 503


def test_restart_after_stop_is_silent(client, fake, tenant_key):
    awb = seed_ndr(fake, tenant_key)["awb"]
    conv, greeting = start(client, tenant_key, awb)
    assert greeting
    say(client, conv, "STOP")
    assert start(client, tenant_key, awb) == (conv, [])
    assert fake.opt_outs(tenant_key) == [awb]


def test_restart_during_takeover_is_silent(client, fake, tenant_key):
    awb = seed_ndr(fake, tenant_key)["awb"]
    conv, _ = start(client, tenant_key, awb)
    response = client.post(
        f"/api/ops/conversations/{conv}/takeover",
        headers={"Authorization": "Bearer ops-test-token"}, json={},
    )
    assert response.status_code == 200
    assert start(client, tenant_key, awb) == (conv, [])


def test_ops_filters_awb_before_applying_limit(client, fake, tenant_key, clock):
    older = seed_ndr(fake, tenant_key)["awb"]
    old_id, _ = start(client, tenant_key, older)
    clock.sleep(1)
    start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    response = client.get(
        "/api/ops/conversations", params={"limit": 1, "awb": older},
        headers={"Authorization": "Bearer ops-test-token"},
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["conversation_id"] for item in items] == [old_id]
    assert "messages" not in items[0]
