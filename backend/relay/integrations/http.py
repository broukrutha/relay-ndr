"""A request with one limit for the whole answer."""

from __future__ import annotations

import time
from typing import Any

import httpx


def post(client: httpx.Client, path: str, seconds: float, **kwargs: Any) -> httpx.Response:
    """httpx limits each wait. An answer that trickles in needs a limit of its
    own, or it would hold the customer for as long as it likes."""
    began, content = time.perf_counter(), bytearray()
    with client.stream("POST", path, **kwargs) as answer:
        for part in answer.iter_bytes():
            content += part
            if time.perf_counter() - began > seconds:
                raise httpx.ReadTimeout("the whole answer took too long")
    # Not every header: "content-encoding" is no longer true of the content.
    kept = {name: answer.headers[name] for name in ("retry-after",) if name in answer.headers}
    return httpx.Response(answer.status_code, headers=kept, content=bytes(content))
