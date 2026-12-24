"""Opt-in speech for the private customer chat. Only audio, the reply text and
a locale leave Relay; never the AWB, the conversation id or a phone number.

Two providers, both off by default:
- Sarvam directly (RELAY_SARVAM_SPEECH=true and a server-side SARVAM_API_KEY):
  speech-to-text with saaras:v4 (language auto-detection, WebM or Ogg) and
  text-to-speech of the latest reply with bulbul:v3. This is the speech stack
  of the AI Calling Agent, run inside Relay with Relay's own key.
- The AI Calling Agent's narrow /relay/transcribe service
  (RELAY_CALLING_AGENT_ENABLED=true and a RELAY_VOICE_TOKEN of 32+ characters
  shared with the agent): WebM transcription in English, Hindi or Tamil.

A transcript only fills the customer's draft. Nothing is sent until the
customer reviews it and presses Send, so speech never triggers a write.
"""

from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from relay.api.deps import get_engine
from relay.api.routes.chat import require_chat
from relay.conversation import spoken
from relay.conversation.engine import Engine
from relay.core.privacy import local_voice_only
from relay.db.models import Conversation, Message
from relay.integrations.sarvam.client import SarvamClient, SarvamError, UsageHook
from relay.integrations.sarvam.languages import LANGUAGES, script_language, speaks, to_sarvam
from relay.ops.usage import meter

