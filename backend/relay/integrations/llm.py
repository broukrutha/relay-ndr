"""The language models Relay can ask, behind one function.

`ask` sends the same instructions to whichever company is named and returns its
JSON. GROQ_API_KEY brings in Groq, SARVAM_API_KEY brings in Sarvam; with both,
LLM_PROVIDER says who is asked first and the other one stands in for it (see
Settings.language_models). A further company is one more function in ASK.

Exception messages never include request text or keys.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from relay.core.config import Settings
from relay.integrations import http
from relay.integrations.sarvam.client import SarvamClient, SarvamRejected, SarvamUnavailable

# Groq: these keep to a JSON schema by themselves. Any other model is asked for plain JSON.
KEEPS_TO_SCHEMA = ("openai/gpt-oss-20b", "openai/gpt-oss-120b")
# Asking again within a minute is of no use: a wrong key or model, or today's quota is spent.
REFUSED = frozenset({"HTTP 401", "HTTP 402", "HTTP 403", "HTTP 404", "HTTP 429"})
Messages = Sequence[dict[str, str]]


class Failed(Exception):
    """No usable answer. `problem` is safe to store: a status or a kind of error.
    `wait` is how many seconds the company asks Relay to stay away, when it says so."""

    def __init__(self, problem: str, wait: int | None = None):
        super().__init__(problem)
        self.problem = problem
        self.wait = wait


@dataclass(frozen=True)
class Answer:
    data: dict[str, Any]
    tokens: int


def ask(
    settings: Settings, provider: str, messages: Messages, schema: dict[str, Any], *,
    seconds: float, max_tokens: int = 220, transport: httpx.BaseTransport | None = None,
) -> Answer:
    """One JSON object from `provider`, within `seconds`. Raises Failed."""
    text, tokens = ASK[provider](settings, messages, schema, seconds, max_tokens, transport)
    data = json_object(text)
    if data is None:
        raise Failed("no JSON")
    return Answer(data, tokens)


def model_name(settings: Settings, provider: str) -> str:
    return settings.groq_model if provider == "groq" else "sarvam-105b"


def _groq(settings, messages, schema, seconds, max_tokens, transport) -> tuple[str, int]:
    model = settings.groq_model
    body: dict[str, Any] = {"model": model, "messages": list(messages), "temperature": 0.2, "max_completion_tokens": max_tokens}
    asked = dict(body)
    if model in KEEPS_TO_SCHEMA:
        rules = {k: v for k, v in schema.items() if k != "title"}
        # It thinks before it answers, and the thinking counts as tokens too.
        asked |= {
            "reasoning_effort": "low", "max_completion_tokens": max_tokens + 500,
            "response_format": {"type": "json_schema", "json_schema": {"name": schema["title"], "strict": True, "schema": rules}},
        }
    else:
        asked["response_format"] = {"type": "json_object"}
    began = time.perf_counter()
    with httpx.Client(
        base_url=settings.groq_base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {settings.groq_api_key}"},
        timeout=httpx.Timeout(seconds, connect=min(seconds, 2.0)),
        transport=transport,
    ) as client:
        try:
            answer = http.post(client, "/chat/completions", seconds, json=asked)
            if answer.status_code == 400:  # this model does not take one of the settings, or missed the schema
                left = max(0.1, seconds - (time.perf_counter() - began))
                answer = http.post(client, "/chat/completions", left, json=body | {"max_completion_tokens": max_tokens + 500})
        except httpx.TransportError as exc:
            raise Failed("no answer in time" if isinstance(exc, httpx.TimeoutException) else type(exc).__name__) from None
    if answer.status_code != 200:
        raise Failed(f"HTTP {answer.status_code}", _wait(answer) if answer.status_code == 429 else None)
    try:
        data = answer.json()
        said, used = data["choices"][0]["message"].get("content"), data.get("usage") or {}
        return str(said or ""), int(used.get("prompt_tokens") or 0) + int(used.get("completion_tokens") or 0)
    except (ValueError, LookupError, TypeError, AttributeError):
        raise Failed("no JSON") from None


def _wait(answer: httpx.Response) -> int | None:
    """Whole seconds from "retry-after: 7" or "7.66"."""
    try:
        return max(1, math.ceil(float(answer.headers["retry-after"])))
    except (KeyError, ValueError, OverflowError):
        return None


def _sarvam(settings, messages, schema, seconds, max_tokens, transport) -> tuple[str, int]:
    seconds = min(seconds, settings.sarvam_timeout_s)
    try:
        with SarvamClient(settings.sarvam_api_key, base_url=settings.sarvam_base_url, timeout=seconds, transport=transport) as client:
            # Its reasoning is off: a choice from a list, while the customer waits.
            said = client.chat(list(messages), json_schema=schema, reasoning_effort=None, max_tokens=max_tokens)
    except SarvamRejected as exc:
        raise Failed(f"HTTP {exc.status_code}") from None
    except SarvamUnavailable as exc:
        raise Failed(f"HTTP {exc.status_code}" if exc.status_code else "no answer in time") from None
    except (ValueError, LookupError, TypeError, AttributeError) as exc:
        raise Failed(type(exc).__name__) from None
    return said.text, said.prompt_tokens + said.completion_tokens


ASK: dict[str, Callable[..., tuple[str, int]]] = {"groq": _groq, "sarvam": _sarvam}


def json_object(text: str) -> dict[str, Any] | None:
    """The JSON object in a model's answer, also inside a code fence or after its thinking."""
    cleaned = text.rpartition("</think>")[2]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        value = json.loads(cleaned[start : end + 1])
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
