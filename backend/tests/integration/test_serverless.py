"""Serverless (Vercel) behaviour: lazy start with safe 503s, migrations under
an advisory lock, health without secrets, maintenance by open pages and the
synthetic demo's guard rails."""

from __future__ import annotations

import asyncio
import os
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, make_url, text

from relay.api.serverless import LazyApp
from relay.bootstrap import build_engine
from relay.conversation.languages import supported
from relay.conversation.nlu import _reader, reader_for
from relay.core.capability import chat_key
from relay.core.config import SANDBOX_TMS_URL
from relay.db.migrate import alembic_config, head_revision, upgrade_to_head
from relay.db.session import make_session_factory
from relay.live.caretaker import Caretaker
from relay.simulators.faketms.transport import Fault, FaultRule
from tests.support.factories import expect_deferred, say, seed_ndr, start

SECRET = "synthetic-secret-for-serverless-tests-0001"


@pytest.fixture
def scratch_db(database_url):
    """A throwaway database (name ends in _test) for migration checks."""
    base = make_url(database_url)
    # Derived from the test database, so two suites sharing one server (a
    # second checkout, a parallel loop) never drop each other's scratch copy.
    name = (base.database or "relay").removesuffix("_test") + "_migrate_test"
    admin = create_engine(base, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
            conn.execute(text(f"CREATE DATABASE {name}"))
    except Exception as exc:  # pragma: no cover - depends on database privileges
        if os.environ.get("CI"):
            raise  # CI has a full Postgres: a skipped migration check would read as green
        pytest.skip(f"cannot create a scratch database: {type(exc).__name__}")
    url = base.set(database=name).render_as_string(hide_password=False)
    yield url
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
    admin.dispose()


def _tables(url):
    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_upgrade_to_head_on_an_empty_database_and_again(scratch_db):
    assert upgrade_to_head(scratch_db) == head_revision()
    assert {"tenants", "ndrs", "conversations", "messages", "actions", "events"} <= _tables(scratch_db)
    assert upgrade_to_head(scratch_db) == head_revision()  # idempotent


def test_upgrade_from_preview_0013_preserves_the_cooldown(scratch_db):
    from alembic import command

    cfg = alembic_config()
    cfg.attributes["database_url"] = scratch_db
    command.upgrade(cfg, "0012")
    engine = create_engine(scratch_db)
    try:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE tenants ADD COLUMN tms_retry_at timestamptz"))
            conn.execute(text("UPDATE alembic_version SET version_num = '0013'"))
        assert upgrade_to_head(scratch_db) == head_revision()
        assert {"test_tms", "heartbeats"} <= _tables(scratch_db)
        assert "tms_retry_at" in {c["name"] for c in inspect(engine).get_columns("tenants")}
    finally:
        engine.dispose()


def test_concurrent_cold_starts_migrate_once(scratch_db):
    results, errors = [], []

    def cold_start():
        try:
            results.append(upgrade_to_head(scratch_db))
        except Exception as exc:  # pragma: no cover - the assertion reports it
            errors.append(type(exc).__name__)

    threads = [threading.Thread(target=cold_start) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert errors == [] and results == [head_revision()] * 4


def test_migrations_downgrade_and_upgrade_cleanly(scratch_db):
    from alembic import command

    cfg = alembic_config()
    cfg.attributes["database_url"] = scratch_db
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    assert _tables(scratch_db) <= {"alembic_version"}
    command.upgrade(cfg, "head")
    assert "actions" in _tables(scratch_db)


def _rows(url):
    """Row count and checksum per table, ignoring what revisions 0006 to 0015 add."""
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            added = {"alembic_version", "presence", "subscriptions", "notices", "calls", "test_tms", "heartbeats"}
            tables = sorted(set(inspect(conn).get_table_names()) - added)
            row = "(to_jsonb(r) - '{client_ref,item,practice_tag,items,courier_enc,photos,spoken,feed,english,looked_at,tms_retry_at}'::text[])::text"
            return {
                table: tuple(conn.execute(text(
                    f"SELECT count(*), md5(coalesce(string_agg({row}, '|' ORDER BY {row}), '')) FROM {table} r"
                )).one())
                for table in tables
            }
    finally:
        engine.dispose()


def test_the_production_upgrade_and_its_rollback_keep_every_row(scratch_db, settings, clock, fake, transport,
                                                                tenant_key):
    """Production runs revision 0004 until this build is deployed. Upgrading it,
    and the documented rollback, must leave real conversations untouched."""
    from alembic import command

    cfg = alembic_config()
    cfg.attributes["database_url"] = scratch_db
    command.upgrade(cfg, "head")

    def engine():
        return build_engine(replace(settings, database_url=scratch_db), make_session_factory(scratch_db), clock,
                            transport=transport)

    relay = engine()
    booked, _ = relay.start_conversation(tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    relay.handle_customer_message(booked, "tomorrow evening", ref="a" * 32)
    relay.handle_customer_message(booked, "yes", ref="b" * 32)
    stopped, _ = relay.start_conversation(tenant_key, seed_ndr(fake, tenant_key, language="ta")["awb"])
    relay.handle_customer_message(stopped, "STOP")
    before = _rows(scratch_db)
    assert before["actions"][0] == 2 and before["messages"][0] >= 6

    command.downgrade(cfg, "0004")
    assert _rows(scratch_db) == before
    assert upgrade_to_head(scratch_db) == head_revision()
    assert _rows(scratch_db) == before

    relay = engine()  # a new instance carries on both conversations
    assert relay.handle_customer_message(stopped, "hello?") == []
    assert relay.handle_customer_message(booked, "thanks", ref="c" * 32) is not None
    assert len(fake.bookings(tenant_key)) == 1


@pytest.fixture
def vercel_env(monkeypatch, database_url):
    for name in ("DATABASE_URL", "POSTGRES_URL", "DATABASE_URL_UNPOOLED", "POSTGRES_URL_NON_POOLING",
                 "RELAY_SECRET_KEY", "TMS_BASE_URL", "OPS_TOKEN", "CRON_SECRET", "RELAY_STOP_ACK"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VERCEL", "1")
    return monkeypatch


def test_lazy_app_reports_missing_settings_by_name(vercel_env):
    with TestClient(LazyApp()) as c:
        response = c.get("/healthz")
    assert response.status_code == 503 and response.headers["retry-after"] == "5"
    body = response.json()
    assert body["error"] == "configuration incomplete"
    assert any("DATABASE_URL" in p for p in body["problems"])
    assert any("RELAY_SECRET_KEY" in p for p in body["problems"])


def test_lazy_app_rejects_a_short_secret_without_echoing_it(vercel_env, database_url):
    vercel_env.setenv("DATABASE_URL", database_url)
    vercel_env.setenv("RELAY_SECRET_KEY", "too-short-secret")
    with TestClient(LazyApp()) as c:
        response = c.get("/api/eval/conversations")
    assert response.status_code == 503 and response.json()["error"] == "configuration invalid"
    assert "too-short-secret" not in response.text


def test_lazy_app_never_echoes_a_malformed_database_url(vercel_env):
    # SQLAlchemy's ValueError quotes what it read as the port: here, the password.
    vercel_env.setenv("DATABASE_URL", "postgres://relay:hunter2synthetic/nowhere_test")
    vercel_env.setenv("RELAY_SECRET_KEY", SECRET)
    with TestClient(LazyApp()) as c:
        response = c.get("/healthz")
    assert response.status_code == 503 and response.json()["error"] == "configuration invalid"
    assert "hunter2" not in response.text and "nowhere_test" not in response.text


def test_lazy_app_hides_database_errors(vercel_env):
    vercel_env.setenv("DATABASE_URL", "postgres://relay:hunter2-synthetic@127.0.0.1:1/nowhere_test")
    vercel_env.setenv("RELAY_SECRET_KEY", SECRET)
    with TestClient(LazyApp()) as c:
        response = c.get("/healthz")
    assert response.status_code == 503 and response.json()["error"] == "database unavailable"
    assert "hunter2" not in response.text and "nowhere_test" not in response.text


def test_a_new_process_gets_every_language_ready_before_anyone_writes(vercel_env, database_url):
    vercel_env.setenv("DATABASE_URL", database_url)
    vercel_env.setenv("RELAY_SECRET_KEY", SECRET)
    reader_for.cache_clear()
    with TestClient(LazyApp()) as c:
        assert c.get("/healthz").status_code == 200
        for thread in threading.enumerate():
            if thread.name == "warm-up":
                thread.join(60)
    built = reader_for.cache_info().misses
    for language in supported():
        assert {"greeting", "yes", "tomorrow", "place_near"} <= set(_reader(language, None)._patterns), language
    assert reader_for.cache_info().misses == built  # nothing was left for the first customer


def test_lazy_app_serves_health_when_configured(vercel_env, database_url):
    vercel_env.setenv("DATABASE_URL", database_url)
    vercel_env.setenv("RELAY_SECRET_KEY", SECRET)
    vercel_env.setenv("OPS_TOKEN", "synthetic-ops-token")
    with TestClient(LazyApp()) as c:
        response = c.get("/healthz")
        assert response.status_code == 200
        body = response.json()
        assert body["database"] == "ok" and body["schema_revision"] == head_revision()
        assert body["serverless"] is True and body["tms_mode"] == "sandbox"
        assert body["eval_endpoints"] is False  # evaluator routes stay off unless enabled
        assert c.post("/api/eval/conversations", json={"awb": "A", "tms_api_key": "k"}).status_code == 404
    for secret in (SECRET, "synthetic-ops-token", make_url(database_url).database):
        assert secret not in response.text


def test_a_machine_that_has_just_started_serves_its_first_request(vercel_env, database_url):
    """Its uptime is close to zero, which must not read as "a start failed a moment ago"."""
    uptime = [1.0]
    vercel_env.setattr("relay.api.serverless.time", SimpleNamespace(monotonic=lambda: uptime[0]))
    vercel_env.setenv("DATABASE_URL", database_url)
    vercel_env.setenv("RELAY_SECRET_KEY", SECRET)
    with TestClient(LazyApp()) as c:
        assert c.get("/healthz").status_code == 200

    vercel_env.delenv("RELAY_SECRET_KEY")
    with TestClient(LazyApp()) as c:  # a start that did fail is tried again, but not by every request
        assert c.get("/healthz").json()["problems"] == ["RELAY_SECRET_KEY is not set"]
        vercel_env.setenv("RELAY_SECRET_KEY", SECRET)
        uptime[0] += 4
        assert c.get("/healthz").status_code == 503
        uptime[0] += 1
        assert c.get("/healthz").status_code == 200


def test_an_older_build_serves_the_schema_a_newer_build_applied(vercel_env, scratch_db):
    """After an instant rollback, the older build starts against a revision it
    does not know. It must serve, not answer every request with a 503."""
    upgrade_to_head(scratch_db)
    admin = create_engine(scratch_db)
    with admin.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num = 'newer_build_01'"))
    admin.dispose()
    assert upgrade_to_head(scratch_db) == "newer_build_01"
    vercel_env.setenv("DATABASE_URL", scratch_db)
    vercel_env.setenv("RELAY_SECRET_KEY", SECRET)
    with TestClient(LazyApp()) as c:
        response = c.get("/healthz")
    assert response.status_code == 200 and response.json()["schema_revision"] == "newer_build_01"


def test_health_reports_modes_only(client, settings):
    body = client.get("/healthz").json()
    assert body["status"] == "ok" and body["tms_mode"] == "simulator" and body["eval_endpoints"] is True
    assert body["email"] is False
    assert settings.secret_key not in str(body) and settings.ops_token not in str(body)


def test_closing_the_last_page_sends_what_is_due_first(make_app, settings, fake, transport, tenant_key, sf, clock):
    """The customer's phone goes back in the pocket and nobody else has a page open."""
    app = make_app(settings, eval_write_deadline_s=0, chat_write_deadline_s=0, serverless=True)
    waits = []

    async def pause(seconds):
        waits.append(seconds)
        clock.advance(seconds=seconds)

    app.state.caretaker.pause = pause
    c = TestClient(app)
    cid, _ = start(c, tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    me = {"Authorization": "Bearer " + chat_key(app.state.engine.vault, cid)}
    leave = lambda: c.post(f"/api/chat/{cid}/presence", headers=me, json={"left": True})  # noqa: E731
    assert leave().status_code == 204 and waits == []  # nothing is due: the page closes at once
    say(c, cid, "tomorrow afternoon")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    expect_deferred(c, cid, "yes")
    assert leave().status_code == 204 and waits
    assert len(fake.bookings(tenant_key)) == 1
    with sf() as session:
        assert session.scalar(text("SELECT status FROM actions")) == "verified"


def test_an_open_desk_advances_due_work_on_serverless(make_app, settings, fake, transport, tenant_key, sf, clock,
                                                     ops_headers):
    c = TestClient(make_app(settings, eval_write_deadline_s=0, serverless=True))
    ndr = seed_ndr(fake, tenant_key, language="en")
    conv_id, _ = start(c, tenant_key, ndr["awb"])
    say(c, conv_id, "tomorrow afternoon")
    transport.add(FaultRule("POST", "/reattempt", Fault.COMMIT_THEN_TIMEOUT))
    expect_deferred(c, conv_id, "yes")
    clock.advance(seconds=5)
    # A desk in the background checks in without waiting: that visit does the work.
    assert c.get("/api/ops/updates", headers=ops_headers).status_code == 200
    detail = c.get(f"/api/ops/conversations/{conv_id}", headers=ops_headers).json()
    assert detail["state"] == "resolved"
    assert len(fake.bookings(tenant_key, ndr["awb"])) == 1


def test_a_page_in_the_background_does_not_repeat_maintenance_at_every_visit():
    calls = []

    class Stub:
        def maintain(self, **kwargs):
            calls.append(kwargs)
            raise RuntimeError("tms down")  # a failure never breaks the page

    caretaker = Caretaker(Stub())
    caretaker.pass_if_idle()
    caretaker.pass_if_idle()
    assert len(calls) == 1 and calls[0]["max_actions"] == 5


def test_a_request_is_over_only_when_the_pass_beside_it_is(make_app, settings, fake, tenant_key, monkeypatch):
    """A serverless host pauses the process when its last request is over. A pass paused in the middle
    kept a customer's booking for 16 seconds, until the next visitor came."""
    app = make_app(settings, serverless=True)
    app.state.caretaker.gap_s = 0.05
    cid, _ = start(TestClient(app), tenant_key, seed_ndr(fake, tenant_key, language="en")["awb"])
    happened, begun, answered = [], threading.Event(), threading.Event()

    def slow_pass(engine, **_):
        happened.append("pass begins")
        begun.set()
        answered.wait(5)
        time.sleep(0.3)
        happened.append("pass ends")

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        if message["type"] == "http.response.body" and not message.get("more_body"):
            begun.wait(5)
            happened.append("answered")
            answered.set()

    monkeypatch.setattr("relay.live.caretaker.background.run", slow_pass)
    me = [(b"authorization", b"Bearer " + chat_key(app.state.engine.vault, cid).encode())]
    page = {"type": "http", "http_version": "1.1", "method": "GET", "scheme": "http", "path": f"/api/chat/{cid}/updates",
            "query_string": b"wait=5", "headers": me, "client": ("test", 1), "server": ("test", 80), "root_path": ""}
    asyncio.run(app(page, receive, send))
    happened.append("request over")
    time.sleep(0.3)  # and nobody is left, so no other pass begins
    assert happened == ["pass begins", "answered", "pass ends", "request over"]


def test_no_page_does_maintenance_when_a_worker_exists(app):
    assert app.state.caretaker is None


def test_demo_runs_against_the_simulator(client, ops_headers, sf):
    response = client.post("/api/ops/demo", headers=ops_headers, json={"reason": "ADDRESS_ISSUE", "language": "ta"})
    assert response.status_code == 200 and response.json()["conversation_id"].startswith("cnv_")


@pytest.mark.parametrize(
    ("url", "sandbox_demo"),
    [(SANDBOX_TMS_URL, False), ("https://tms.example.com", True)],
)
def test_demo_is_refused_for_real_tenants(make_app, settings, ops_headers, url, sandbox_demo):
    c = TestClient(make_app(replace(settings, tms_base_url=url, sandbox_demo=sandbox_demo)))
    assert c.post("/api/ops/demo", headers=ops_headers, json={"reason": "COD_NOT_READY", "language": "en"}).status_code == 404
    assert c.get("/api/ops/metrics", headers=ops_headers).json()["demo"] is False
