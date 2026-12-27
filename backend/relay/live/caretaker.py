"""Background work without a resident worker (serverless hosting).

`python -m relay.worker` sends due writes, reminders and notifications. Where
no such process exists, every open page keeps this thread going instead: while
a request is being held, a small maintenance pass runs every other second.
All of it is claimed with leases, so passes in several processes, a cron call
and a worker cannot do the same thing twice.

Such a host pauses the process once its last request is over. A pass paused in
the middle would keep a booking, and the lock on its chat, until the next
visitor comes. So a held request ends only when no pass is under way.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

from fastapi.concurrency import run_in_threadpool

from relay.conversation.engine import Engine
from relay.ops import background

log = logging.getLogger("relay.maintenance")
LAST_LOOK_S = 8.0
FINISH_S = 20.0  # longer than any pass


class Caretaker:
    def __init__(self, engine: Engine, *, gap_s: float = 2.0, max_actions: int = 5, budget_s: float = 8.0):
        self.engine = engine
        self.gap_s = gap_s
        self.max_actions = max_actions
        self.budget_s = budget_s
        self._visitors = 0
        self._running = False
        self._rest_until = 0.0
        self._lock = threading.Lock()
        self._nudge = threading.Event()
        self._between = threading.Event()  # no pass of the thread is under way
        self._between.set()

    @contextmanager
    def on_duty(self) -> Iterator[None]:
        with self._lock:
            self._visitors += 1
            if not self._running:
                self._running = True
                self._between.clear()
                threading.Thread(target=self._run, name="relay-caretaker", daemon=True).start()
        try:
            yield
        finally:
            with self._lock:
                self._visitors -= 1

    async def finish(self) -> None:
        """Runs after the answer has been sent, so nobody waits for it."""
        await run_in_threadpool(self._between.wait, FINISH_S)

    def nudge(self) -> None:
        self._nudge.set()

    def pass_once(self) -> bool:
        try:
            background.run(self.engine, max_actions=self.max_actions, budget_s=self.budget_s)
        except Exception as exc:  # never end the thread; claims are retried after their lease
            log.warning("maintenance pass failed: %s", type(exc).__name__)
            return False
        return True

    def pass_if_idle(self) -> None:
        """For requests that are not held: do the work unless the thread is on it."""
        with self._lock:
            busy = self._running or time.monotonic() < self._rest_until
            self._rest_until = time.monotonic() + self.gap_s * 5
        if not busy:
            self.pass_once()

    async def last_look(self, conversation_id: str) -> None:
        """A page is closing, and nobody else may have one open. What its visit
        started and is due within seconds, such as the alert that this customer
        asked for a person, goes out now instead of with the next visitor."""
        end = time.monotonic() + LAST_LOOK_S
        while True:
            due = await run_in_threadpool(self.engine.due_in, conversation_id)
            if due is None or due > end - time.monotonic():
                return
            await self.pause(max(0.2, due))
            if not await run_in_threadpool(self.pass_once):
                return

    @staticmethod
    async def pause(seconds: float) -> None:
        await asyncio.sleep(seconds)

    def _run(self) -> None:
        while True:
            self.pass_once()
            self._between.set()
            self._nudge.wait(self.gap_s)
            self._nudge.clear()
            with self._lock:
                if self._visitors <= 0:
                    self._running = False
                    return
                self._between.clear()
