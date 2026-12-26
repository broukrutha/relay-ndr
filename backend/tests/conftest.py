"""Shared fixtures. Tests use synthetic data only, a fake TMS behind real HTTP
semantics, a frozen IST clock and a real PostgreSQL database."""

from __future__ import annotations

import os
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from psycopg.errors import DeadlockDetected
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from relay.api.app import create_app
from relay.bootstrap import build_engine
from relay.core.clock import IST, FrozenClock
from relay.core.config import Settings
from relay.db.session import make_session_factory
from relay.simulators.faketms.core import FakeTmsCore
from relay.simulators.faketms.transport import FaultyTransport, fake_tms_transport

BACKEND = Path(__file__).resolve().parents[1]
TEST_DB = os.environ.get("RELAY_TEST_DATABASE_URL", "postgresql+psycopg://postgres@/relay_test?host=/tmp")
REF = datetime(2027, 1, 8, 10, 30, tzinfo=IST)  # Friday, 10:30 IST
TABLES = "heartbeats, test_tms, calls, notices, subscriptions, presence, events, actions, messages, conversations, ndrs, tenants"


@pytest.fixture(scope="session")
def database_url() -> str:
    engine = create_engine(TEST_DB)
    with engine.begin() as conn:
        if not conn.scalar(text("SELECT current_database()")).endswith("_test"):
            raise RuntimeError("Refusing to reset a database whose name does not end in _test")
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.attributes["database_url"] = TEST_DB
    cfg.attributes["skip_logging_config"] = True
    command.upgrade(cfg, "head")
    return TEST_DB


@pytest.fixture(scope="session")
def _session_factory(database_url):
    return make_session_factory(database_url)


@pytest.fixture
def sf(_session_factory):
    # The live reader of the test before rests a few seconds after its last page
    # closed. Emptying every table while it looks can deadlock: then try again.
    for left in reversed(range(6)):
        try:
            with _session_factory.begin() as session:
                session.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
            break
        except OperationalError as exc:
            if not left or not isinstance(exc.orig, DeadlockDetected):
                raise
    return _session_factory


@pytest.fixture
def clock() -> FrozenClock:
    return FrozenClock(REF)


@pytest.fixture
def fake(clock) -> FakeTmsCore:
    return FakeTmsCore(clock)


@pytest.fixture
def transport(fake) -> FaultyTransport:
    return FaultyTransport(fake_tms_transport(fake))


@pytest.fixture
def settings(database_url) -> Settings:
    return Settings(
        database_url=database_url,
        secret_key=Fernet.generate_key().decode(),
        tms_base_url="http://tms.test",
        enable_eval_endpoints=True,
        ops_token="ops-test-token",
        lease_seconds=30,
        action_max_attempts=8,
        eval_write_deadline_s=20,
    )


@pytest.fixture
def make_app(sf, clock, transport):
    def build(settings: Settings, **overrides):
        return create_app(replace(settings, **overrides), session_factory=sf, clock=clock, tms_transport=transport)

    return build


@pytest.fixture
def app(make_app, settings):
    return make_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def engine(app):
    return app.state.engine


@pytest.fixture
def new_engine(settings, clock, transport, database_url):
    """A fresh engine with its own DB pool and worker id: a restarted process."""

    def build(**overrides):
        return build_engine(replace(settings, **overrides), make_session_factory(database_url), clock,
                            transport=transport, worker_id="restarted-worker")

    return build


@pytest.fixture
def tenant_key(fake) -> str:
    return fake.create_tenant("relay-test")


@pytest.fixture
def ops_headers() -> dict[str, str]:
    return {"Authorization": "Bearer ops-test-token"}