router = APIRouter()
DEFAULT_AGENT_URL = "https://broukrutha-voice-agent.vercel.app/relay/transcribe"
MAX_AUDIO = 1_000_000
SPEAK_MIN_INTERVAL_S = 2.0
AGENT_TYPES = {"audio/webm"}
SARVAM_TYPES = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/wav": "wav", "audio/x-wav": "wav"}
HEARD = Literal["auto", "en-IN", "hi-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "mr-IN", "gu-IN", "bn-IN", "pa-IN", "or-IN", "od-IN", "ur-IN", "as-IN"]
AGENT_LOCALES = {"en-IN", "hi-IN", "ta-IN"}
UNAVAILABLE = "Voice transcription unavailable. Type your reply."


def agent_url() -> str | None:
    url = os.getenv("RELAY_CALLING_AGENT_URL") or DEFAULT_AGENT_URL
    return url if url.startswith("https://") else None


def _on(name: str) -> bool:
    # Same spellings as every other switch: 1, true, yes or on, any case.
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def agent_enabled() -> bool:
    return (
        _on("RELAY_CALLING_AGENT_ENABLED")
        and len(os.getenv("RELAY_VOICE_TOKEN", "")) >= 32
        and agent_url() is not None
    )


def sarvam_enabled(engine: Engine) -> bool:
    return _on("RELAY_SARVAM_SPEECH") and bool(engine.settings.sarvam_api_key)


def enabled(engine: Engine | None = None) -> bool:
    """Voice-note transcription is available through at least one provider."""
    return agent_enabled() or (engine is not None and sarvam_enabled(engine))


def voice_options(session: Session, engine: Engine, conv: Conversation) -> dict[str, bool]:
    """Which speech service this chat has. In a demo, notes use the browser's own speech and calls Relay's, up to a limit."""
    real = conv.channel == "chat" and not conv.opted_out
    return {
        "calling_agent": real and enabled(engine) and not conv.human_takeover and not engine.calls.private(conv),
        "server_voice": real and sarvam_enabled(engine) and speaks(conv.language),
        "call_voice": not conv.opted_out and sarvam_enabled(engine) and engine.calls.speech_left(session, conv),
    }


def sarvam(engine: Engine, on_usage: UsageHook | None = None) -> SarvamClient:
    s = engine.settings
    return SarvamClient(
        s.sarvam_api_key,
        base_url=s.sarvam_base_url,
        transport=engine.speech_transport,
        timeout=max(s.sarvam_timeout_s, 15.0),
        on_usage=on_usage,
    )


def _open_chat(engine: Engine, cid: str, *, allow_takeover: bool = False) -> Conversation:
    with engine.sf() as db:
        conv = db.get(Conversation, cid)
        if not conv or conv.channel != "chat" or conv.opted_out or (conv.human_takeover and not allow_takeover):
            raise HTTPException(403)
        db.expunge(conv)
        return conv


async def read_audio(request: Request) -> bytes:
    audio = bytearray()
    async for chunk in request.stream():
        if len(audio) + len(chunk) > MAX_AUDIO:
            raise HTTPException(413)
        audio.extend(chunk)
    if not audio:
        raise HTTPException(422)
    return bytes(audio)


def _clean_transcript(text: object) -> str:
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise ValueError("empty or oversized transcript")
    return text.strip()


@router.post("/api/chat/{cid}/transcribe", dependencies=[Depends(require_chat)])
async def transcribe(
    cid: str,
    request: Request,
    language: HEARD = "auto",
    engine: Engine = Depends(get_engine),
):
    direct, agent = sarvam_enabled(engine), agent_enabled()
    if not (direct or agent):
        raise HTTPException(404)
    if language == "or-IN":  # what browsers call Odia
        language = "od-IN"
    conv = _open_chat(engine, cid)
    if engine.calls.private(conv):  # an address is typed, never sent to a speech service
        raise HTTPException(409, detail="Type the address, so that it stays private.")
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type not in (SARVAM_TYPES if direct else AGENT_TYPES):
        raise HTTPException(415)
    audio = await read_audio(request)

    if direct:
        def run() -> str:
            with sarvam(engine) as client:
                code = "unknown" if language == "auto" else language
                return client.transcribe(audio, audio_codec=SARVAM_TYPES[content_type], language_code=code).text

        try:
            text = _clean_transcript(await run_in_threadpool(run))
        except (SarvamError, ValueError):
            raise HTTPException(503, UNAVAILABLE) from None
        return JSONResponse({"text": text}, headers={"Cache-Control": "no-store"})

    # The agent accepts only English, Hindi or Tamil: "auto" uses the chat's language.
    locale = to_sarvam(conv.language) if language == "auto" else language
    if locale not in AGENT_LOCALES:
        raise HTTPException(503, UNAVAILABLE)
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as client:
            response = await client.post(
                agent_url(),
                params={"language": locale},
                content=audio,
                headers={
                    "Authorization": "Bearer " + os.environ["RELAY_VOICE_TOKEN"],
                    "Content-Type": "audio/webm",
                },
            )
            text = _clean_transcript(response.raise_for_status().json()["text"])
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(503, UNAVAILABLE) from None
    return JSONResponse({"text": text}, headers={"Cache-Control": "no-store"})


# -- text-to-speech of the latest reply --------------------------------------
def spoken_locale(text: str, language: str | None = None) -> str | None:
    """The voice for a reply, or None when Sarvam has none for its language."""
    script = script_language(text)
    if script is None:
        return "en-IN"  # Roman Hinglish reads better with the Indian English voice
    # Marathi and Assamese share a script with Hindi and Bengali: trust the reply's own language.
    known = language if language in LANGUAGES and LANGUAGES[language].script == LANGUAGES[script].script else script
    return to_sarvam(known) if speaks(known) else None


class _AudioCache:
    """Small per-process cache, so replaying a reply is not paid for twice, and
    a per-conversation interval that stops the endpoint being used as a free
    speech service."""

    def __init__(self, size: int = 64):
        self.size = size
        self.items: OrderedDict[int, bytes] = OrderedDict()
        self.last: dict[str, float] = {}
        self.lock = threading.Lock()

    def get(self, message_id: int) -> bytes | None:
        with self.lock:
            audio = self.items.get(message_id)
            if audio is not None:
                self.items.move_to_end(message_id)
            return audio

    def put(self, message_id: int, audio: bytes) -> None:
        with self.lock:
            self.items[message_id] = audio
            while len(self.items) > self.size:
                self.items.popitem(last=False)

    def throttled(self, cid: str) -> bool:
        now = time.monotonic()
        with self.lock:
            if now - self.last.get(cid, -1e9) < SPEAK_MIN_INTERVAL_S:
                return True
            self.last[cid] = now
            if len(self.last) > 10_000:
                self.last.clear()
            return False


CACHE = _AudioCache()


@router.post("/api/chat/{cid}/speak", dependencies=[Depends(require_chat)])
async def speak(cid: str, engine: Engine = Depends(get_engine)):
    """Speak the latest bot or desk reply. The text comes from the database,
    never from the browser."""
    if not sarvam_enabled(engine):
        raise HTTPException(404)
    conv = _open_chat(engine, cid, allow_takeover=True)
    with engine.sf() as db:
        latest = db.execute(
            select(Message.id, Message.text, Message.language, Message.actor, Message.template)
            .where(Message.conversation_id == cid, Message.actor.in_(("bot", "agent")))
            .order_by(Message.id.desc())
            .limit(1)
        ).first()
    if latest is None:
        raise HTTPException(404, "No reply to read yet.")
    if local_voice_only(latest.actor, latest.template, latest.text):
        raise HTTPException(403, "This reply can only be read on the device.")
    audio = CACHE.get(latest.id)
    if audio is None:
        if CACHE.throttled(cid):
            raise HTTPException(429, "Please wait a moment.")
        text = spoken.plain(latest.text)
        voice = spoken_locale(text, latest.language)
        if voice is None:
            raise HTTPException(404, "No voice for this language yet.")

        def run() -> bytes:
            with sarvam(engine, on_usage=meter(engine, conv.tenant_id, cid)) as client:
                return client.synthesize(text, language_code=voice)

        try:
            audio = await run_in_threadpool(run)
        except SarvamError:
            raise HTTPException(503, "Playback unavailable.") from None
        if not audio:
            raise HTTPException(503, "Playback unavailable.")
        CACHE.put(latest.id, audio)
    return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})
