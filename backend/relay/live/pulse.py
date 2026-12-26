"""One small look at the database for every page that is open on this process.

Pages hold a request open until something they show changes (see updates.py).
Instead of each of them asking the database, one thread asks for all: which
audit events and presence changes are new since the last look, and which
conversations they belong to. It runs only while somebody is listening, so an
idle deployment costs nothing, and it needs nothing beyond PostgreSQL: no
LISTEN/NOTIFY (connection poolers drop it) and no message broker.

Event ids are given out before a transaction commits, so a smaller id can
appear after a larger one. Each look therefore compares the last ids as a set.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

log = logging.getLogger("relay.live")

LAST = 100
_ROWS = f"""
    (SELECT 'e' || id AS mark, conversation_id FROM events ORDER BY id DESC LIMIT {LAST})
    UNION ALL
    SELECT 'p' || conversation_id || changed_at, conversation_id FROM presence
    WHERE changed_at > now() - interval '15 seconds'
"""
LOOK = text(_ROWS)
SAME = text(f"SELECT md5(string_agg(mark, ',' ORDER BY mark)) FROM ({_ROWS}) AS look")  # one line instead of all the rows
OWNERS = text("SELECT id, tenant_id, channel FROM conversations WHERE id = ANY(:ids)")


@dataclass(frozen=True)
class Change:
    conversation_id: str
    tenant_id: str
    channel: str


@dataclass(eq=False)
class Ear:
    """One waiting page."""

    concerns: Callable[[Change], bool]
    loop: asyncio.AbstractEventLoop
    heard: asyncio.Event = field(default_factory=asyncio.Event)

    def wake(self) -> None:
        try:
            self.loop.call_soon_threadsafe(self.heard.set)
        except RuntimeError:  # its request is gone, and the loop with it
            pass

    async def wait(self, seconds: float) -> bool:
        try:
            await asyncio.wait_for(self.heard.wait(), seconds)
        except TimeoutError:
            return False
        self.heard.clear()
        return True


class Pulse:
    def __init__(self, sf: sessionmaker, *, gap_s: float = 0.3, linger_s: float = 5.0):
        self.sf = sf
        self.gap_s = gap_s
        self.linger_s = linger_s
        self._ears: set[Ear] = set()
        self._lock = threading.Lock()
        self._nudge = threading.Event()
        self._running = False
        self._known: set[str] | None = None  # None until the first look has finished
        self._sum: str | None = None  # of the rows in _known, or of slightly older ones

    # -- for pages --------------------------------------------------------------
    @contextmanager
    def listen(self, concerns: Callable[[Change], bool]) -> Iterator[Ear]:
        """Hear every change committed from now on."""
        ear = Ear(concerns, asyncio.get_running_loop())
        with self._lock:
            self._ears.add(ear)
            if not self._running:
                self._running, self._known = True, None
                threading.Thread(target=self._run, name="relay-pulse", daemon=True).start()
            elif self._known is not None:
                ear.wake()  # the last look is the baseline
        try:
            yield ear
        finally:
            with self._lock:
                self._ears.discard(ear)

    def nudge(self) -> None:
        """This process has just committed something: look now."""
        self._nudge.set()

    # -- the thread ---------------------------------------------------------------
    def _run(self) -> None:
        connection = None
        quiet_s = 0.0
        while True:
            try:
                if connection is None:
                    connection = self.sf.kw["bind"].connect().execution_options(isolation_level="AUTOCOMMIT")
                self._look(connection)
            except SQLAlchemyError as exc:
                log.warning("live look failed: %s", type(exc).__name__)
                connection = self._drop(connection)
            self._nudge.wait(self.gap_s)
            self._nudge.clear()
            with self._lock:
                quiet_s = 0.0 if self._ears else quiet_s + self.gap_s
                if quiet_s >= self.linger_s:
                    self._running = False
                    break
        self._drop(connection)

    @staticmethod
    def _drop(connection) -> None:
        try:
            if connection is not None:
                connection.close()
        except SQLAlchemyError:
            pass

    def _look(self, connection) -> None:
        known, total = self._known, connection.scalar(SAME)
        if known is not None and total == self._sum:
            return
        rows = connection.execute(LOOK).all()
        marks = {mark for mark, _ in rows}
        self._sum = total
        if known is None:
            with self._lock:
                self._known = marks
                ears = list(self._ears)
            for ear in ears:  # they were waiting for a baseline
                ear.wake()
            return
        fresh = {cid for mark, cid in rows if mark not in known and cid}
        burst = len(marks - known) >= LAST  # more happened than one look can show
        self._known = marks
        if not fresh and not burst:
            return
        changes = [Change(cid, tenant, channel) for cid, tenant, channel in connection.execute(
            OWNERS, {"ids": list(fresh)}
        )]
        with self._lock:
            ears = list(self._ears)
        for ear in ears:
            if burst or any(ear.concerns(change) for change in changes):
                ear.wake()
