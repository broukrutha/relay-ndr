"""Maintenance without a resident worker (serverless hosting such as Vercel).

Locally `python -m relay.worker` advances due writes and silence follow-ups.
A serverless deployment has no background process, so the same work, and any
notification that is due, runs from:
1. the start of each customer turn (that conversation's unconfirmed writes);
2. GET/POST /api/cron/tick, called by Vercel Cron with CRON_SECRET, or by an
   operator or uptime pinger with OPS_TOKEN;
3. a pass every other second while any desk or chat is open (see live/caretaker.py).
Every path uses the same leased claims, so concurrent passes cannot double-send.
"""

from __future__ import annotations

import hmac
import logging
import time

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.exc import SQLAlchemyError

from relay.api.deps import get_engine
from relay.api.scheduler import authorize_scheduler
from relay.conversation.engine import Engine
from relay.ops import feed, outcomes

log = logging.getLogger("relay.maintenance")
router = APIRouter(tags=["maintenance"])

TICK_MAX_ACTIONS = 25
TICK_BUDGET_S = 40.0  # stays inside the 60 s function limit set in vercel.json


def _pass(engine: Engine) -> dict[str, int]:
    deadline = time.monotonic() + TICK_BUDGET_S
    done = engine.maintain(max_actions=TICK_MAX_ACTIONS, budget_s=TICK_BUDGET_S)
    try:
        feed.forget(engine)
    except SQLAlchemyError as exc:  # somebody is starting a chat from one of them: next time
        log.warning("old imports not removed: %s", type(exc).__name__)
    try:
        outcomes.sweep(engine, deadline=deadline)
    except SQLAlchemyError as exc:
        log.warning("outcomes deferred: %s", type(exc).__name__)
    return done


def _authorise(engine: Engine, authorization: str) -> None:
    accepted = [s for s in (engine.settings.cron_secret, engine.settings.ops_token) if s]
    if not accepted:
        raise HTTPException(status_code=503, detail="maintenance access is not configured")
    supplied = authorization[7:] if authorization.lower().startswith("bearer ") else ""
    matched = False
    for secret in accepted:  # compare against every secret: no early exit
        matched |= hmac.compare_digest(supplied.encode(), secret.encode())
    if not matched:
        raise HTTPException(status_code=401, detail="unauthorised")


@router.api_route("/api/cron/tick", methods=["GET", "POST"])
def tick(authorization: str = Header(default=""), engine: Engine = Depends(get_engine)) -> dict[str, int]:
    _authorise(engine, authorization)
    return _pass(engine)


@router.post("/api/cron/github")
def github_tick(authorization: str = Header(default=""), engine: Engine = Depends(get_engine)) -> dict[str, int]:
    authorize_scheduler(authorization)
    return _pass(engine)
