"""An idle app accepts only its own workflow, even if another repo has a valid GitHub signature."""

from concurrent.futures import ThreadPoolExecutor
from time import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from relay.api import scheduler
from relay.db.models import Conversation, Message
from tests.support.factories import seed_ndr, start

URL = "/api/cron/github"


@pytest.fixture(scope="module")
def signer():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def identity(monkeypatch, signer):
    monkeypatch.setenv("VERCEL_PROJECT_ID", "prj_rtnEr5gqwndBNqggBtJCHSteatlt")
    monkeypatch.setenv("VERCEL_ENV", "production")
    key = SimpleNamespace(key_id="scheduler", key=signer.public_key())
    monkeypatch.setattr(scheduler.KEYS, "get_signing_keys", lambda: [key])

    def sign(**overrides):
        now = int(time())
        claims = dict(
            iss=scheduler.ISSUER,
            aud=scheduler.AUDIENCE,
            repository_id="1505789525",
            workflow_ref=scheduler.WORKFLOW,
            ref="refs/heads/main",
            event_name="schedule",
            iat=now,
            nbf=now,
            exp=now + 300,
        )
        token = jwt.encode(claims | overrides, signer, algorithm="RS256", headers={"kid": "scheduler"})
        return {"Authorization": "Bearer " + token}

    return sign


@pytest.mark.parametrize(
    "claims",
    [
        {"repository_id": "9"},
        {"workflow_ref": "other.yml"},
        {"event_name": "pull_request"},
        {"ref": "refs/heads/dev"},
        {"aud": "elsewhere"},
        {"iss": "other"},
        {"exp": 1},
    ],
)
def test_reject_wrong_identity(client, identity, claims):
    assert client.post(URL, headers=identity(**claims)).status_code == 401


def test_identity_has_no_operations_access(client, identity, monkeypatch):
    assert client.post(URL).status_code == 401
    assert client.post(URL, headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert client.post("/api/cron/tick", headers=identity()).status_code == 401
    assert client.get("/api/ops/brands", headers=identity()).status_code == 401
    monkeypatch.setenv("VERCEL_ENV", "preview")
    assert client.post(URL, headers=identity()).status_code == 404


def test_overlapping_ticks_only_remind_once_then_escalate(client, identity, fake, tenant_key, clock, sf):
    cid, _ = start(client, tenant_key, seed_ndr(fake, tenant_key)["awb"])
    clock.advance(minutes=31)
    headers = identity()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: client.post(URL, headers=headers).json(), range(2)))
    assert sum(t["followups"] for t in results) == 1
    clock.advance(minutes=61)
    assert client.post(URL, headers=identity(event_name="workflow_dispatch")).json()["followups"] == 1
    with sf() as db:
        assert db.get(Conversation, cid).state == "escalated"
        assert (
            len(
                db.scalars(
                    select(Message).where(Message.conversation_id == cid, Message.template == "reminder")
                ).all()
            )
            == 1
        )


def test_budget_includes_reminders(engine, clock, monkeypatch):
    def slow_reminders():
        clock.advance(seconds=41)
        return 1

    monkeypatch.setattr(engine, "followups", slow_reminders)
    monkeypatch.setattr(engine.runner, "run_once", lambda: pytest.fail("late write"))
    monkeypatch.setattr(engine.alerts, "deliver", lambda **kw: pytest.fail("late notification"))
    assert engine.maintain(budget_s=40) == {"actions": 0, "followups": 1, "answers": 0, "notices": 0}


def test_worker_isolates_unavailable_writes(engine, monkeypatch, caplog):
    from relay.worker import process_due

    def failed():
        raise RuntimeError("synthetic personal information")

    monkeypatch.setattr(engine, "followups", lambda: 1)
    monkeypatch.setattr(engine.runner, "run_due", failed)
    monkeypatch.setattr(engine.alerts, "deliver", lambda: 2)
    assert process_due(engine) == 3
    assert "writes failed" in caplog.text
    assert "synthetic personal information" not in caplog.text


def test_worker_and_scheduled_pass_clear_a_backlog_without_duplicate_contact(
    make_app, settings, fake, tenant_key, engine, clock, sf,
):
    """A late schedule can coincide with a second timer and an open desk."""
    from fastapi.testclient import TestClient

    from relay.ops import background
    from relay.worker import process_due

    with TestClient(make_app(settings, cron_secret="test-cron-secret")) as client:
        cases = []
        for i in range(10):
            ndr = seed_ndr(fake, tenant_key, language="en", phone=f"9000000{i:03}")
            cid, _ = start(client, tenant_key, ndr["awb"])
            cases.append(cid)
        stopped = cases.pop()
        engine.handle_customer_message(stopped, "STOP")
        clock.advance(minutes=126)
        assert client.get("/healthz").json()["background"]["overdue"]["reminders"] == 9

        def run(i):
            if i == 0:
                process_due(engine)
            elif i == 1:
                background.run(engine, max_actions=5, budget_s=5)
            else:
                response = client.post("/api/cron/tick", headers={"Authorization": "Bearer test-cron-secret"})
                assert response.status_code == 200

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(run, range(4)))
            assert not client.get("/healthz").json()["background"]["behind"]
            clock.advance(minutes=61)
            list(pool.map(run, range(4)))

    with sf() as db:
        reminded = db.scalars(select(Message.conversation_id).where(Message.template == "reminder")).all()
        assert sorted(reminded) == sorted(cases)
        assert all(db.get(Conversation, cid).escalation_reason == "no_reply" for cid in cases)
        assert db.get(Conversation, stopped).opted_out
