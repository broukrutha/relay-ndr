"""Background worker: advances due writes (retries, reconciliation, verification).

Run: python -m relay.worker
Safe to run several copies: claims use row locks with SKIP LOCKED and leases.
"""

from __future__ import annotations

import logging
import signal
import time

from relay.clock import SystemClock
from relay.config import load_settings
from relay.db import make_session_factory
from relay.privacy import configure_logging
from relay.services import build_engine

log = logging.getLogger("relay.worker")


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
    while not stopping:
        try:
            processed = engine.runner.run_due(limit=20)
        except Exception:  # keep the loop alive; the failed claim is retried after its lease
            log.exception("worker iteration failed")
            processed = 0
        time.sleep(0.2 if processed else 1.0)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
