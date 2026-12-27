"""Clock-based checks of the idle serverless path. No queue or TMS credentials."""

import asyncio
import tomllib
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from relay.db.models import Conversation, Message
from relay.ops import background, wakeups
from tests.support.factories import say, seed_ndr, start


def test_vercel_subscriber_and_http_build_install_the_same_runtime():
    root = Path(__file__).resolve().parents[3]
    config = tomllib.loads((root / "pyproject.toml").read_text())
    pins = (root / "requirements.txt").read_text().splitlines()
    assert config["project"]["dependencies"] == [
        line.strip() for line in pins if line.strip() and not line.startswith("#")
    ]
    assert config["tool"]["vercel"]["subscribers"] == [{"entrypoint": "relay_jobs"}]
    assert "vercel-queue" in {pin.split("==")[0] for pin in config["project"]["dependencies"]}


def test_delayed_work_is_private_and_rearmed_after_silence(engine, fake, tenant_key, client, clock, sf, monkeypatch):
    sent = []

    async def send(topic, payload, **kw):
        sent.append((topic, payload, kw))

    monkeypatch.setattr(wakeups, "_send", send)
    assert not asyncio.run(wakeups.schedule(engine))
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    assert asyncio.run(wakeups.schedule(engine))
    topic, message, settings = sent[-1]
    assert topic == "relay-due" and set(message) == {"wake"}
    assert 1800 <= settings["delay"] <= 1830
    assert settings["retention"] > settings["delay"]
    asyncio.run(wakeups.schedule(engine))
    assert settings["idempotency_key"] == sent[-1][2]["idempotency_key"]
    clock.advance(minutes=31)
    asyncio.run(wakeups.deliver(engine))
    assert 3600 <= sent[-1][2]["delay"] <= 3630
    asyncio.run(wakeups.deliver(engine))
    with sf() as db:
        assert db.get(Conversation, cid).reminder_count == 1
        assert wakeups.status(db, clock.now())["last_delivery_s"] == 0
    clock.advance(minutes=71)
    with sf() as db:
        stats = background.overdue(db, clock.now())
        assert stats["reminders"] == 1 and stats["handoffs"] == 1 and stats["first_reminders"] == 0
    count = len(sent)
    asyncio.run(wakeups.deliver(engine))
    with sf() as db:
        assert db.get(Conversation, cid).escalation_reason == "no_reply"
        assert len(list(db.scalars(select(Message).where(Message.actor == "bot")))) == 2
    assert len(sent) == count


def test_schedule_failure_leaves_work_and_respects_stop(client, engine, fake, tenant_key, sf, clock, monkeypatch):
    async def broken(*args, **kwargs):
        raise TimeoutError("private data")

    monkeypatch.setattr(wakeups, "_send", broken)
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    asyncio.run(wakeups.after_request(engine))
    with sf() as db:
        assert wakeups.status(db, clock.now())["last_failure_s"] == 0
        assert db.get(Conversation, cid).followup_due_at is not None
    say(client, cid, "STOP")
    clock.advance(hours=1)
    asyncio.run(wakeups.deliver(engine))
    with sf() as db:
        assert db.get(Conversation, cid).reminder_count == 0
        assert wakeups.next_due(db) is None


def test_late_wake_does_not_loop_or_reveal_identifiers(client, engine, fake, tenant_key, sf, clock, monkeypatch):
    sent = []

    async def record(*args, **kwargs):
        sent.append(kwargs)

    monkeypatch.setattr(wakeups, "_send", record)
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    with sf.begin() as db:
        db.get(Conversation, cid).followup_due_at = clock.now() - timedelta(hours=2)
    asyncio.run(wakeups.schedule(engine))
    assert 5 <= sent[-1]["delay"] <= 35
    assert cid not in str(sent) and tenant_key not in str(sent)


def test_only_successful_writes_arm_queue(make_app, settings, fake, tenant_key, monkeypatch):
    from fastapi.testclient import TestClient

    sent = []

    async def send(*args, **kwargs):
        sent.append(args)

    monkeypatch.setenv("RELAY_DELAYED_WORK", "true")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setattr(wakeups, "_send", send)
    with TestClient(make_app(settings, serverless=True)) as client:
        start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
        assert len(sent) == 1
        assert client.get("/healthz").json()["delayed_work"]["last_publish_s"] == 0
        assert client.post("/api/eval/conversations", json={}).status_code == 422
        assert len(sent) == 1


def test_a_request_hands_its_permission_to_the_queue(make_app, settings, fake, tenant_key, monkeypatch):
    """Vercel sends the token for its queue as a header of each request, never as a setting."""
    from fastapi.testclient import TestClient
    from vercel.headers import get_headers

    permissions = []

    async def send(*args, **kwargs):
        permissions.append((get_headers() or {}).get("x-vercel-oidc-token"))

    monkeypatch.setenv("RELAY_DELAYED_WORK", "true")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setattr(wakeups, "_send", send)
    with TestClient(make_app(settings, serverless=True), headers={"x-vercel-oidc-token": "of-this-request"}) as client:
        start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    assert permissions == ["of-this-request"]
    assert get_headers() is None  # and it is not kept for the next one
