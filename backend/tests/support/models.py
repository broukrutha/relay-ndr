"""A stand-in for both model companies. Not live evidence."""

from __future__ import annotations

import json
from collections import deque
from typing import Any

import httpx


class Models(httpx.MockTransport):
    """Answers at Groq's and Sarvam's addresses. `queue` holds what is said next:
    a reading, an HTTP status or response, or an exception; when it is empty, "unclear"."""

    HOSTS = {"api.groq.com": "groq", "api.sarvam.ai": "sarvam"}

    def __init__(self) -> None:
        super().__init__(self.handle)
        self.queue: dict[str, deque] = {"groq": deque(), "sarvam": deque()}
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.headers: list[httpx.Headers] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        who, body = self.HOSTS[request.url.host], json.loads(request.content)
        self.calls.append((who, body))
        self.headers.append(request.headers)
        said = self.queue[who].popleft() if self.queue[who] else reading("unclear")
        if isinstance(said, Exception):
            raise said
        if isinstance(said, httpx.Response):
            return said
        if isinstance(said, int):
            return httpx.Response(said, json={"error": {"message": "stand-in"}})
        content = said if isinstance(said, str) else json.dumps(said, ensure_ascii=False)
        return httpx.Response(200, json={
            "choices": [{"message": {"role": "assistant", "content": content, "reasoning": "thinking"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 60, "total_tokens": 1060},
        })

    @property
    def asked(self) -> list[str]:
        return [who for who, _ in self.calls]

    def shown(self, index: int = -1) -> dict[str, Any]:
        """What the model saw besides its instructions."""
        return json.loads(self.calls[index][1]["messages"][1]["content"])


def reading(meaning: str, day: str = "none", slot: str = "none", opening: str = "") -> dict[str, str]:
    return {"meaning": meaning, "day": day, "slot": slot, "opening": opening}
