"""Numbers for administrators: use, cost, speed and quality of the assistant.

Costs come from `usage_events`, which stay when a conversation is deleted. Questions,
ratings and tool calls come from the conversations that still exist.
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Date, Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.models import Conversation, Message, MessageRole, ToolCall, ToolCallStatus, UsageEvent, User
from app.schemas.common import PersonOut
from app.schemas.stats import (
    BudgetState,
    DayUsage,
    Latency,
    ModelUsage,
    PersonUsage,
    StatsOut,
    ToolUsage,
    Totals,
    VersionUsage,
)
from app.services.settings_service import get_settings_row
from app.tools import TOOLS

_MOST_PEOPLE = 20


async def read(db: AsyncSession, actor: Actor, days: int) -> StatsOut:
    """The last `days` days including today, as days of the administrator who asks."""
    zone = ZoneInfo(actor.timezone)
    today = datetime.now(zone).date()
    since = start_of(days, actor)
    first = since.date()
    before = _midnight(first - timedelta(days=days), zone)
    now = datetime.now(UTC)
    settings = await get_settings_row(db)
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return StatsOut(
        since=first,
        until=today,
        totals=await _totals(db, since, now),
        before=await _totals(db, before, since),
        latency=await _latency(db, since),
        days=await _days(db, actor.timezone, first, today, since),
        people=await _people(db, since),
        models=await _models(db, since),
        tools=await _tools(db, since),
        versions=await _versions(db, since),
        budget=BudgetState(
            monthly_budget=float(settings.monthly_budget) if settings.monthly_budget is not None else None,
            spent_this_month_micros=await db.scalar(
                select(func.coalesce(func.sum(UsageEvent.cost_micros), 0)).where(UsageEvent.created_at >= month)
            )
            or 0,
        ),
    )


def start_of(days: int, actor: Actor) -> datetime:
    """When the last so many days began, including today. Every list that a number leads to counts the same way."""
    zone = ZoneInfo(actor.timezone)
    return _midnight(datetime.now(zone).date() - timedelta(days=days - 1), zone)


def _midnight(day: date, zone: ZoneInfo) -> datetime:
    return datetime.combine(day, time(), zone)


def _between(column: Any, since: datetime, until: datetime) -> Any:
    return (column >= since) & (column < until)


async def _totals(db: AsyncSession, since: datetime, until: datetime) -> Totals:
    usage = (
        await db.execute(
            select(
                func.coalesce(func.sum(UsageEvent.cost_micros), 0),
                func.count(),
                func.count().filter(UsageEvent.error.is_not(None), UsageEvent.error != "interrupted"),
                func.coalesce(func.bool_or(UsageEvent.priced.is_(False)), False),
            ).where(_between(UsageEvent.created_at, since, until))
        )
    ).one()
    asked = Message.role == MessageRole.USER
    talk = (
        await db.execute(
            select(
                func.count().filter(asked),
                func.count(Message.conversation_id.distinct()).filter(asked),
                func.count().filter(Message.rating == 1),
                func.count().filter(Message.rating == -1),
            ).where(_between(Message.created_at, since, until))
        )
    ).one()
    calls = (
        await db.execute(
            select(func.count(), func.count().filter(ToolCall.status == ToolCallStatus.FAILED)).where(
                _between(ToolCall.created_at, since, until)
            )
        )
    ).one()
    people = await db.scalar(
        select(func.count(UsageEvent.user_id.distinct())).where(_between(UsageEvent.created_at, since, until))
    )
    return Totals(
        cost_micros=usage[0],
        model_calls=usage[1],
        failed_model_calls=usage[2],
        has_unknown_prices=usage[3],
        questions=talk[0],
        conversations=talk[1],
        good_ratings=talk[2],
        bad_ratings=talk[3],
        tool_calls=calls[0],
        failed_tool_calls=calls[1],
        people=people or 0,
    )


async def _latency(db: AsyncSession, since: datetime) -> Latency:
    def measured(name: str) -> tuple[Any, Any]:
        value = cast(Message.timings[name].astext, Integer)
        return tuple(func.percentile_cont(part).within_group(value) for part in (0.5, 0.95))  # type: ignore[return-value]

    row = (
        await db.execute(
            select(*measured("first_text_ms"), *measured("run_ms"), *measured("first_audio_ms")).where(
                Message.role == MessageRole.ASSISTANT, Message.created_at >= since
            )
        )
    ).one()
    values = [round(value) if value is not None else None for value in row]
    return Latency(
        first_text_median=values[0],
        first_text_p95=values[1],
        answer_median=values[2],
        answer_p95=values[3],
        voice_median=values[4],
        voice_p95=values[5],
    )


async def _days(db: AsyncSession, timezone: str, first: date, last: date, since: datetime) -> list[DayUsage]:
    def day_of(column: Any) -> Any:
        return cast(func.timezone(timezone, column), Date)

    spent_on = day_of(UsageEvent.created_at)
    cost = func.coalesce(func.sum(UsageEvent.cost_micros).filter(UsageEvent.purpose == "chat"), 0)
    voice = func.coalesce(func.sum(UsageEvent.cost_micros).filter(UsageEvent.purpose == "voice"), 0)
    total = func.coalesce(func.sum(UsageEvent.cost_micros), 0)
    costs = {
        row[0]: row
        for row in await db.execute(
            select(spent_on, cost, voice, total).where(UsageEvent.created_at >= since).group_by(spent_on)
        )
    }
    asked_on = day_of(Message.created_at)
    questions = {
        row[0]: row[1]
        for row in await db.execute(
            select(asked_on, func.count())
            .where(Message.role == MessageRole.USER, Message.created_at >= since)
            .group_by(asked_on)
        )
    }
    result = []
    for offset in range((last - first).days + 1):
        day = first + timedelta(days=offset)
        _, chat_cost, voice_cost, all_cost = costs.get(day, (day, 0, 0, 0))
        result.append(
            DayUsage(
                day=day,
                chat_cost_micros=chat_cost,
                voice_cost_micros=voice_cost,
                other_cost_micros=all_cost - chat_cost - voice_cost,
                questions=questions.get(day, 0),
            )
        )
    return result


async def _people(db: AsyncSession, since: datetime) -> list[PersonUsage]:
    cost = func.sum(UsageEvent.cost_micros)
    # Several calls to the model belong to one question, so the questions are counted on their own.
    asked = (
        select(func.count())
        .select_from(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.role == MessageRole.USER, Message.created_at >= since, Conversation.user_id == User.id)
        .scalar_subquery()
    )
    rows = await db.execute(
        select(User, asked, func.coalesce(cost, 0))
        .join(UsageEvent, UsageEvent.user_id == User.id)
        .where(UsageEvent.created_at >= since)
        .group_by(User.id)
        .order_by(func.coalesce(cost, 0).desc(), User.full_name)
        .limit(_MOST_PEOPLE)
    )
    return [
        PersonUsage(user=PersonOut.model_validate(user), questions=questions or 0, cost_micros=spent)
        for user, questions, spent in rows
    ]


async def _models(db: AsyncSession, since: datetime) -> list[ModelUsage]:
    rows = await db.execute(
        select(
            UsageEvent.kind,
            UsageEvent.provider,
            UsageEvent.model,
            func.count(),
            func.count().filter(UsageEvent.error.is_not(None), UsageEvent.error != "interrupted"),
            func.sum(UsageEvent.input_tokens),
            func.sum(UsageEvent.cache_read_tokens),
            func.sum(UsageEvent.output_tokens),
            func.sum(UsageEvent.audio_ms),
            func.sum(UsageEvent.characters),
            func.sum(UsageEvent.cost_micros),
            func.bool_and(UsageEvent.priced),
        )
        .where(UsageEvent.created_at >= since)
        .group_by(UsageEvent.kind, UsageEvent.provider, UsageEvent.model)
        .order_by(func.sum(UsageEvent.cost_micros).desc(), func.count().desc())
    )
    names = tuple(ModelUsage.model_fields)
    return [ModelUsage(**dict(zip(names, row, strict=True))) for row in rows]


async def _tools(db: AsyncSession, since: datetime) -> list[ToolUsage]:
    def number(*conditions: Any) -> Any:
        return func.count().filter(*conditions)

    # A person said yes, whatever became of it afterwards.
    approved = ToolCall.decided_at.is_not(None) & ToolCall.status.not_in(
        (ToolCallStatus.DECLINED, ToolCallStatus.DENIED)
    )
    rows = await db.execute(
        select(
            ToolCall.tool_name,
            func.count(),
            number(ToolCall.status == ToolCallStatus.SUCCEEDED),
            number(ToolCall.status == ToolCallStatus.FAILED),
            number(approved),
            number(ToolCall.status == ToolCallStatus.DECLINED),
            number(ToolCall.status == ToolCallStatus.DENIED),
            func.percentile_cont(0.5).within_group(ToolCall.duration_ms),
        )
        .where(ToolCall.created_at >= since)
        .group_by(ToolCall.tool_name)
        .order_by(func.count().desc())
    )
    return [
        ToolUsage(
            name=row[0],
            title=TOOLS[row[0]].title if row[0] in TOOLS else row[0],
            calls=row[1],
            succeeded=row[2],
            failed=row[3],
            approved=row[4],
            declined=row[5],
            denied=row[6],
            duration_median=round(row[7]) if row[7] is not None else None,
        )
        for row in rows
    ]


async def _versions(db: AsyncSession, since: datetime) -> list[VersionUsage]:
    rows = await db.execute(
        select(
            Message.config_version,
            func.count(),
            func.count().filter(Message.rating == 1),
            func.count().filter(Message.rating == -1),
            func.coalesce(func.sum(Message.cost_micros), 0),
        )
        .where(
            Message.role == MessageRole.ASSISTANT,
            Message.created_at >= since,
            Message.config_version.is_not(None),
            # Only complete answers, not the steps on the way there.
            Message.stop_reason.not_in(("tool_use", "paused")),
        )
        .group_by(Message.config_version)
        .order_by(Message.config_version.desc())
    )
    names = tuple(VersionUsage.model_fields)
    return [VersionUsage(**dict(zip(names, row, strict=True))) for row in rows]
