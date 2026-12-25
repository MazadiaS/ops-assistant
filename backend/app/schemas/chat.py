"""Conversations with the assistant."""

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from app.core.actor import Via
from app.models.conversation import ConversationStatus, MessageRole, ToolCallStatus
from app.schemas.common import Input, LinkOut, PersonOut, Schema, Told
from app.schemas.tools import ToolAccess

Channel = Literal["chat", "voice"]


class ChatIn(Input):
    message: Annotated[str, StringConstraints(min_length=1, max_length=20_000)]
    # Left out: start a new conversation.
    conversation_id: UUID | None = None


class DecisionIn(Input):
    approved: bool


class ConversationUpdate(Input):
    """Only what is sent is changed."""

    title: Annotated[str, StringConstraints(min_length=1, max_length=120)] | None = None
    pinned: bool | None = None


class RatingIn(Input):
    # 1 helped, -1 did not help, null takes the rating back.
    rating: Literal[-1, 1] | None
    note: Annotated[str, StringConstraints(max_length=1_000)] = ""


class FactOut(Schema):
    label: Told
    value: Told
    before: Told | None = None


class ToolCallOut(Schema):
    """Something the assistant did, or wants to do."""

    id: UUID
    tool_name: str
    label: Told
    # Everything the tool was told.
    input: dict[str, Any]
    # What will change, in words. Shown in full before a person approves.
    preview: list[FactOut]
    status: ToolCallStatus
    # "auto", "ask" or "off"
    permission: str
    approval_reason: Told | None
    decided_at: datetime | None
    decided_via: Via | None
    summary: Told | None
    links: list[LinkOut]
    duration_ms: int | None
    created_at: datetime


class TextPart(Schema):
    type: Literal["text"] = "text"
    text: str


class NotePart(Schema):
    """A short remark between actions."""

    type: Literal["note"] = "note"
    text: str


class ToolPart(Schema):
    type: Literal["tool"] = "tool"
    call: ToolCallOut


class MessageOut(Schema):
    id: UUID
    role: MessageRole
    via: Via
    parts: list[Annotated[TextPart | NotePart | ToolPart, Field(discriminator="type")]]
    # "interrupted" when the person pressed stop, "max_tokens" when the answer was cut off.
    stop_reason: str | None
    model: str | None
    rating: int | None
    created_at: datetime


class ConversationOut(Schema):
    id: UUID
    title: str
    channel: Via
    status: ConversationStatus
    pinned: bool
    created_at: datetime
    last_message_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
    # The assistant is at work in it, for whoever opens it now. A live event says when it has finished.
    is_working: bool


class VoiceInfo(Schema):
    """How speech is turned into text and back. "browser" means that the browser has to do it."""

    stt: str
    tts: str
    # What is said in another language is not understood.
    only_english: bool
    # What somebody can say, for example.
    suggestions: list[Told]
    max_utterance_seconds: int


class AssistantStatus(Schema):
    # "demo": a script answers instead of a model.
    state: Literal["ready", "demo", "not_configured"]
    model: str | None
    tools: list[ToolAccess]
    suggestions: list[Told]
    voice: VoiceInfo


# --- For administrators ------------------------------------------------------


class AdminMessageOut(MessageOut):
    provider: str | None
    config_version: int | None
    cost_micros: int
    timings: dict[str, Any]
    usage: dict[str, Any] | None
    rating_note: str | None


class AdminConversationOut(ConversationOut):
    user: PersonOut
    question_count: int
    tool_call_count: int
    cost_micros: int
    # How many answers did not help.
    bad_ratings: int


class AdminConversationDetail(AdminConversationOut):
    messages: list[AdminMessageOut]
