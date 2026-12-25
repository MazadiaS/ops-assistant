"""Conversations with the assistant in writing. Answers arrive as server-sent events."""

from functools import partial
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor, Via
from app.core.config import get_settings
from app.core.deps import CurrentActor, Db, Limit, Offset
from app.core.language import Sentence, reader, say
from app.core.redis import check_rate_limit
from app.core.sse import EventStreamResponse, event_stream
from app.models import Conversation, Permission
from app.schemas.chat import (
    AssistantStatus,
    Channel,
    ChatIn,
    ConversationDetail,
    ConversationOut,
    ConversationUpdate,
    DecisionIn,
    RatingIn,
    VoiceInfo,
)
from app.schemas.common import Page
from app.schemas.events import AgentEvents
from app.services import (
    agent_service,
    assistant_service,
    conversation_service,
    permission_service,
    usage_service,
)
from app.services.agent_service import Assignment
from app.services.llm.base import Provider
from app.services.llm.factory import choose_model, find_provider, get_provider
from app.services.speech import factory as speech

router = APIRouter(prefix="/chat", tags=["Chat"])

_EVENTS = """

Answers with server-sent events. The schema lists the data of each event by its name. The last one is
`run.finished` or `error`. If a run finishes as `awaiting_approval`, an action needs a decision.

Without a connection the assistant goes on, and the conversation has the answer later."""
_STREAM: dict[int | str, dict[str, Any]] = {200: {"model": AgentEvents}}


@router.get("/status")
async def read_status(actor: CurrentActor, db: Db) -> AssistantStatus:
    """What the assistant can do for this person right now."""
    provider = find_provider()
    setup = await assistant_service.current(db)
    tools = await permission_service.describe_access(db, actor)
    suggestions = setup.suggestions_for([tool.name for tool in tools if tool.permission is not Permission.OFF])
    only_english = await speech.is_only_english()
    return AssistantStatus(
        state="not_configured" if provider is None else "demo" if provider.name == "demo" else "ready",
        model=choose_model(provider, setup.model) if provider else None,
        tools=tools,
        suggestions=suggestions,
        voice=VoiceInfo(
            stt=await speech.stt_name(),
            tts=await speech.tts_name(),
            only_english=only_english,
            suggestions=_in_english(suggestions) if only_english else suggestions,
            max_utterance_seconds=get_settings().voice_max_utterance_seconds,
        ),
    )


def _in_english(suggestions: list[str]) -> list[str]:
    """What a company has written itself is probably in the language of its people. Only ours are surely English."""
    if reader.get() == "en":
        return suggestions
    return [str(one) for one in suggestions if isinstance(one, Sentence)]


async def _prepare(actor: Actor) -> Provider:
    """Problems that can be known in advance become a normal HTTP error instead of a stream."""
    provider = get_provider()
    await check_rate_limit(
        f"assistant:{actor.user_id}",
        limit=get_settings().messages_per_minute,
        window_seconds=60,
        message=say("You are sending messages very quickly. Please wait a moment."),
    )
    return provider


async def _assignment(db: AsyncSession, actor: Actor, provider: Provider, conversation: Conversation) -> Assignment:
    return Assignment(provider, await assistant_service.current(db), actor.through(Via.CHAT), conversation)


@router.post(
    "", response_class=EventStreamResponse, responses=_STREAM, description="Send a message to the assistant." + _EVENTS
)
async def send_message(body: ChatIn, actor: CurrentActor, db: Db) -> EventStreamResponse:
    provider = await _prepare(actor)
    await usage_service.require_budget(actor)
    if body.conversation_id:
        conversation = await conversation_service.find(db, actor, body.conversation_id)
    else:
        conversation = await conversation_service.start(db, actor.through(Via.CHAT), body.message)
    assignment = await _assignment(db, actor, provider, conversation)
    work = partial(agent_service.answer, assignment=assignment, text=body.message)
    return await event_stream(work, goes_on_alone=True)


@router.post(
    "/actions/{call_id}/decision",
    response_class=EventStreamResponse,
    responses=_STREAM,
    description="Approve or decline an action the assistant wants to take." + _EVENTS,
)
async def decide(call_id: UUID, body: DecisionIn, actor: CurrentActor, db: Db) -> EventStreamResponse:
    conversation = await conversation_service.find_by_call(db, actor, call_id)
    # Not the budget: the decision itself costs nothing, and otherwise the question would stay open.
    provider = await _prepare(actor)
    assignment = await _assignment(db, actor, provider, conversation)
    work = partial(agent_service.decide, assignment=assignment, call_id=call_id, approved=body.approved)
    return await event_stream(work, goes_on_alone=True)


@router.post(
    "/conversations/{conversation_id}/retry",
    response_class=EventStreamResponse,
    responses=_STREAM,
    description="Continue after an error, without sending the message again." + _EVENTS,
)
async def retry(conversation_id: UUID, actor: CurrentActor, db: Db) -> EventStreamResponse:
    conversation = await conversation_service.find(db, actor, conversation_id)
    provider = await _prepare(actor)
    await usage_service.require_budget(actor)
    assignment = await _assignment(db, actor, provider, conversation)
    return await event_stream(partial(agent_service.retry, assignment=assignment), goes_on_alone=True)


@router.post("/conversations/{conversation_id}/stop", status_code=status.HTTP_204_NO_CONTENT)
async def stop(conversation_id: UUID, actor: CurrentActor, db: Db) -> None:
    """Stop the answer that is being written. What has been written so far stays, and so does what has been done.

    Closing the connection does not stop it."""
    await conversation_service.stop(db, actor, conversation_id)


# --- Stored conversations ----------------------------------------------------


@router.get("/conversations")
async def list_conversations(
    actor: CurrentActor,
    db: Db,
    q: Annotated[str, Query(max_length=200)] = "",
    channel: Channel | None = None,
    limit: Limit = 30,
    offset: Offset = 0,
) -> Page[ConversationOut]:
    """The own ones, pinned first. The search looks into titles and messages."""
    return await conversation_service.list_mine(
        db, actor, search=q.strip(), channel=Via(channel) if channel else None, limit=limit, offset=offset
    )


@router.get("/conversations/{conversation_id}")
async def read_conversation(conversation_id: UUID, actor: CurrentActor, db: Db) -> ConversationDetail:
    return await conversation_service.read(db, actor, conversation_id)


@router.patch("/conversations/{conversation_id}")
async def change_conversation(
    conversation_id: UUID, body: ConversationUpdate, actor: CurrentActor, db: Db
) -> ConversationOut:
    return await conversation_service.change(db, actor, conversation_id, body)


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conversation_id: UUID, actor: CurrentActor, db: Db) -> None:
    await conversation_service.delete(db, actor, conversation_id)


@router.put("/messages/{message_id}/rating", status_code=status.HTTP_204_NO_CONTENT)
async def rate_message(message_id: UUID, body: RatingIn, actor: CurrentActor, db: Db) -> None:
    """Whether an answer helped. Administrators see it next to the version of the assistant that gave it."""
    await conversation_service.rate(db, actor, message_id, body)
