"""Finds what somebody says in a stream of audio: where it begins, and where it ends.

A small neural network (Silero VAD) says for every 32 ms how likely they contain speech.
The rest is patience: a cough is not a sentence, and a pause for thought is not its end.
"""

from collections import deque
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from time import monotonic

import numpy as np
import onnxruntime

from app.services.speech.base import RATE_IN

_MODEL = Path(__file__).with_name("silero_vad_16k.onnx")
# The model reads this many samples at a time, and wants to see the last ones of the step before again.
_STEP = 512
_OVERLAP = 64
STEP_MS = _STEP * 1000 // RATE_IN

# What came just before counts as well: the detector notices a word when it has begun already.
_LEAD_MS = 320
_LIKELY = 0.5
# Between "likely" and this it is undecided, and nothing changes.
_UNLIKELY = 0.35
_ENOUGH_MS = 200
# While the assistant speaks, its own voice comes back through the microphone, muffled. It should not
# interrupt itself, so somebody has to be clearer, and longer.
_LIKELY_OVER_VOICE = 0.8
_ENOUGH_OVER_VOICE_MS = 380
# After this much silence, the end is likely enough to begin with the transcription.
_PAUSE_MS = 250

type Event = Began | Paused | WentOn | Ended


@lru_cache
def _model() -> onnxruntime.InferenceSession:
    options = onnxruntime.SessionOptions()
    # A step takes a tenth of a millisecond. More threads would only cost more.
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    return onnxruntime.InferenceSession(str(_MODEL), options, providers=["CPUExecutionProvider"])


class SpeechDetector:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._before = np.zeros(_OVERLAP, dtype=np.float32)

    def __call__(self, step: np.ndarray) -> float:
        """The probability that these 512 samples (from -1 to 1) contain speech."""
        samples = np.concatenate([self._before, step])
        inputs = {"input": samples[None, :], "state": self._state, "sr": np.array(RATE_IN, dtype=np.int64)}
        probability, self._state = _model().run(None, inputs)
        self._before = step[-_OVERLAP:]
        return float(probability[0, 0])


@dataclass(frozen=True, slots=True)
class Began:
    """Somebody has started to speak."""


@dataclass(frozen=True, slots=True)
class Paused:
    """Perhaps they have finished. It is worth finding out what they said, while we wait whether more comes."""

    pcm: bytes


@dataclass(frozen=True, slots=True)
class WentOn:
    """They had not finished."""


@dataclass(frozen=True, slots=True)
class Ended:
    """They have finished. The audio starts a little before the first word."""

    pcm: bytes
    # How long nobody has spoken when we noticed. The answer is late by that much from the start.
    silence_ms: int


class Listener:
    def __init__(self, *, pause_ms: int, max_seconds: int) -> None:
        self.pause_ms = pause_ms
        self.max_ms = max_seconds * 1000
        # Set while the voice of the assistant can be heard.
        self.over_voice = False
        self._detector = SpeechDetector()
        self._rest = b""
        self._lead: deque[bytes] = deque(maxlen=_LEAD_MS // STEP_MS)
        self._forget()

    def _forget(self) -> None:
        self._said: list[bytes] = []
        self._hears = False
        self._speech_ms = 0
        self._silence_ms = 0
        self._has_paused = False

    @property
    def hears(self) -> bool:
        """Somebody is speaking right now."""
        return self._hears

    def reset(self) -> None:
        self._forget()
        self._lead.clear()
        self._rest = b""
        self._detector.reset()

    def feed(self, pcm: bytes) -> list[Event]:
        """For a microphone that is always open."""
        events: list[Event] = []
        for step in self._steps(pcm):
            probability = self._probability(step)
            if not self._hears:
                self._lead.append(step)
                self._notice(probability)
                if self._hears:
                    self._said = list(self._lead)
                    self._lead.clear()
                    events.append(Began())
                continue
            self._said.append(step)
            if probability >= _LIKELY:
                self._silence_ms = 0
                if self._has_paused:
                    self._has_paused = False
                    events.append(WentOn())
            elif probability < _UNLIKELY or self._silence_ms:
                self._silence_ms += STEP_MS
                if self._silence_ms >= _PAUSE_MS and not self._has_paused:
                    self._has_paused = True
                    events.append(Paused(b"".join(self._said)))
            if self._silence_ms >= self.pause_ms or len(self._said) * STEP_MS >= self.max_ms:
                events.append(Ended(b"".join(self._said), self._silence_ms))
                self._forget()
        return events

    def _notice(self, probability: float) -> None:
        likely, enough = (_LIKELY_OVER_VOICE, _ENOUGH_OVER_VOICE_MS) if self.over_voice else (_LIKELY, _ENOUGH_MS)
        if probability >= likely:
            self._speech_ms += STEP_MS
        elif probability < _UNLIKELY:
            self._speech_ms = max(0, self._speech_ms - 2 * STEP_MS)
        self._hears = self._speech_ms >= enough

    def _steps(self, pcm: bytes) -> list[bytes]:
        data, size = self._rest + pcm, _STEP * 2
        whole = len(data) // size * size
        self._rest = data[whole:]
        return [data[start : start + size] for start in range(0, whole, size)]

    def _probability(self, step: bytes) -> float:
        return self._detector(np.frombuffer(step, dtype="<i2").astype(np.float32) / 32768)


class HeldRecording:
    """For push-to-talk: the button says where it begins and ends. Here it only matters whether anything was said."""

    def __init__(self, *, max_seconds: int) -> None:
        self._most_bytes = max_seconds * RATE_IN * 2
        self._data = bytearray()
        # Listens along. To go through a whole minute at its end would keep everybody else waiting.
        self._listener = Listener(pause_ms=10**6, max_seconds=10**6)
        self._has_spoken = False

    def add(self, pcm: bytes) -> bool:
        """False when it has become too long."""
        pcm = pcm[: self._most_bytes - len(self._data)]
        self._data += pcm
        if not self._has_spoken:
            self._has_spoken = any(isinstance(event, Began) for event in self._listener.feed(pcm))
        return len(self._data) < self._most_bytes

    def finish(self) -> bytes | None:
        """The audio, or None if nobody has spoken."""
        return bytes(self._data) if self._has_spoken else None


class RealTime:
    """Lets through as much audio as somebody can have spoken by now. Listening costs a little for every second
    of it, and a program could send hours of them at once."""

    # When the network has been stuck for a moment, some seconds arrive together.
    _AT_ONCE = 20 * RATE_IN * 2
    # The clocks of two computers never run at exactly the same speed.
    _PER_SECOND = 1.1 * RATE_IN * 2

    def __init__(self) -> None:
        self._room, self._since = float(self._AT_ONCE), monotonic()

    def admits(self, pcm: bytes) -> bool:
        now = monotonic()
        self._room = min(self._AT_ONCE, self._room + (now - self._since) * self._PER_SECOND)
        self._since = now
        if len(pcm) > self._room:
            return False
        self._room -= len(pcm)
        return True
