"""Voice calls in the chat page.

The page records one answer at a time and sends it here. Relay turns it into
text, gives the text to the same engine as a typed message and streams back
what to say, sentence by sentence, as one JSON object per line:

    {"call": {...}}                       the call as it stands
    {"heard": "tomorrow evening"}         what was understood
    {"say": "...", "locale": "en-IN", "audio": "<base64 MP3>" | null}
    {"next": "listen" | "type" | "wait" | "end"}

Without audio the page reads the sentence with the device's own voice. Audio is
turned into text and dropped; it is never stored. While an address is being
given or read back, audio is refused: the customer types it instead.
"""

from __future__ import annotations

import base64
import contextlib
import json
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from functools import partial
from math import ceil
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from relay.api.deps import get_engine
from relay.api.routes.calling_agent import read_audio, sarvam, sarvam_enabled
from relay.api.routes.chat import require_chat
from relay.api.schemas import CallTurn, PickedUp, PutDown
from relay.conversation import spoken
from relay.conversation.calls import NoCall, Said, view
from relay.conversation.engine import Engine
from relay.db.models import Call, Conversation
from relay.integrations.sarvam.client import SarvamClient, SarvamError
from relay.integrations.sarvam.languages import speaks, to_sarvam
from relay.ops.usage import meter

router = APIRouter(prefix="/api/chat/{cid}/call", tags=["call"], dependencies=[Depends(require_chat)])

RATE = 16_000  # samples a second, 16 bits, one channel
LONGEST_ANSWER_S = 20
SHORT_S = 2.0  # too short to tell another language by ear
PATIENCE_S = 2.5  # after this, Relay asks for a moment
REF = Query(default=None, pattern=r"^[A-Za-z0-9_-]{8,64}$")


def _wav_seconds(audio: bytes) -> float:
    """Length of a 16 kHz mono recording as the page makes it. Anything else is refused."""
    header = audio[:44]
    well_formed = (
        len(header) == 44
        and header[:4] == b"RIFF"
        and header[8:16] == b"WAVEfmt "
        and header[36:40] == b"data"
        and int.from_bytes(header[20:22], "little") == 1
        and int.from_bytes(header[22:24], "little") == 1
        and int.from_bytes(header[24:28], "little") == RATE
        and int.from_bytes(header[34:36], "little") == 16
    )
    if not well_formed:
        raise HTTPException(415, detail="Send a 16 kHz mono WAV recording.")
    seconds = (len(audio) - 44) / (RATE * 2)
    if seconds > LONGEST_ANSWER_S:
        raise HTTPException(413)
    return seconds


class _Voices:
    """Sentences already said, so "Is there anything else?" is paid for once."""

    def __init__(self, size: int = 300):
        self.size = size
        self.items: OrderedDict[tuple[str, str], bytes] = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key: tuple[str, str]) -> bytes | None:
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
            return self.items.get(key)

    def put(self, key: tuple[str, str], audio: bytes) -> None:
        with self.lock:
            self.items[key] = audio
            while len(self.items) > self.size:
                self.items.popitem(last=False)


VOICES = _Voices()
POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="relay-call")


class _Line:
    """One request in a call: the engine and the speech service behind it."""

    def __init__(self, engine: Engine, cid: str, call_id: str | None = None):
        self.engine, self.cid, self.call_id = engine, cid, call_id
        self.client: SarvamClient | None = None

    def _state(self) -> tuple[dict[str, Any] | None, str, str]:
        with self.engine.sf() as session:
            conv = session.get(Conversation, self.cid)
            call = session.get(Call, self.call_id) if self.call_id else None
            return (view(call) if call else None), conv.language, conv.tenant_id

    def _sarvam(self, tenant_id: str) -> SarvamClient:
        if self.client is None:
            self.client = sarvam(self.engine, on_usage=meter(self.engine, tenant_id, self.cid))
        return self.client

    def _voice(self, client: SarvamClient, text: str, locale: str) -> bytes | None:
        audio = VOICES.get((locale, text))
        if audio is None:
            try:
                audio = client.synthesize(text, language_code=locale, codec="mp3")
            except SarvamError:
                return None
            if audio:
                VOICES.put((locale, text), audio)
        return audio or None

    def _say(self, lines: list[str]) -> Iterator[dict[str, Any]]:
        """The sentences in order. They are voiced side by side, so the first is heard early."""
        call, language, tenant_id = self._state()
        code = spoken.voice_language(language)
        locale = to_sarvam(code)
        pieces = [piece for line in lines for piece in spoken.sentences(line)]
        voices: list[Future | None] = [None] * len(pieces)
        if call and call["voiced"] and speaks(code):
            client = self._sarvam(tenant_id)
            voices = [POOL.submit(self._voice, client, piece, locale) for piece in pieces]
        for piece, voice in zip(pieces, voices, strict=True):
            audio = voice.result() if voice else None
            yield {"say": piece, "locale": locale, "audio": base64.b64encode(audio).decode() if audio else None}

    def hear(self, audio: bytes, seconds: float) -> str | None:
        """What was said, or None when the speech service does not answer.

        The service listens for the chat's language. Left to guess, it takes
        short Hindi or Tamil answers for English. Only when it hears nothing, or
        Relay can make nothing of the words, does it listen again for any
        language: Telugu in an English chat often comes back as nothing at all."""
        _, language, tenant_id = self._state()
        calls = self.engine.calls

        def listen(code: str) -> str:
            return self._sarvam(tenant_id).transcribe(
                audio,
                language_code=code,
                mode="translit" if language == "hinglish" else "transcribe",  # a chat in Roman letters stays in them
                duration_s=ceil(seconds),
            ).text[:1000]

        try:
            said = listen(to_sarvam(language))
        except SarvamError:
            return None
        if said and (seconds < SHORT_S or calls.makes_sense(said, language)):
            return said
        with contextlib.suppress(SarvamError):
            other = listen("unknown")
            if calls.believes(other, language, instead=bool(said)):
                return other
        return said

    def stream(self, work: Callable[[], Said], heard: str | None = None) -> Iterator[bytes]:
        def row(value: dict[str, Any]) -> bytes:
            return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"

        try:
            if heard:
                yield row({"heard": heard})
            running = POOL.submit(work)
            try:
                said = running.result(timeout=PATIENCE_S)
            except TimeoutError:  # the TMS takes its time: silence on a call sounds like a dead line
                _, language, _ = self._state()
                yield from map(row, self._say([spoken.line("moment", language)]))
                said = running.result()
            yield row({"call": self._state()[0]})
            yield from map(row, self._say(said.lines))
            yield row({"next": said.then})
        except NoCall as over:
            yield row({"next": "end", "why": over.code})
        finally:
            if self.client:
                self.client.close()

    def respond(self, work: Callable[[], Said], heard: str | None = None) -> StreamingResponse:
        return StreamingResponse(
            self.stream(work, heard),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )


