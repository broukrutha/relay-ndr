"""HTTP client for the Sarvam AI API.

Request and response fields follow the official `sarvamai` Python SDK
(v0.1.52, generated from Sarvam's OpenAPI spec): base URL
https://api.sarvam.ai, header `api-subscription-key`.

Endpoints used:
  POST /v1/chat/completions   sarvam-105b (OpenAI-style messages, response_format)
  POST /translate             sarvam-translate:v1 (22 languages) | mayura:v1
  POST /text-lid              language + script identification
  POST /transliterate         script conversion
  POST /speech-to-text        saaras:v3 | saaras:v4 (multipart)
  POST /text-to-speech        bulbul:v3 | bulbul:v4-flash (base64 audio)

Live behaviour is NOT verified from this repository yet (no key in the
build environment); tests run against relay.simulators.fakesarvam.

Errors say what the caller may assume:
- SarvamNotConfigured: no key; use the offline path.
- SarvamUnavailable:   timeout, connection error, 429 or 5xx; safe to fall back.
- SarvamRejected:      4xx; the request itself is wrong, do not retry unchanged.
Exception messages never include request text, audio or keys.
"""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

DEFAULT_BASE_URL = "https://api.sarvam.ai"
CHAT_MODEL = "sarvam-105b"
TRANSLATE_MODEL = "sarvam-translate:v1"
STT_MODEL = "saaras:v4"
TTS_MODEL = "bulbul:v3"
TTS_SPEAKER = "shubh"


class SarvamError(Exception):
    pass


class SarvamNotConfigured(SarvamError):
    pass


class SarvamUnavailable(SarvamError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code  # None: no answer at all


class SarvamRejected(SarvamError):
    def __init__(self, status_code: int, code: str | None = None):
        super().__init__(f"Sarvam rejected the request with HTTP {status_code} ({code or 'no code'})")
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True)
class Usage:
    operation: str  # chat | translate | lid | transliterate | stt | tts
    units: float
    unit: str  # tokens | chars | seconds
    latency_ms: int


@dataclass(frozen=True)
class ChatResult:
    text: str
    prompt_tokens: int
    completion_tokens: int


@dataclass(frozen=True)
class Transcript:
    text: str
    language_code: str | None
    language_probability: float | None


@dataclass(frozen=True)
class DetectedLanguage:
    language_code: str | None
    script_code: str | None


UsageHook = Callable[[Usage], None]


def _error_code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    if isinstance(body, dict):
        err = body.get("error") or body.get("detail") or body.get("code")
        if isinstance(err, dict):
            err = err.get("code") or err.get("message")
        return str(err)[:60] if err else None
    return None


