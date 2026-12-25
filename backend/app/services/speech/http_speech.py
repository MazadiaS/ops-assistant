"""Speech services with simple HTTP endpoints: our own server (speech/) and ElevenLabs."""

import unicodedata
from collections.abc import AsyncIterator, Sequence

import httpx2 as httpx

from app.core.config import Settings
from app.services.speech.base import RATE_IN, RATE_OUT, SpeechError, SpeechTokens, as_prompt, to_wav, whole_samples

_ELEVENLABS_URL = "https://api.elevenlabs.io/v1"


def _client(headers: dict[str, str]) -> httpx.AsyncClient:
    # Reading has a long limit: a slow computer may need some seconds for a long sentence.
    return httpx.AsyncClient(timeout=httpx.Timeout(5, read=45), headers=headers)


async def _stream(client: httpx.AsyncClient, url: str, body: dict[str, object]) -> AsyncIterator[bytes]:
    try:
        async with client.stream("POST", url, json=body) as response:
            if response.status_code != 200:
                detail = (await response.aread())[:300].decode(errors="replace")
                raise SpeechError(f"HTTP {response.status_code}: {detail}")
            async for chunk in response.aiter_bytes():
                yield chunk
    except httpx.HTTPError as exc:
        raise SpeechError(f"{type(exc).__name__}: {exc}") from exc


def _is_latin(name: str) -> bool:
    kinds = (unicodedata.name(character, "") for character in name if character.isalpha())
    return all(kind.startswith(("LATIN ", "MODIFIER ")) for kind in kinds)


class LocalTranscriber:
    """Any server with the endpoint /v1/audio/transcriptions of OpenAI."""

    name = "local"

    def __init__(self, settings: Settings) -> None:
        self.model = settings.speech_stt_model
        self._is_english = settings.whisper_is_english
        self._url = f"{settings.speech_url.rstrip('/')}/v1/audio/transcriptions"
        self._client = _client(_authorization(settings))

    async def transcribe(self, pcm: bytes, hints: Sequence[str]) -> str:
        fields = {"model": self.model, "response_format": "json"}
        # Names in Russian letters are no help to a model for English. It only begins to write its words like them.
        if prompt := as_prompt([name for name in hints if not self._is_english or _is_latin(name)]):
            fields["prompt"] = prompt
        try:
            response = await self._client.post(
                self._url, data=fields, files={"file": ("speech.wav", to_wav(pcm, RATE_IN), "audio/wav")}
            )
            response.raise_for_status()
            return str(response.json()["text"]).strip()
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise SpeechError(f"{type(exc).__name__}: {exc}") from exc

    async def close(self) -> None:
        await self._client.aclose()


class LocalSynthesizer:
    """Any server with the endpoint /v1/audio/speech of OpenAI that can send raw 24 kHz audio."""

    name = "local"

    def __init__(self, settings: Settings) -> None:
        self.model = settings.speech_tts_model
        self._voice = settings.speech_tts_voice
        self._url = f"{settings.speech_url.rstrip('/')}/v1/audio/speech"
        self._client = _client(_authorization(settings))

    async def speak(self, text: str) -> AsyncIterator[bytes | SpeechTokens]:
        body: dict[str, object] = {
            "model": self.model,
            "voice": self._voice,
            "input": text,
            "response_format": "pcm",
        }
        async for chunk in whole_samples(_stream(self._client, self._url, body)):
            yield chunk

    async def close(self) -> None:
        await self._client.aclose()


def _authorization(settings: Settings) -> dict[str, str]:
    key = settings.speech_api_key
    return {"Authorization": f"Bearer {key.get_secret_value()}"} if key else {}


class ElevenLabsSynthesizer:
    name = "elevenlabs"

    def __init__(self, settings: Settings) -> None:
        assert settings.elevenlabs_api_key and settings.elevenlabs_voice
        self.model = settings.elevenlabs_model
        voice = settings.elevenlabs_voice
        self._url = f"{_ELEVENLABS_URL}/text-to-speech/{voice}/stream?output_format=pcm_{RATE_OUT}"
        self._client = _client({"xi-api-key": settings.elevenlabs_api_key.get_secret_value()})

    async def speak(self, text: str) -> AsyncIterator[bytes | SpeechTokens]:
        async for chunk in whole_samples(_stream(self._client, self._url, {"text": text, "model_id": self.model})):
            yield chunk

    async def close(self) -> None:
        await self._client.aclose()
