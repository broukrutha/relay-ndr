"""One request for everything a page shows, answered when something changes.

The page sends the version of each part it already has. The answer carries
only the parts that differ; when nothing differs the request is held for up to
`wait` seconds and then answered with 204. A version is a hash of the content
itself, so a missed or repeated signal can only cost a look, never show old
data as new.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from contextlib import nullcontext
from hashlib import blake2b
from typing import Any

from fastapi import Request, Response
from fastapi.concurrency import run_in_threadpool
from starlette.background import BackgroundTask

from relay.api.schemas import PresenceInput
from relay.live import presence
from relay.live.pulse import Change, Ear

MAX_WAIT_S = 25.0
Parts = dict[str, Any]


def _json(content: Any) -> bytes:
    return json.dumps(content, ensure_ascii=False, separators=(",", ":"), default=lambda moment: moment.isoformat()).encode()


def pack(parts: Parts, since: str = "") -> bytes | None:
    """The parts that differ from `since`, or None when nothing does."""
    known = dict(piece.split(":", 1) for piece in since.split(",") if ":" in piece)
    versions, changed = [], {}
    for name, content in parts.items():
        version = blake2b(_json(content), digest_size=9).hexdigest()
        versions.append(f"{name}:{version}")
        if known.get(name) != version:
            changed[name] = content
    return _json({"version": ",".join(versions), **changed}) if changed else None


def answer(body: bytes | None) -> Response:
    headers = {"Cache-Control": "no-store"}
    return Response(body, media_type="application/json", headers=headers) if body else Response(status_code=204, headers=headers)


async def follow(
    request: Request,
    build: Callable[[], Parts],
    concerns: Callable[[Change], bool],
    *,
    since: str,
    wait: float,
    arrive: Callable[[], None] | None = None,
) -> Response:
    """`arrive` notes that the page is open. It runs once per request: a held
    request may outlive its page, and must not report it as still open."""
    if arrive:
        await run_in_threadpool(arrive)
    pulse, caretaker = request.app.state.pulse, request.app.state.caretaker
    if wait <= 0:  # a page in the background: look once, and use the visit for due work
        body = await run_in_threadpool(lambda: pack(build(), since))
        if caretaker:
            await run_in_threadpool(caretaker.pass_if_idle)
        return answer(body)
    end = time.monotonic() + min(wait, MAX_WAIT_S)
    with caretaker.on_duty() if caretaker else nullcontext(), pulse.listen(concerns) as ear:
        reply = answer(await _change(request, build, ear, since, end))
    if caretaker:
        reply.background = BackgroundTask(caretaker.finish)
    return reply


async def _change(request: Request, build: Callable[[], Parts], ear: Ear, since: str, end: float) -> bytes | None:
    await ear.wait(2.0)  # the baseline: anything committed after it will be heard
    while True:
        body = await run_in_threadpool(lambda: pack(build(), since))
        if body is not None:
            return body
        while not await ear.wait(max(0.0, min(end - time.monotonic(), 3.0))):
            if time.monotonic() >= end or await request.is_disconnected():
                return None


async def note_presence(request: Request, body: PresenceInput, conversation_id: str, side: presence.Side) -> None:
    engine = request.app.state.engine
    note = presence.typing if body.typing else presence.left if body.left else None
    if note:
        await run_in_threadpool(note, engine.sf, engine.clock, conversation_id, side)
    if body.left and request.app.state.caretaker:
        await request.app.state.caretaker.last_look(conversation_id)
