"""The two models, and which voices may be used."""

import io
import logging
import os
import threading
import time
import wave
from collections.abc import Iterator
from functools import lru_cache

import numpy as np
import torch
from ctranslate2 import StorageView
from faster_whisper import WhisperModel
from faster_whisper.transcribe import Segment
from pocket_tts import TTSModel

logger = logging.getLogger("speech")

THREADS = int(os.environ.get("SPEECH_THREADS", "4"))
WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "small.en")
RATE_IN = 16_000
RATE_OUT = 24_000

# The voices that come with Pocket TTS and may be used at work. "cosette" and "jean" are left out on
# purpose: their recordings are only free for non-commercial use.
# See https://huggingface.co/kyutai/tts-voices, read on 2026-12-23.
VOICES = {
    "alba": "Alba MacKenna, CC BY 4.0",
    **dict.fromkeys(
        ("anna", "azelma", "charles", "eponine", "eve", "fantine", "george", "jane", "mary", "michael", "paul", "vera"),
        "VCTK, University of Edinburgh, CC BY 4.0",
    ),
    **dict.fromkeys(("bill_boerst", "caro_davy", "peter_yearsley", "stuart_bell"), "Voice-Zero, CC0"),
    **dict.fromkeys(("javert", "marius"), "Unmute Voice Donation Project, CC0"),
}
DEFAULT_VOICE = "anna"


class SentenceModel(WhisperModel):
    """Whisper always listens to 30 seconds, and fills up what is shorter. For a sentence, the first 15 are enough and
    take a third of the time. In a test with 56 recordings, some of them noisy, quiet or fast, both made about the
    same few mistakes. With 10 seconds, it began to hear words in silence."""

    _FRAMES = 1_500  # of 10 ms
    _MUST_BE_EMPTY = 200  # The model needs some silence to notice that the sentence is over.

    def encode(self, features: np.ndarray) -> StorageView:
        if not features[..., self._FRAMES - self._MUST_BE_EMPTY :].any():
            features = features[..., : self._FRAMES]
        return super().encode(features)


@lru_cache
def whisper() -> WhisperModel:
    return SentenceModel(WHISPER_MODEL, device="cpu", compute_type="int8", cpu_threads=THREADS)


@lru_cache
def voice_model() -> TTSModel:
    torch.set_num_threads(THREADS)
    model = TTSModel.load_model()
    if model.sample_rate != RATE_OUT:
        raise RuntimeError(f"The voice has {model.sample_rate} samples per second instead of {RATE_OUT}.")
    return model


@lru_cache(maxsize=4)
def voice_state(name: str) -> dict:
    return voice_model().get_state_for_audio_prompt(name)


# Whisper makes up a sentence when it hears nothing. These numbers give it away.
_PROBABLY_SILENCE = 0.6
_UNSURE = -1.0
_REPETITIVE = 2.4
# Nobody says more than this. Without a limit, a model that repeats itself does so for half a minute.
_FEW_TOKENS = 16
_TOKENS_PER_SECOND = 10
_MOST_TOKENS = 200  # Together with the names, more would not fit.


def read_wav(data: bytes) -> np.ndarray:
    """Only what our own backend sends: 16-bit mono with 16,000 samples per second. Nothing here has to decode MP3."""
    with wave.open(io.BytesIO(data)) as file:
        if (file.getnchannels(), file.getsampwidth(), file.getframerate()) != (1, 2, RATE_IN):
            raise wave.Error("not 16-bit mono at 16 kHz")
        return np.frombuffer(file.readframes(file.getnframes()), dtype="<i2").astype(np.float32) / 32768


def transcribe(audio: np.ndarray, names: str | None, language: str | None) -> str:
    """The names are those that are likely to come up, so that they are spelled the right way. They can also mislead the
    model: if many are alike, it goes on listing them instead of listening. Then it listens again without them."""
    most_tokens = min(_FEW_TOKENS + round(len(audio) / RATE_IN * _TOKENS_PER_SECOND), _MOST_TOKENS)

    def listen(hints: str | None) -> list[Segment]:
        segments, _ = whisper().transcribe(
            audio,
            language="en" if WHISPER_MODEL.endswith(".en") else language or None,
            beam_size=2,
            # Only what it hears. Else, the library lets it guess up to five more times, and more freely each time.
            temperature=0,
            max_new_tokens=most_tokens,
            hotwords=hints,
            condition_on_previous_text=False,
            without_timestamps=True,
        )
        return list(segments)

    def is_doubtful(segment: Segment) -> bool:
        is_endless = len(segment.tokens) >= most_tokens
        return is_endless or segment.compression_ratio >= _REPETITIVE or segment.avg_logprob < _UNSURE

    segments = listen(names or None)
    if names and any(map(is_doubtful, segments)):
        segments = listen(None)
    return " ".join(
        segment.text.strip()
        for segment in segments
        if not (segment.no_speech_prob > _PROBABLY_SILENCE and segment.avg_logprob < _UNSURE)
        and segment.compression_ratio < _REPETITIVE
    ).strip()


def speak(text: str, voice: str, stop: threading.Event) -> Iterator[bytes]:
    """Raw 16-bit audio, piece by piece. Every piece is about 80 ms long."""
    for piece in voice_model().generate_audio_stream(voice_state(voice), text, stop=stop):
        samples = piece.detach().cpu().numpy()
        yield (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()


def warm_up() -> None:
    """The first answer should not be slower than the others."""
    began = time.monotonic()
    transcribe(np.zeros(RATE_IN, dtype=np.float32), None, None)
    for _ in speak("Ready.", DEFAULT_VOICE, threading.Event()):
        pass
    logger.info("models are ready after %.1f s", time.monotonic() - began)
