"""What voice mode needs from a speech service. There is one file per provider next to this one.

Audio is always raw 16-bit little-endian mono PCM: 16 kHz from the microphone, 24 kHz to
the speaker.
"""

import io
import wave
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Protocol

RATE_IN = 16_000
RATE_OUT = 24_000
# Whisper reads at most the last 224 tokens of a prompt.
_MOST_PROMPT_CHARACTERS = 600


class SpeechError(Exception):
    """The speech service did not answer, or not with speech. The text is for the log."""


@dataclass(frozen=True, slots=True)
class SpeechTokens:
    """For providers that charge by tokens instead of by characters."""

    text_input: int = 0
    audio_output: int = 0
    text_output: int = 0


class Transcriber(Protocol):
    name: str
    model: str

    async def transcribe(self, pcm: bytes, hints: Sequence[str]) -> str:
        """What was said, or an empty text. `hints` are names that are likely to come up."""
        ...

    async def close(self) -> None: ...


class Synthesizer(Protocol):
    name: str
    model: str

    def speak(self, text: str) -> AsyncIterator[bytes | SpeechTokens]:
        """The audio, piece by piece as it is made, and at the end what it cost if that is counted in tokens."""
        ...

    async def close(self) -> None: ...


def as_prompt(names: Sequence[str]) -> str:
    """How to spell the names, for a model that reads a text before it listens. With every word only once: a list that
    repeats itself can mislead the model, and it goes on with the list instead of listening."""
    known: set[str] = set()
    parts: list[str] = []
    room = _MOST_PROMPT_CHARACTERS
    for name in names:
        part = " ".join(word for word in name.split() if word.casefold() not in known)
        if len(part) + 2 > room:
            break
        if part:
            known.update(part.casefold().split())
            parts.append(part)
            room -= len(part) + 2
    return f"{', '.join(parts)}." if parts else ""


def duration_ms(pcm: bytes, rate: int = RATE_IN) -> int:
    return len(pcm) // 2 * 1000 // rate


def to_wav(pcm: bytes, rate: int = RATE_IN) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(pcm)
    return buffer.getvalue()


async def whole_samples(chunks: AsyncIterator[bytes]) -> AsyncIterator[bytes]:
    """Networks cut audio anywhere, also in the middle of a sample, and half a sample is noise."""
    rest = b""
    async for chunk in chunks:
        data = rest + chunk
        even = len(data) & ~1
        rest = data[even:]
        if even:
            yield data[:even]
