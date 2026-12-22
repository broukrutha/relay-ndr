"""Opt-in, authenticated voice notes. Only audio and locale leave Relay."""

import os
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from relay.api.deps import get_engine
from relay.api.routes.desk import require_chat
from relay.conversation.engine import Engine
from relay.db.models import Conversation

router = APIRouter()
ENDPOINT = "https://broukrutha-voice-agent.vercel.app/relay/transcribe"


def enabled():
    return (
        os.getenv("RELAY_CALLING_AGENT_ENABLED") == "true" and len(os.getenv("RELAY_VOICE_TOKEN", "")) >= 32
    )


@router.post("/api/chat/{cid}/transcribe", dependencies=[Depends(require_chat)])
async def transcribe(
    cid: str,
    request: Request,
    language: Literal["en-IN", "hi-IN", "ta-IN"],
    engine: Engine = Depends(get_engine),
):
    if not enabled():
        raise HTTPException(404)
    with engine.sf() as db:
        conv = db.get(Conversation, cid)
        if not conv or conv.channel != "chat" or conv.opted_out or conv.human_takeover:
            raise HTTPException(403)
    if request.headers.get("content-type", "").split(";")[0] != "audio/webm":
        raise HTTPException(415)
    audio = bytearray()
    async for chunk in request.stream():
        if len(audio) + len(chunk) > 1000000:
            raise HTTPException(413)
        audio.extend(chunk)
    if not audio:
        raise HTTPException(422)
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as client:
            response = await client.post(
                ENDPOINT,
                params={"language": language},
                content=bytes(audio),
                headers={
                    "Authorization": "Bearer " + os.environ["RELAY_VOICE_TOKEN"],
                    "Content-Type": "audio/webm",
                },
            )
            text = response.raise_for_status().json()["text"]
            if not isinstance(text, str) or not text.strip() or len(text) > 4000:
                raise ValueError()
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(503, "Voice transcription unavailable. Type your reply.") from None
    return JSONResponse({"text": text}, headers={"Cache-Control": "no-store"})
