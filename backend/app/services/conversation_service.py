"""Stored conversations with the assistant: listing, reading, renaming, rating, deleting."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, Select, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.actor import Actor, Via
from app.core.db import commit
from app.core.errors import InvalidInput, NotFound
from app.core.language import say
from app.core.redis import is_held, request_stop
from app.models import Conversation, Message, MessageRole, ToolCall
from app.schemas.chat import (
    AdminConversationDetail,
    AdminConversationOut,
    AdminMessageOut,
    ConversationDetail,
    ConversationOut,
    ConversationUpdate,
    MessageOut,
    NotePart,
    RatingIn,
    TextPart,
    ToolCallOut,
    ToolPart,
)
from app.schemas.common import Page, PersonOut
from app.services import activity_service
from app.services.access import like
from app.services.llm import base

Transcript = tuple[list[Message], dict[UUID, list[ToolCall]]]


async def find(db: AsyncSession, actor: Actor, conversation_id: UUID, *, lock: bool = False) -> Conversation:
    """Conversations are personal. Administrators read those of others with read_any()."""
    statement = select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == actor.user_id)
    conversation = await db.scalar(statement.with_for_update() if lock else statement)
    if conversation is None:
        raise NotFound(say("This conversation does not exist."))
    return conversation


def lock_of(conversation_id: UUID) -> str:
    """Held while the assistant works in it. So it also says whether it does."""
    return f"conversation:{conversation_id}"


async def stop(db: AsyncSession, actor: Actor, conversation_id: UUID) -> None:
    await find(db, actor, conversation_id)
    await request_stop(lock_of(conversation_id))


async def find_by_call(db: AsyncSession, actor: Actor, call_id: UUID) -> Conversation:
    conversation_id = await db.scalar(select(ToolCall.conversation_id).where(ToolCall.id == call_id))
    if conversation_id is None:
        raise NotFound(say("This action does not exist."))
    return await find(db, actor, conversation_id)


def title_from(first_message: str) -> str:
    line = " ".join(first_message.split())
    return line if len(line) <= 80 else line[:80].rsplit(" ", 1)[0] + "…"


async def start(db: AsyncSession, actor: Actor, first_message: str) -> Conversation:
    assert actor.user_id is not None
    conversation = Conversation(
        id=uuid4(),
        user_id=actor.user_id,
        title=title_from(first_message),
        channel=Via.VOICE if actor.via is Via.VOICE else Via.CHAT,
    )
    db.add(conversation)
    await db.flush()
    await db.refresh(conversation)
    await commit(db)
    return conversation


async def list_mine(
    db: AsyncSession, actor: Actor, *, search: str = "", channel: Via | None = None, limit: int, offset: int
) -> Page[ConversationOut]:
    conditions = [Conversation.user_id == actor.user_id]
    if search:
        conditions.append(_mentions(search))
    if channel:
        conditions.append(Conversation.channel == channel)
    total = await db.scalar(select(func.count()).select_from(Conversation).where(*conditions))
    rows = await db.scalars(
        select(Conversation)
        .where(*conditions)
        .order_by(Conversation.pinned.desc(), Conversation.last_message_at.desc(), Conversation.id)
        .limit(limit)
        .offset(offset)
    )
    return Page(items=[ConversationOut.model_validate(row) for row in rows], total=total or 0)


def _mentions(search: str) -> ColumnElement[bool]:
    in_messages = select(Message.conversation_id).where(Message.text.ilike(like(search)))
    return or_(Conversation.title.ilike(like(search)), Conversation.id.in_(in_messages))


async def read(db: AsyncSession, actor: Actor, conversation_id: UUID) -> ConversationDetail:
    conversation = await find(db, actor, conversation_id)
    # First, or an answer that is finished in between would be missing and not announced either.
    is_working = await is_held(lock_of(conversation_id))
    messages, calls = await load_transcript(db, conversation_id)
    return ConversationDetail(
        **ConversationOut.model_validate(conversation).model_dump(),
        messages=[message_out(message, calls.get(message.id, [])) for message in messages],
        is_working=is_working,
    )


async def change(db: AsyncSession, actor: Actor, conversation_id: UUID, data: ConversationUpdate) -> ConversationOut:
    conversation = await find(db, actor, conversation_id, lock=True)
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(conversation, field, value)
    await db.flush()
    await db.refresh(conversation)
    await commit(db)
    return ConversationOut.model_validate(conversation)


async def delete(db: AsyncSession, actor: Actor, conversation_id: UUID) -> None:
    conversation = await find(db, actor, conversation_id, lock=True)
    # What was said is gone. That it was deleted, and what the assistant did, stays in the log.
    activity_service.audit(
        db,
        actor,
        "conversation.deleted",
        say("Deleted a conversation with the assistant"),
        entity=("conversation", conversation.id, conversation.created_at.date().isoformat()),
    )
    await db.delete(conversation)
    await commit(db)


async def rate(db: AsyncSession, actor: Actor, message_id: UUID, data: RatingIn) -> None:
    message = await db.scalar(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Message.id == message_id, Conversation.user_id == actor.user_id)
        .with_for_update(of=Message)
    )
    if message is None:
        raise NotFound(say("This message does not exist."))
    if message.role is not MessageRole.ASSISTANT:
        raise InvalidInput(say("Only answers of the assistant can be rated."))
    message.rating = data.rating
    message.rating_note = data.note or None if data.rating else None
    await commit(db)


# --- Transcripts -------------------------------------------------------------


async def load_transcript(db: AsyncSession, conversation_id: UUID) -> Transcript:
    messages = await db.scalars(select(Message).where(Message.conversation_id == conversation_id).order_by(Message.seq))
    calls: dict[UUID, list[ToolCall]] = defaultdict(list)
    for call in await db.scalars(
        select(ToolCall)
        .where(ToolCall.conversation_id == conversation_id)
        .order_by(ToolCall.message_id, ToolCall.position)
    ):
        calls[call.message_id].append(call)
    return list(messages), calls


def _parts(message: Message, calls: Sequence[ToolCall]) -> list[TextPart | NotePart | ToolPart]:
    by_call_id = {call.provider_call_id: call for call in calls}
    parts: list[TextPart | NotePart | ToolPart] = []
    if message.role is MessageRole.ASSISTANT:
        for kind, value in base.describe(message.content):
            if kind == "tool":
                if call := by_call_id.get(value):
                    parts.append(ToolPart(call=ToolCallOut.model_validate(call)))
            else:
                parts.append(TextPart(text=value) if kind == "text" else NotePart(text=value))
    if not parts and message.text:
        # What the person typed, without the context we added; or a message of our own.
        parts.append(TextPart(text=message.text))
    return parts


def message_out(message: Message, calls: Sequence[ToolCall]) -> MessageOut:
    return MessageOut(**_shown(message, calls))


def _shown(message: Message, calls: Sequence[ToolCall]) -> dict[str, Any]:
    return {
        "id": message.id,
        "role": message.role,
        "via": message.via,
        "parts": _parts(message, calls),
        "stop_reason": message.stop_reason,
        "model": message.model,
        "rating": message.rating,
        "created_at": message.created_at,
    }


async def add_timings(db: AsyncSession, message_id: UUID, **timings: int) -> None:
    """Measured after the message was stored, such as when the first sound was sent."""
    await db.execute(update(Message).where(Message.id == message_id).values(timings=Message.timings.concat(timings)))
    await commit(db)


# --- For administrators ------------------------------------------------------


def _select_all() -> Select[Conversation, int, int, int, int]:
    def total(expression: Any, *conditions: ColumnElement[bool]) -> Any:
        return select(expression).where(Message.conversation_id == Conversation.id, *conditions).scalar_subquery()

    calls = select(func.count()).where(ToolCall.conversation_id == Conversation.id).scalar_subquery()
    return select(
        Conversation,
        total(func.count(), Message.role == MessageRole.USER),
        calls,
        total(func.coalesce(func.sum(Message.cost_micros), 0)),
        total(func.count(), Message.rating == -1),
    ).options(joinedload(Conversation.user))


def _admin_out(conversation: Conversation, questions: int, calls: int, cost: int, bad: int) -> AdminConversationOut:
    return AdminConversationOut(
        **ConversationOut.model_validate(conversation).model_dump(),
        user=PersonOut.model_validate(conversation.user),
        question_count=questions,
        tool_call_count=calls,
        cost_micros=cost,
        bad_ratings=bad,
    )


async def list_all(
    db: AsyncSession,
    actor: Actor,
    *,
    search: str = "",
    user_id: UUID | None = None,
    channel: Via | None = None,
    tool_name: str | None = None,
    badly_rated: bool = False,
    since: datetime | None = None,
    limit: int,
    offset: int,
) -> Page[AdminConversationOut]:
    conditions: list[ColumnElement[bool]] = []
    if search:
        conditions.append(_mentions(search))
    if user_id:
        conditions.append(Conversation.user_id == user_id)
    if channel:
        conditions.append(Conversation.channel == channel)
    # With a period, it is about what happened in it: an answer of last year is not among those of this week.
    if tool_name:
        used = select(ToolCall.conversation_id).where(ToolCall.tool_name == tool_name)
        conditions.append(Conversation.id.in_(used.where(ToolCall.created_at >= since) if since else used))
    if badly_rated:
        rated = select(Message.conversation_id).where(Message.rating == -1)
        conditions.append(Conversation.id.in_(rated.where(Message.created_at >= since) if since else rated))
    if since:
        conditions.append(Conversation.last_message_at >= since)
    total = await db.scalar(select(func.count()).select_from(Conversation).where(*conditions))
    rows = await db.execute(
        _select_all()
        .where(*conditions)
        .order_by(Conversation.last_message_at.desc(), Conversation.id)
        .limit(limit)
        .offset(offset)
    )
    page = Page[AdminConversationOut](items=[_admin_out(*row) for row in rows], total=total or 0)
    if search and not offset:
        # What somebody looks for in other people's conversations says as much as which of them they open.
        activity_service.audit(
            db, actor, "conversation.searched", say("Searched all conversations for “{search}”", search=search)
        )
        await commit(db)
    return page


async def read_any(db: AsyncSession, actor: Actor, conversation_id: UUID) -> AdminConversationDetail:
    """The conversation of somebody else. That an administrator has read it is logged."""
    row = (await db.execute(_select_all().where(Conversation.id == conversation_id))).one_or_none()
    if row is None:
        raise NotFound(say("This conversation does not exist."))
    conversation = row[0]
    messages, calls = await load_transcript(db, conversation_id)
    if conversation.user_id != actor.user_id:
        activity_service.audit(
            db,
            actor,
            "conversation.read",
            say("Read a conversation of {name}", name=conversation.user.full_name),
            entity=("conversation", conversation.id, conversation.title),
        )
        await commit(db)
    return AdminConversationDetail(
        **_admin_out(*row).model_dump(),
        messages=[
            AdminMessageOut(
                **_shown(message, calls.get(message.id, [])),
                provider=message.provider,
                config_version=message.config_version,
                cost_micros=message.cost_micros,
                timings=message.timings,
                usage=message.usage,
                rating_note=message.rating_note,
            )
            for message in messages
        ],
    )
