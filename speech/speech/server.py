import asyncio
import hmac
import logging
import os
import threading
import wave
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from speech import models

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("speech")

_KEY = os.environ.get("SPEECH_API_KEY", "")
_MOST_BYTES = 25 * 1024 * 1024
# Both models use all threads they get, so more at the same time would only make each of them slower.
_listening = asyncio.Semaphore(1)
_speaking = asyncio.Semaphore(1)
_ready = asyncio.Event()


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    await asyncio.to_thread(models.warm_up)
    _ready.set()
    yield


async def _allowed(authorization: Annotated[str, Header()] = "") -> None:
    if _KEY and not hmac.compare_digest(authorization.encode(), f"Bearer {_KEY}".encode()):
        raise HTTPException(401, "A valid SPEECH_API_KEY is needed.")


app = FastAPI(title="Speech server", lifespan=_lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
async def health() -> dict[str, str]:
    if not _ready.is_set():
        raise HTTPException(503, "The models are still loading.")
    return {"status": "ok"}


@app.get("/v1/models", dependencies=[Depends(_allowed)])
async def list_models() -> dict[str, Any]:
    return {
        "object": "list",
        "data": [
            {"id": "whisper", "object": "model", "owned_by": "openai", "variant": models.WHISPER_MODEL},
            {"id": "pocket-tts", "object": "model", "owned_by": "kyutai", "voices": models.VOICES},
        ],
    }


@app.post("/v1/audio/transcriptions", dependencies=[Depends(_allowed)])
async def transcribe(
    file: Annotated[UploadFile, File()],
    prompt: Annotated[str, Form(max_length=2_000)] = "",
    language: Annotated[str, Form(max_length=8)] = "",
) -> dict[str, str]:
    data = await file.read(_MOST_BYTES + 1)
    if len(data) > _MOST_BYTES:
        raise HTTPException(413, "The recording is too long.")
    try:
        audio = models.read_wav(data)
    except (wave.Error, EOFError, ValueError) as exc:
        raise HTTPException(400, "Send a WAV file with 16-bit mono audio at 16 kHz.") from exc
    async with _listening:
        return {"text": await asyncio.to_thread(models.transcribe, audio, prompt, language)}


class SpeechRequest(BaseModel):
    input: str = Field(min_length=1, max_length=4_000)
    voice: str = models.DEFAULT_VOICE
    model: str = "pocket-tts"
    response_format: Literal["pcm"] = "pcm"


@app.post("/v1/audio/speech", dependencies=[Depends(_allowed)])
async def speak(body: SpeechRequest) -> StreamingResponse:
    """Raw 16-bit mono audio with 24,000 samples per second, while it is being made."""
    if body.voice not in models.VOICES:
        raise HTTPException(400, f"There is no voice “{body.voice}”. There are: {', '.join(models.VOICES)}.")
    return StreamingResponse(_stream(body), media_type="audio/pcm")


async def _stream(body: SpeechRequest) -> AsyncIterator[bytes]:
    loop, stop = asyncio.get_running_loop(), threading.Event()
    queue: asyncio.Queue[bytes | None] = asyncio.Queue()

    def work() -> None:
        try:
            for piece in models.speak(body.input, body.voice, stop):
                loop.call_soon_threadsafe(queue.put_nowait, piece)
        except Exception:
            logger.exception("speaking failed")
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, None)

    async with _speaking:
        job = asyncio.create_task(asyncio.to_thread(work))
        try:
            while (piece := await queue.get()) is not None:
                yield piece
        finally:
            # When the listener hangs up, the processor is free for the next one.
            stop.set()
            await asyncio.wait([job])