class SarvamClient:
    def __init__(
        self,
        api_key: str | None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 15.0,  # for the whole answer
        on_usage: UsageHook | None = None,
    ):
        if not api_key:
            raise SarvamNotConfigured("SARVAM_API_KEY is not set")
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"api-subscription-key": api_key, "Accept": "application/json"},
            timeout=httpx.Timeout(timeout, connect=min(timeout, 5.0)),
            transport=transport,
        )
        self._timeout = timeout
        self._on_usage = on_usage

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> SarvamClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- transport ---------------------------------------------------------
    def _post(self, path: str, operation: str, **kwargs: Any) -> tuple[dict[str, Any], int]:
        started = time.perf_counter()
        content = bytearray()
        try:
            with self._client.stream("POST", path, **kwargs) as answer:
                for part in answer.iter_bytes():
                    content += part
                    # httpx limits each wait; an answer that trickles in needs a limit of its own.
                    if time.perf_counter() - started > self._timeout:
                        raise SarvamUnavailable(f"{operation}: too slow")
        except httpx.TransportError as exc:
            raise SarvamUnavailable(f"{operation}: {type(exc).__name__}") from None
        response = httpx.Response(answer.status_code, content=bytes(content))
        latency = int((time.perf_counter() - started) * 1000)
        if response.status_code == 429 or response.status_code >= 500:
            raise SarvamUnavailable(f"{operation}: HTTP {response.status_code}", response.status_code)
        if response.status_code >= 400:
            raise SarvamRejected(response.status_code, _error_code(response))
        try:
            body = response.json()
        except ValueError:
            raise SarvamUnavailable(f"{operation}: response was not JSON") from None
        return (body if isinstance(body, dict) else {}), latency

    def _meter(self, operation: str, units: float, unit: str, latency_ms: int) -> None:
        if self._on_usage:
            self._on_usage(Usage(operation, units, unit, latency_ms))

    # -- text --------------------------------------------------------------
    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str = CHAT_MODEL,
        temperature: float = 0.0,
        max_tokens: int = 400,
        json_schema: dict[str, Any] | None = None,
        reasoning_effort: str | None = "low",
    ) -> ChatResult:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "reasoning_effort": reasoning_effort,  # null turns reasoning off; left out, it is on
        }
        if json_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": json_schema.get("title", "result"), "schema": json_schema, "strict": True},
            }
        body, latency = self._post("/v1/chat/completions", "chat", json=payload)
        choices = body.get("choices") or [{}]
        text = str(((choices[0] or {}).get("message") or {}).get("content") or "")
        usage = body.get("usage") or {}
        prompt, completion = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
        self._meter("chat", prompt + completion, "tokens", latency)
        return ChatResult(text=text, prompt_tokens=prompt, completion_tokens=completion)

    def translate(
        self,
        text: str,
        *,
        source: str,
        target: str,
        model: str = TRANSLATE_MODEL,
        mode: str | None = None,
        output_script: str | None = None,
        numerals_format: str = "international",
        speaker_gender: str | None = None,
    ) -> str:
        payload: dict[str, Any] = {
            "input": text,
            "source_language_code": source,
            "target_language_code": target,
            "model": model,
            "numerals_format": numerals_format,
        }
        if mode:
            payload["mode"] = mode
        if output_script:
            payload["output_script"] = output_script
        if speaker_gender:
            payload["speaker_gender"] = speaker_gender
        body, latency = self._post("/translate", "translate", json=payload)
        self._meter("translate", len(text), "chars", latency)
        return str(body.get("translated_text") or "")

    def identify_language(self, text: str) -> DetectedLanguage:
        body, latency = self._post("/text-lid", "lid", json={"input": text})
        self._meter("lid", len(text), "chars", latency)
        return DetectedLanguage(body.get("language_code"), body.get("script_code"))

    def transliterate(self, text: str, *, source: str, target: str) -> str:
        payload = {"input": text, "source_language_code": source, "target_language_code": target}
        body, latency = self._post("/transliterate", "transliterate", json=payload)
        self._meter("transliterate", len(text), "chars", latency)
        return str(body.get("transliterated_text") or "")

    # -- speech ------------------------------------------------------------
    def transcribe(
        self,
        audio: bytes,
        *,
        audio_codec: str = "wav",
        language_code: str = "unknown",
        model: str = STT_MODEL,
        mode: str = "transcribe",
        duration_s: float | None = None,
    ) -> Transcript:
        data = {"model": model, "mode": mode, "language_code": language_code, "input_audio_codec": audio_codec}
        files = {"file": (f"audio.{audio_codec}", audio, f"audio/{audio_codec}")}
        body, latency = self._post("/speech-to-text", "stt", data=data, files=files)
        self._meter("stt", duration_s or 0.0, "seconds", latency)
        prob = body.get("language_probability")
        return Transcript(
            text=str(body.get("transcript") or "").strip(),
            language_code=body.get("language_code"),
            language_probability=float(prob) if prob is not None else None,
        )

    def synthesize(
        self,
        text: str,
        *,
        language_code: str,
        speaker: str = TTS_SPEAKER,
        model: str = TTS_MODEL,
        sample_rate: int = 22050,
        codec: str = "wav",
        pace: float = 1.0,
    ) -> bytes:
        payload = {
            "text": text,
            "language_code": language_code,
            "speaker": speaker,
            "model": model,
            "speech_sample_rate": sample_rate,
            "output_audio_codec": codec,
            "pace": pace,
        }
        body, latency = self._post("/text-to-speech", "tts", json=payload)
        self._meter("tts", len(text), "chars", latency)
        audios = body.get("audios") or []
        return base64.b64decode(audios[0]) if audios and audios[0] else b""


def parse_json_object(text: str) -> dict[str, Any] | None:
    """Parse a model's JSON answer, tolerating code fences and leading prose."""
    cleaned = text.strip()
    if "<think>" in cleaned:
        cleaned = cleaned.split("</think>")[-1].strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        cleaned = cleaned[cleaned.find("{"):] if "{" in cleaned else cleaned
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        value = json.loads(cleaned[start : end + 1])
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
