"""Maintenance without a resident worker (serverless hosting such as Vercel).

Locally `python -m relay.worker` advances due writes and silence follow-ups.
A serverless deployment has no background process, so the same work runs from:
1. the start of each customer turn (that conversation's unconfirmed writes);
2. GET/POST /api/cron/tick, called by Vercel Cron with CRON_SECRET, or by an
   operator or uptime pinger with OPS_TOKEN;
3. a throttled pass while the operations desk is open (see Piggyback).
Every path uses the same leased claims, so concurrent passes cannot double-send.
"""

from __future__ import annotations

import hmac
import logging
import threading
import time

from fastapi import APIRouter, Depends, Header, HTTPException

from relay.api.deps import get_engine
from relay.conversation.engine import Engine

log = logging.getLogger("relay.maintenance")
router = APIRouter(tags=["maintenance"])

TICK_MAX_ACTIONS = 25
TICK_BUDGET_S = 40.0  # stays inside the 60 s function limit set in vercel.json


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
    return engine.maintain(max_actions=TICK_MAX_ACTIONS, budget_s=TICK_BUDGET_S)


class Piggyback:
    """At most one small maintenance pass per interval per process, run while
    an operator's desk is polling. Failures are logged by type only."""

    def __init__(self, interval_s: float = 20.0, *, max_actions: int = 5, budget_s: float = 8.0):
        self.interval_s = interval_s
        self.max_actions = max_actions
        self.budget_s = budget_s
        self._next = 0.0
        self._lock = threading.Lock()

    def maybe_run(self, engine: Engine) -> bool:
        now = time.monotonic()
        with self._lock:
            if now < self._next:
                return False
            self._next = now + self.interval_s
        try:
            engine.maintain(max_actions=self.max_actions, budget_s=self.budget_s)
        except Exception as exc:  # never break the desk poll
            log.warning("piggyback maintenance failed: %s", type(exc).__name__)
        return True
