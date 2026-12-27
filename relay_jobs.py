"""Private Vercel subscriber. No public callback route or personal data."""

import asyncio
import os
import sys
from pathlib import Path

from vercel.queue import subscribe

sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))


@subscribe(topic="relay-due", consumer_group="relay-maintenance", retry_after=30, max_attempts=6)
async def advance_due_work(message: dict[str, int]) -> None:
    if os.getenv("VERCEL_ENV") != "production":
        return
    from relay.api.serverless import app
    from relay.ops import wakeups

    if not wakeups.enabled():
        return
    current = await asyncio.to_thread(app._ensure)
    if current is None:
        raise RuntimeError("Relay database not ready")
    await wakeups.deliver(current.state.engine)