def _refuse(problem: NoCall) -> HTTPException:
    return HTTPException(409, detail={"code": problem.code, "text": str(problem)})


@router.post("")
def start(cid: str, engine: Engine = Depends(get_engine)) -> StreamingResponse:
    """The customer calls."""
    try:
        call_id, said = engine.calls.start(cid, speech=sarvam_enabled(engine))
    except NoCall as problem:
        raise _refuse(problem) from None
    return _Line(engine, cid, call_id).respond(lambda: said)


@router.post("/{call_id}/answer")
def answer(cid: str, call_id: str, engine: Engine = Depends(get_engine)) -> StreamingResponse:
    try:
        said = engine.calls.answer(cid, call_id, speech=sarvam_enabled(engine))
    except NoCall as problem:
        raise _refuse(problem) from None
    return _Line(engine, cid, call_id).respond(lambda: said)


@router.post("/{call_id}/turn")
async def turn(
    request: Request, cid: str, call_id: str, ref: str | None = REF, engine: Engine = Depends(get_engine)
) -> StreamingResponse:
    """One answer: a recording, or text when the browser listens itself. Empty text means silence."""
    line = _Line(engine, cid, call_id)
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind == "application/json":
        try:
            body = CallTurn.model_validate_json(await request.body())
        except ValidationError:
            raise HTTPException(422) from None
        text, ref = body.text.strip(), body.ref or ref
        return line.respond(lambda: engine.calls.turn(cid, call_id, text, ref=ref, typed=body.typed))
    if kind not in ("audio/wav", "audio/x-wav"):
        raise HTTPException(415)
    audio = await read_audio(request)
    seconds = _wav_seconds(audio)

    def hear() -> str | None:
        with engine.sf() as session:
            conv, call = session.get(Conversation, cid), session.get(Call, call_id)
            if call is None or call.conversation_id != cid or call.status != "live":
                raise _refuse(NoCall("over"))
            if engine.calls.private(conv):
                raise HTTPException(409, detail={"code": "type", "text": "Type the address, so that it stays private."})
            voiced = call.voiced and sarvam_enabled(engine)
        return line.hear(audio, seconds) if voiced else None

    heard = await run_in_threadpool(hear)
    if heard is None:  # the page goes on with the browser's own speech
        await run_in_threadpool(engine.calls.without_speech_service, cid, call_id)
    return line.respond(lambda: engine.calls.turn(cid, call_id, heard or "", ref=ref, spoke=heard == ""), heard)


@router.post("/{call_id}/more")
def more(cid: str, call_id: str, engine: Engine = Depends(get_engine)) -> StreamingResponse:
    """What was written since: the TMS confirmed a booking, or the customer typed."""
    return _Line(engine, cid, call_id).respond(lambda: engine.calls.more(cid, call_id))


@router.get("/{call_id}/line")
def reach(cid: str, call_id: str, engine: Engine = Depends(get_engine)) -> dict[str, Any]:
    """An operator rings: how this device can reach theirs."""
    try:
        return {"offer": engine.calls.reach(cid, call_id), "ice": engine.settings.ice_servers}
    except NoCall as problem:
        raise _refuse(problem) from None


@router.post("/{call_id}/line", status_code=204)
def picked_up(cid: str, call_id: str, body: PickedUp, engine: Engine = Depends(get_engine)) -> None:
    try:
        engine.calls.picked_up(cid, call_id, body.answer)
    except NoCall as problem:
        raise _refuse(problem) from None


@router.post("/{call_id}/{step}", status_code=204)
def note(cid: str, call_id: str, step: str, body: PutDown | None = None, engine: Engine = Depends(get_engine)) -> None:
    """The page shows the ring (received), is still open (alive), or the customer hung up."""
    steps = {
        "received": engine.calls.received,
        "alive": engine.calls.alive,
        "decline": engine.calls.decline,
        "end": partial(engine.calls.hang_up, lost=body is not None and body.lost),
    }
    if step not in steps:
        raise HTTPException(404)
    try:
        steps[step](cid, call_id)
    except NoCall as problem:
        raise _refuse(problem) from None
