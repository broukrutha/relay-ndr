"""Deterministic stand-in for the Sarvam API, for offline tests and demos.

It is NOT Sarvam. It returns canned, clearly synthetic answers so the
plumbing (requests, PII masking, fallbacks, metering) can be tested without
a key. Every request is recorded so tests can assert that no customer data
ever reached the provider.

- /text-lid            script detection (Unicode blocks); Latin text -> en-IN
- /translate           phrasebook lookup; unknown text -> "[{target}] {input}"
- /transliterate       echoes the input
- /v1/chat/completions next queued reply (tests queue JSON), else "{}"
- /speech-to-text      transcript registered for the exact audio bytes
- /text-to-speech      base64 of b"FAKEWAV:" + language + text bytes
"""

from __future__ import annotations

import base64
import hashlib
import json
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import httpx

from relay.integrations.sarvam.languages import script_language, to_sarvam


@dataclass
class RecordedCall:
    path: str
    body: dict[str, Any]


@dataclass
class FakeSarvam:
    phrasebook: dict[tuple[str, str], str] = field(default_factory=dict)  # (text, target) -> translation
    transcripts: dict[tuple[str, str], tuple[str, str]] = field(default_factory=dict)  # (sha256(audio), asked) -> (text, lang)
    chat_replies: deque = field(default_factory=deque)
    calls: list[RecordedCall] = field(default_factory=list)
    fail_with: int | None = None  # force an HTTP status for every call (e.g. 503)
    withdrawn: set[str] = field(default_factory=set)  # voice models it refuses

    def add_transcript(self, audio: bytes, text: str, language_code: str, *, asked: str = "") -> None:
        """`asked`: only when the request names this language, or "unknown"."""
        self.transcripts[hashlib.sha256(audio).hexdigest(), asked] = (text, language_code)

    def queue_chat(self, reply: dict[str, Any] | str) -> None:
        self.chat_replies.append(reply if isinstance(reply, str) else json.dumps(reply))

    def sent_text(self) -> str:
        """Everything sent to the provider, for PII-leak assertions."""
        return "\n".join(json.dumps(c.body, ensure_ascii=False) for c in self.calls)

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def _handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.headers.get("api-subscription-key") in (None, ""):
            return httpx.Response(403, json={"error": {"code": "invalid_api_key"}})
        if path == "/speech-to-text":
            body: dict[str, Any] = {"multipart": True, "language_code": _multipart(request, "language_code").decode()}
            audio = _multipart(request, "file")
        else:
            body = json.loads(request.content or b"{}")
            audio = b""
        self.calls.append(RecordedCall(path, body))
        if self.fail_with:
            return httpx.Response(self.fail_with, json={"error": {"code": "fake_failure"}})

        if path == "/text-lid":
            tag = script_language(body.get("input", ""))
            return httpx.Response(200, json={"request_id": "fake", "language_code": to_sarvam(tag or "en"),
                                             "script_code": None})
        if path == "/translate":
            key = (body.get("input", ""), body.get("target_language_code", ""))
            text = self.phrasebook.get(key, f"[{key[1]}] {key[0]}")
            return httpx.Response(200, json={"request_id": "fake", "translated_text": text,
                                             "source_language_code": body.get("source_language_code")})
        if path == "/transliterate":
            return httpx.Response(200, json={"request_id": "fake", "transliterated_text": body.get("input", "")})
        if path == "/v1/chat/completions":
            content = self.chat_replies.popleft() if self.chat_replies else "{}"
            return httpx.Response(200, json={
                "id": "fake", "object": "chat.completion", "created": 0, "model": body.get("model"),
                "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            })
        if path == "/speech-to-text":
            heard = hashlib.sha256(audio).hexdigest()
            text, lang = self.transcripts.get((heard, body["language_code"])) or self.transcripts.get((heard, "")) or ("", "en-IN")
            return httpx.Response(200, json={"request_id": "fake", "transcript": text, "language_code": lang,
                                             "language_probability": 0.99})
        if path == "/text-to-speech":
            if body.get("model") in self.withdrawn:
                return httpx.Response(400, json={"error": {"code": "invalid_request_error"}})
            audio_out = b"FAKEWAV:" + body.get("language_code", "").encode() + b":" + body.get("text", "").encode()
            return httpx.Response(200, json={"request_id": "fake", "audios": [base64.b64encode(audio_out).decode()]})
        return httpx.Response(404, json={"error": {"code": "not_found"}})


def _multipart(request: httpx.Request, name: str) -> bytes:
    """Extract one part of a multipart body (enough for httpx-built requests)."""
    content_type = request.headers.get("content-type", "")
    if "boundary=" not in content_type:
        return b""
    boundary = content_type.split("boundary=")[1].encode()
    for part in request.content.split(b"--" + boundary):
        if f'name="{name}"'.encode() in part:
            return part.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0]
    return b""
