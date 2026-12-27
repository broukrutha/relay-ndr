"""Delayed wake-ups for serverless deployments. PostgreSQL owns the work.

Messages contain only a time bucket. A duplicate, late or out-of-date wake
simply checks what is due now. No auth token or customer input enters the queue.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
from contextlib import nullcontext
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from relay.conversation.calls import LOST, RING
from relay.db.models import Action, Call, Conversation, Heartbeat
from relay.ops import background
from relay.writeback.runner import CLAIMABLE

log = logging.getLogger("relay.wakeups")
TOPIC = "relay-due"
BUCKET = 30
MAX_DELAY = 12 * 60 * 60
TOKEN = "x-vercel-oidc-token"


def enabled() -> bool:
    return os.getenv("VERCEL_ENV") == "production" and os.getenv("RELAY_DELAYED_WORK") == "true"


def next_due(session) -> datetime | None:
    """One round trip for the earliest reminder, handoff, call or outbox retry."""
    retry = func.greatest(func.coalesce(Action.next_attempt_at, Action.created_at), Action.lease_expires_at)
    candidates = (
        select(func.min(Conversation.followup_due_at)),
        select(func.min(retry)).where(Action.status.in_(CLAIMABLE), Action.escalated.is_(False)),
        select(func.min(Call.rang_at) + RING).where(Call.status == "ringing"),
        select(func.min(Call.alive_at) + LOST).where(Call.status == "live"),
    )
    return session.scalar(select(func.least(*(q.scalar_subquery() for q in candidates))))


def _next(engine):
    with engine.sf() as session:
        return next_due(session)


def _mark(engine, what):
    now = engine.clock.now()
    note = insert(Heartbeat).values(name="queue_" + what, at=now)
    with engine.sf.begin() as db:
        db.execute(note.on_conflict_do_update(index_elements=["name"], set_={"at": now}, where=Heartbeat.at < now))


def status(db, now):
    result = {"enabled": enabled()}
    times = dict(db.execute(select(Heartbeat.name, Heartbeat.at).where(Heartbeat.name.startswith("queue_"))).all())
    for what in ("publish", "delivery", "failure"):
        at = times.get("queue_" + what)
        result["last_" + what + "_s"] = max(0, round((now - at).total_seconds())) if at else None
    return result


def _permission(scope):
    """Vercel hands the token for its queue over as a header of each request, never as a setting.
    The queue package looks for it in a context of its own, which holds it for this publish only."""
    token = dict((scope or {}).get("headers", [])).get(TOKEN.encode())
    if not token:
        return nullcontext()  # a delivery from the queue brings its own
    from vercel.headers import HeadersContext

    return HeadersContext({TOKEN: token.decode("latin-1")}).use()


async def _send(*args, **kwargs):
    from vercel.queue import send

    return await send(*args, **kwargs)


async def schedule(engine) -> bool:
    due = await asyncio.to_thread(_next, engine)
    if due is None:
        return False
    now = engine.clock.now().timestamp()
    when = min(max(due.timestamp(), now + 5), now + MAX_DELAY)
    bucket = math.ceil(when / BUCKET) * BUCKET
    await asyncio.wait_for(_send(
        TOPIC, {"wake": bucket}, delay=math.ceil(bucket - now),
        retention=86400, idempotency_key=f"due-{bucket}",
    ), timeout=4)
    await asyncio.to_thread(_mark, engine, "publish")
    return True


async def after_request(engine, scope=None) -> None:
    # The HTTP response has been sent. A queue outage must never turn a
    # successful customer action into an error. Scheduled maintenance remains.
    try:
        with _permission(scope):
            await schedule(engine)
    except Exception as exc:
        log.warning("Wake-up unavailable: %s", type(exc).__name__)
        try:
            await asyncio.to_thread(_mark, engine, "failure")
        except Exception:
            log.warning("Wake-up health could not be recorded")


async def deliver(engine) -> None:
    # Propagate failures to the queue, which redelivers with backoff.
    await asyncio.to_thread(background.run, engine, max_actions=25, budget_s=35)
    await asyncio.to_thread(_mark, engine, "delivery")
    await schedule(engine)
