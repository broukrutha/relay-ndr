"""Background worker: due writes (retries, reconciliation, verification),
reminders and notifications.

Run: python -m relay.worker
Safe to run several copies: claims use row locks with SKIP LOCKED and leases.
"""

from __future__ import annotations

import logging
import os
import signal
import time

from relay.bootstrap import build_engine
from relay.core.clock import SystemClock
from relay.core.config import load_settings
from relay.core.privacy import configure_logging
from relay.db.session import make_session_factory
from relay.integrations.tms.client import TmsRateLimited
from relay.ops import outcomes

log = logging.getLogger("relay.worker")


def process_due(engine) -> int:
    """One unavailable subsystem must not starve the other queues or feed polling."""
    processed = 0
    for name, run in (
        ("followups", engine.followups),
        ("writes", engine.runner.run_due),
        ("calls", engine.calls.expire),
        ("answers", lambda: engine.alerts.read_answers(engine._by_mail)),
        ("notifications", engine.alerts.deliver),
    ):
        try:
            processed += run()
        except Exception as exc:
            log.warning("%s failed: %s", name, type(exc).__name__)
    return processed


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    configure_logging()
    settings = load_settings()
    engine = build_engine(settings, make_session_factory(settings.database_url), SystemClock())
    stopping = False

    def stop(*_: object) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("worker %s started", engine.runner.worker_id)
    feed_key = os.getenv("RELAY_POLL_KEY")
    page, due, check_at = 1, 0.0, 0.0
    while not stopping:
        try:
            processed = process_due(engine)
            if feed_key and time.monotonic() >= due:
                due = time.monotonic() + 30
                try:
                    following = engine.poll_page(feed_key, page)
                    page = following or 1
                    due = time.monotonic() + (2.6 if following else 120)
                except TmsRateLimited as exc:
                    due = time.monotonic() + max(exc.retry_after, 1)
            if time.monotonic() >= check_at:
                check_at = time.monotonic() + 20
                outcomes.sweep(engine, limit=1)
        except Exception:  # keep the loop alive; the failed claim is retried after its lease
            log.exception("worker iteration failed")
            processed = 0
        time.sleep(0.2 if processed else 1.0)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
