from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.actor import Via
from app.models.base import Base, CreatedMixin, IdMixin, Said, TimestampMixin, enum_column
from app.models.person import User


class ConversationStatus(StrEnum):
    IDLE = "idle"
    AWAITING_APPROVAL = "awaiting_approval"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class ToolCallStatus(StrEnum):
    PENDING_APPROVAL = "pending_approval"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    # The person said no.
    DECLINED = "declined"
    # The permissions said no.
    DENIED = "denied"
    INTERRUPTED = "interrupted"

    @property
    def is_final(self) -> bool:
        return self not in (ToolCallStatus.PENDING_APPROVAL, ToolCallStatus.RUNNING)


class Conversation(IdMixin, TimestampMixin, Base):
    """Personal. Administrators can read the conversations of others, and doing so is logged."""

    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_user_id_last_message_at", "user_id", "last_message_at"),
        Index("ix_conversations_last_message_at", "last_message_at"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(120))
    # Where it began. Any conversation can go on by voice or in writing.
    channel: Mapped[Via] = mapped_column(enum_column(Via, "channel"), default=Via.CHAT)
    status: Mapped[ConversationStatus] = mapped_column(
        enum_column(ConversationStatus, "status"), default=ConversationStatus.IDLE
    )
    pinned: Mapped[bool] = mapped_column(default=False)
    last_message_at: Mapped[datetime] = mapped_column(server_default=func.now())

    user: Mapped[User] = relationship(lazy="raise")


class Message(IdMixin, CreatedMixin, Base):
    """One entry of the transcript, stored exactly as it was sent or received.

    Tool results are not messages of their own. They follow from ToolCall.

    `content` is JSON, not JSONB: JSONB reorders object keys, and the model API
    checks that earlier turns come back unchanged (it also keys the prompt cache
    on the exact bytes).
    """

    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "seq"),
        CheckConstraint("rating IN (-1, 1)", name="rating_is_up_or_down"),
        Index("ix_messages_created_at", "created_at"),
    )

    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    seq: Mapped[int]
    role: Mapped[MessageRole] = mapped_column(enum_column(MessageRole, "role"))
    via: Mapped[Via] = mapped_column(enum_column(Via, "via"), default=Via.CHAT)
    content: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    # Plain text for display and search.
    text: Mapped[str] = mapped_column(Text, default="")
    provider: Mapped[str | None] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(80))
    # Identifies the prompt, tools and model that produced an answer.
    fingerprint: Mapped[str | None] = mapped_column(String(16))
    config_version: Mapped[int | None]
    stop_reason: Mapped[str | None] = mapped_column(String(40))
    usage: Mapped[dict[str, Any] | None]
    cost_micros: Mapped[int] = mapped_column(BigInteger, default=0)
    # Milliseconds: the whole answer, the first word, and for voice the first sound.
    timings: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # Feedback from the person who asked.
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    rating_note: Mapped[str | None] = mapped_column(Text)


class ToolCall(IdMixin, CreatedMixin, Base):
    """Every tool the assistant asked for: what, with which input, who allowed it, what happened."""

    __tablename__ = "tool_calls"
    __table_args__ = (
        UniqueConstraint("message_id", "provider_call_id"),
        Index("ix_tool_calls_conversation_id_created_at", "conversation_id", "created_at"),
        Index("ix_tool_calls_tool_name_created_at", "tool_name", "created_at"),
        Index("ix_tool_calls_created_at", "created_at"),
    )

    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    message_id: Mapped[UUID] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    provider_call_id: Mapped[str] = mapped_column(String(128))
    position: Mapped[int]
    tool_name: Mapped[str] = mapped_column(String(64))
    input: Mapped[dict[str, Any]] = mapped_column(JSON)
    label: Mapped[str] = mapped_column(Said)
    status: Mapped[ToolCallStatus] = mapped_column(enum_column(ToolCallStatus, "status"))
    # Which permission applied: "auto", "ask" or "off".
    permission: Mapped[str] = mapped_column(String(8))
    # What makes this action special, so that a person always has to confirm it. In words, for the approval card.
    approval_reason: Mapped[str | None] = mapped_column(Said)
    # What will change, as pairs of label and value, for the approval card.
    preview: Mapped[list[dict[str, Any]]] = mapped_column(Said, default=list)
    # The version of what is going to happen, if that has versions. An OK is good for exactly this one.
    basis: Mapped[str | None] = mapped_column(String(80))
    decided_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None]
    # "chat" for a click, "voice" for a spoken yes or no.
    decided_via: Mapped[Via | None] = mapped_column(enum_column(Via, "decided_via"))
    # What the model was told, and the short version shown to people.
    output: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Said)
    links: Mapped[list[dict[str, Any]]] = mapped_column(Said, default=list)
    duration_ms: Mapped[int | None]
