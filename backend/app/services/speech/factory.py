"""Which speech services are used. "browser" means that the browser does it, and the server only sees text."""

import time

import httpx2 as httpx

from app.core.config import get_settings
from app.services.speech.base import Synthesizer, Transcriber

_KEPT_SECONDS = 15
_last_check: tuple[float, bool] | None = None


async def _speech_server_answers() -> bool:
    """Starting the speech container is all it takes to use it, and stopping it must not break the voice mode."""
    global _last_check
    now = time.monotonic()
    if _last_check and now - _last_check[0] < _KEPT_SECONDS:
        return _last_check[1]
    try:
        async with httpx.AsyncClient(timeout=1) as client:
            answers = (await client.get(f"{get_settings().speech_url.rstrip('/')}/health")).status_code < 500
    except httpx.HTTPError:
        answers = False
    _last_check = (now, answers)
    return answers


async def _choose(wish: str) -> str:
    if wish != "auto":
        return wish
    settings = get_settings()
    # A key for another server with the same interface, such as DeepSeek, is none of OpenAI's business.
    if settings.openai_api_key and settings.asks_openai:
        return "openai"
    return "local" if await _speech_server_answers() else "browser"


async def stt_name() -> str:
    return await _choose(get_settings().voice_stt)


async def tts_name() -> str:
    return await _choose(get_settings().voice_tts)


async def is_only_english() -> bool:
    """The voice of the speech container knows nothing else, nor do its ears without a larger Whisper. The browser is
    asked for English in both directions, see frontend/lib/voice-browser.ts."""
    match await stt_name():
        case "openai":
            understands_others = True
        case "local":
            understands_others = not get_settings().whisper_is_english
        case _:
            understands_others = False
    return not understands_others or await tts_name() not in ("openai", "elevenlabs")


async def make_transcriber() -> Transcriber | None:
    """A new one for every voice session, which closes it at the end."""
    from app.services.speech import http_speech, openai_speech

    settings = get_settings()
    match await stt_name():
        case "openai":
            return openai_speech.OpenAITranscriber(settings)
        case "local":
            return http_speech.LocalTranscriber(settings)
        case _:
            return None


async def make_synthesizer() -> Synthesizer | None:
    from app.services.speech import http_speech, openai_speech

    settings = get_settings()
    match await tts_name():
        case "openai":
            return openai_speech.OpenAISynthesizer(settings)
        case "elevenlabs":
            return http_speech.ElevenLabsSynthesizer(settings)
        case "local":
            return http_speech.LocalSynthesizer(settings)
        case _:
            return None
