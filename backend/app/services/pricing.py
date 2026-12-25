"""What calls to models cost, in millionths of a US dollar (micros).

One dollar per million tokens is one micro per token, so the prices below can be
multiplied with token counts directly.

Sources, read on 2026-12-23, DeepSeek on 2026-12-25:
  https://platform.claude.com/docs/en/about-claude/pricing
  https://developers.openai.com/api/docs/pricing
  https://api-docs.deepseek.com/quick_start/pricing
  https://elevenlabs.io/pricing/api
Prices change. A model that is missing here is counted as "price unknown", and the admin
area says so. MODEL_PRICES in the environment adds or replaces entries.
"""

from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.config import get_settings
from app.services.llm.base import Usage

# Nothing is paid per call.
_FREE = ("demo", "self-hosted", "local", "browser")


@dataclass(frozen=True, slots=True)
class TokenPrice:
    input: float
    output: float
    cache_read: float
    cache_write: float = 0
    # Some models cost more when the prompt is long.
    long_prompt: int | None = None
    long: "TokenPrice | None" = None
    # DeepSeek: everything costs half outside of its busy hours.
    half_when_quiet: bool = False


_CLAUDE = {
    "claude-opus-5-6": TokenPrice(4, 20, 0.20, 5),
    "claude-opus-5-5": TokenPrice(4, 20, 0.20, 5),
    "claude-opus-5": TokenPrice(5, 25, 0.50, 6.25),
    "claude-opus-4-8": TokenPrice(5, 25, 0.50, 6.25),
    "claude-sonnet-5-6": TokenPrice(2, 10, 0.10, 2.50),
    "claude-sonnet-5-5": TokenPrice(2, 10, 0.10, 2.50),
    "claude-sonnet-5": TokenPrice(2, 10, 0.20, 2.50),
    "claude-haiku-5-5": TokenPrice(0.10, 0.50, 0.01, 0.125, 100_000, TokenPrice(0.50, 2.50, 0.05, 0.625)),
    "claude-fable-5-2": TokenPrice(8, 40, 0.20, 10),
}
_OPENAI = {
    "gpt-6.3-astra": TokenPrice(8, 40, 0.40),
    "gpt-6.2-astra": TokenPrice(8, 40, 0.40),
    "gpt-6.2-sol": TokenPrice(2, 10, 0.10),
    "gpt-6.1-sol": TokenPrice(2, 10, 0.10),
    "gpt-6.1-terra": TokenPrice(1, 5, 0.05),
    "gpt-6-luna": TokenPrice(0.10, 0.50, 0.01),
}
_DEEPSEEK = {
    "deepseek-flash": TokenPrice(0.30, 1.20, 0.006, half_when_quiet=True),
    "deepseek-v4-pro": TokenPrice(1.32, 3.96, 0.044, half_when_quiet=True),
}
TOKEN_PRICES = {"anthropic": _CLAUDE, "openai": _OPENAI, "deepseek": _DEEPSEEK}

# Per minute of audio.
_STT = {"gpt-transcribe": 4_500, "gpt-live-transcribe": 17_000, "whisper-1": 6_000}
# Per character.
_ELEVENLABS = {
    "eleven_v4_turbo": 40,
    "eleven_flash_v2_5": 40,
    "eleven_v4": 80,
    "eleven_v3": 80,
    "eleven_multilingual_v2": 80,
}


@dataclass(frozen=True, slots=True)
class RealtimePrice:
    text_input: float
    audio_output: float
    text_output: float


_REALTIME = {
    "gpt-realtime-2.1-mini": RealtimePrice(0.60, 20, 2.40),
    "gpt-realtime-2.1": RealtimePrice(4, 64, 24),
}


@dataclass(frozen=True, slots=True)
class Cost:
    micros: int
    # False: the price is not known, and the zero is not to be believed.
    known: bool = True


_UNKNOWN = Cost(0, known=False)


def price_of(provider: str, model: str) -> TokenPrice | None:
    own = get_settings().model_prices.get(model)
    if own:
        return TokenPrice(own.input, own.output, own.input if own.cache_read is None else own.cache_read, own.input)
    prices = TOKEN_PRICES.get(provider, {})
    if model in prices:
        return prices[model]
    # The API may answer with a dated name, such as gpt-6.2-sol-2026-11-05.
    family = max((name for name in prices if model.startswith(f"{name}-20")), key=len, default=None)
    return prices[family] if family else None


def _is_quiet(at: datetime) -> bool:
    """DeepSeek's busy hours are 01:00 to 04:00 and 06:00 to 10:00 UTC, from Monday to Friday. Chinese holidays count as
    quiet as well, but we do not know them: on those days, up to twice the real cost is shown."""
    return at.weekday() >= 5 or not (1 <= at.hour < 4 or 6 <= at.hour < 10)


def of_tokens(provider: str, model: str, usage: Usage, at: datetime | None = None) -> Cost:
    price = price_of(provider, model)
    if price is None:
        return Cost(0) if provider in _FREE else _UNKNOWN
    if price.long and price.long_prompt and usage.prompt > price.long_prompt:
        price = price.long
    micros = (
        usage.input * price.input
        + usage.cache_read * price.cache_read
        + usage.cache_write * price.cache_write
        + usage.output * price.output
    )
    if price.half_when_quiet and _is_quiet(at or datetime.now(UTC)):
        micros /= 2
    return Cost(round(micros))


def of_transcription(provider: str, model: str, audio_ms: int) -> Cost:
    if provider in _FREE:
        return Cost(0)
    per_minute = _STT.get(model)
    return _UNKNOWN if per_minute is None else Cost(round(per_minute * audio_ms / 60_000))


def of_speech(
    provider: str,
    model: str,
    *,
    characters: int,
    text_tokens: int = 0,
    audio_tokens: int = 0,
    output_text_tokens: int = 0,
) -> Cost:
    if provider in _FREE:
        return Cost(0)
    if provider == "elevenlabs":
        per_character = _ELEVENLABS.get(model)
        return _UNKNOWN if per_character is None else Cost(per_character * characters)
    price = _REALTIME.get(model)
    if price is None:
        return _UNKNOWN
    return Cost(
        round(
            text_tokens * price.text_input + audio_tokens * price.audio_output + output_text_tokens * price.text_output
        )
    )
