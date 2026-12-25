from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedMixin, IdMixin, TimestampMixin, enum_column


class UsageKind(StrEnum):
    LLM = "llm"
    STT = "stt"
    TTS = "tts"


class UsageEvent(IdMixin, CreatedMixin, Base):
    """One call to a model, with what it cost and how long it took."""

    __tablename__ = "usage_events"
    __table_args__ = (
        Index("ix_usage_events_created_at", "created_at"),
        Index("ix_usage_events_user_id_created_at", "user_id", "created_at"),
        Index("ix_usage_events_conversation_id", "conversation_id"),
    )

    kind: Mapped[UsageKind] = mapped_column(enum_column(UsageKind, "kind"))
    # What it was for: "chat", "voice", "title", "sandbox", "evaluation".
    purpose: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(80))
    # Costs stay when a conversation is deleted or a person leaves.
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    conversation_id: Mapped[UUID | None] = mapped_column(ForeignKey("conversations.id", ondelete="SET NULL"))
    config_version: Mapped[int | None]
    input_tokens: Mapped[int] = mapped_column(default=0)
    cache_read_tokens: Mapped[int] = mapped_column(default=0)
    cache_write_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    audio_ms: Mapped[int] = mapped_column(default=0)
    characters: Mapped[int] = mapped_column(default=0)
    # Millionths of a US dollar.
    cost_micros: Mapped[int] = mapped_column(BigInteger, default=0)
    # False when the price of the model is not known, so the cost above is a guess of zero.
    priced: Mapped[bool] = mapped_column(default=True)
    latency_ms: Mapped[int | None]
    first_result_ms: Mapped[int | None]
    # Empty when it worked, otherwise the kind of error.
    error: Mapped[str | None] = mapped_column(String(40))


class CompanySettings(TimestampMixin, Base):
    """Settings that administrators change in the interface. Always exactly one row."""

    __tablename__ = "company_settings"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    company_name: Mapped[str] = mapped_column(String(120), default="Your company")
    # What the company does, for the assistant.
    company_about: Mapped[str] = mapped_column(String(1000), default="")
    # US dollars. Empty means no limit.
    monthly_budget: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    daily_budget_per_person: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    # Conversations are deleted this many days after the last message. Empty means never.
    keep_conversations_days: Mapped[int | None]
    updated_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
