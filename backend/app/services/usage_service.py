"""What the models cost: every call is recorded, and budgets are checked before the next one."""

import logging
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from time import monotonic
from uuid import UUID

from sqlalchemy import func, select

from app.core.actor import Actor
from app.core.db import commit, system_session, user_session
from app.core.errors import RateLimited
from app.core.language import say
from app.core.sse import finish_anyway
from app.models import UsageEvent, UsageKind
from app.services import pricing
from app.services.llm import base
from app.services.llm.base import (
    Completed,
    ModelError,
    ModelEvent,
    ModelRequest,
    Note,
    Provider,
    Restarted,
    Started,
    TextDelta,
    ToolCallStarted,
    Usage,
)
from app.services.settings_service import get_settings_row
from app.services.speech.base import SpeechError, SpeechTokens, Synthesizer, Transcriber, duration_ms

logger = logging.getLogger(__name__)

# About as fast as models write. Most of that is reasoning, and nobody tells us its length while it goes on.
_WRITTEN_PER_SECOND = 80


@dataclass(frozen=True, slots=True)
class Account:
    """Who a call is for, and what."""

    actor: Actor
    # "chat", "voice" or "sandbox"
    purpose: str
    conversation_id: UUID | None = None
    config_version: int | None = None


async def record(account: Account, event: UsageEvent) -> None:
    """Never stands in the way of an answer: a problem here is logged, and that is all."""
    event.user_id = account.actor.user_id
    event.purpose = account.purpose
    event.conversation_id = account.conversation_id
    event.config_version = account.config_version
    try:
        async with user_session(account.actor) as db:
            db.add(event)
            await commit(db)
    except Exception:
        logger.exception("usage not recorded", extra={"model": event.model, "cost_micros": event.cost_micros})


# --- Budgets -----------------------------------------------------------------


async def require_budget(actor: Actor) -> None:
    """Refuses the next call when the money is used up. Calls that run at the same time can go a little over it."""
    now = datetime.now(UTC)
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    # Not since midnight: people choose their own time zone, and with it when that would be.
    day = now - timedelta(hours=24)
    async with system_session("budgets") as db:
        settings = await get_settings_row(db)
        monthly, daily = settings.monthly_budget, settings.daily_budget_per_person
        if monthly is None and daily is None:
            return
        mine_lately = (UsageEvent.user_id == actor.user_id) & (UsageEvent.created_at >= day)
        spent, own = (
            await db.execute(
                select(
                    func.coalesce(func.sum(UsageEvent.cost_micros).filter(UsageEvent.created_at >= month), 0),
                    func.coalesce(func.sum(UsageEvent.cost_micros).filter(mine_lately), 0),
                ).where(UsageEvent.created_at >= min(month, day))
            )
        ).one()
    if monthly is not None and spent >= monthly * 1_000_000:
        raise RateLimited(
            say("The company's budget for the assistant is used up for this month. An administrator can raise it."),
            retry_after=3600,
            code="budget_used_up",
        )
    if daily is not None and own >= daily * 1_000_000:
        raise RateLimited(
            say(
                "You have used up your budget for the assistant. "
                "It counts the last 24 hours, so try again a little later."
            ),
            retry_after=3600,
            code="budget_used_up",
        )


# --- Language models ---------------------------------------------------------


async def stream(provider: Provider, request: ModelRequest, account: Account) -> AsyncGenerator[ModelEvent]:
    """provider.stream(), with a record of what it cost and how long it took. Nothing else may ask a model.
    Close it (`aclosing`) when you have what you need: the record is written then.

    An answer that somebody breaks off has its price too. The provider does not tell us
    then, so it is estimated from what we know.
    """
    began = monotonic()
    first: float | None = None
    # Since when the model has been writing; None while it reads, or when the real numbers are known.
    writing_since: float | None = None
    known = Usage(input=base.estimate(request))
    thrown_away: list[Usage] = []
    model, error = request.model, "interrupted"

    def so_far() -> Usage:
        if writing_since is None:
            return known
        written = round((monotonic() - writing_since) * _WRITTEN_PER_SECOND)
        return replace(known, output=min(max(written, known.output), request.max_output_tokens))

    try:
        async for event in provider.stream(request):
            match event:
                case Started(usage=usage):
                    known, writing_since = usage, monotonic()
                case Restarted():
                    thrown_away.append(so_far())
                    known, writing_since = Usage(input=base.estimate(request)), None
                case TextDelta() | Note() | ToolCallStarted():
                    first = first or monotonic()
                case Completed(response=response):
                    known, writing_since, model, error = response.usage, None, response.model, ""
            yield event
    except ModelError as exc:
        error = exc.code
        if writing_since is None:
            known = Usage()  # turned down before it began, which costs nothing
        raise
    finally:
        used = _to_event(provider.name, model, [*thrown_away, so_far()], error)
        used.latency_ms = round((monotonic() - began) * 1000)
        used.first_result_ms = round((first - began) * 1000) if first else None
        await finish_anyway(record(account, used))


def _to_event(provider: str, model: str, attempts: list[Usage], error: str) -> UsageEvent:
    costs = [pricing.of_tokens(provider, model, usage) for usage in attempts]
    return UsageEvent(
        kind=UsageKind.LLM,
        provider=provider,
        model=model[:80],
        input_tokens=sum(usage.input for usage in attempts),
        cache_read_tokens=sum(usage.cache_read for usage in attempts),
        cache_write_tokens=sum(usage.cache_write for usage in attempts),
        output_tokens=sum(usage.output for usage in attempts),
        cost_micros=sum(cost.micros for cost in costs),
        priced=all(cost.known for cost in costs),
        error=error or None,
    )


# --- Speech ------------------------------------------------------------------


async def transcribe(transcriber: Transcriber, pcm: bytes, hints: Sequence[str], account: Account) -> str:
    began, error = monotonic(), "interrupted"
    try:
        text = await transcriber.transcribe(pcm, hints)
        error = ""
        return text
    except SpeechError:
        error = "speech_failed"
        raise
    finally:
        length = duration_ms(pcm)
        cost = pricing.of_transcription(transcriber.name, transcriber.model, length)
        event = UsageEvent(
            kind=UsageKind.STT,
            provider=transcriber.name,
            model=transcriber.model[:80],
            audio_ms=length,
            cost_micros=0 if error == "speech_failed" else cost.micros,
            priced=cost.known,
            latency_ms=round((monotonic() - began) * 1000),
            error=error or None,
        )
        await finish_anyway(record(account, event))


async def speak(synthesizer: Synthesizer, text: str, account: Account) -> AsyncGenerator[bytes]:
    began, error = monotonic(), "interrupted"
    first: float | None = None
    tokens = SpeechTokens()
    try:
        async for piece in synthesizer.speak(text):
            if isinstance(piece, SpeechTokens):
                tokens = piece
                continue
            first = first or monotonic()
            yield piece
        error = ""
    except SpeechError:
        error = "speech_failed"
        raise
    finally:
        cost = pricing.of_speech(
            synthesizer.name,
            synthesizer.model,
            characters=len(text),
            text_tokens=tokens.text_input,
            audio_tokens=tokens.audio_output,
            output_text_tokens=tokens.text_output,
        )
        event = UsageEvent(
            kind=UsageKind.TTS,
            provider=synthesizer.name,
            model=synthesizer.model[:80],
            characters=len(text),
            cost_micros=0 if first is None else cost.micros,
            priced=cost.known,
            latency_ms=round((monotonic() - began) * 1000),
            first_result_ms=round((first - began) * 1000) if first else None,
            error=error or None,
        )
        await finish_anyway(record(account, event))
