from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.actor import Role
from app.models.base import Base, CreatedMixin, IdMixin, Said, TimestampMixin, enum_column
from app.models.person import User


class ConfigStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class AgentConfig(IdMixin, TimestampMixin, Base):
    """One version of the assistant: its prompt, model and limits.

    A published version never changes. Editing makes a draft, publishing it archives the
    one before, and every answer stores the version that produced it. What the assistant
    may do is not part of this: see ToolPolicy.
    """

    __tablename__ = "agent_configs"
    __table_args__ = (
        Index("uq_agent_configs_published", "status", unique=True, postgresql_where=text("status = 'published'")),
        Index("uq_agent_configs_draft", "status", unique=True, postgresql_where=text("status = 'draft'")),
        CheckConstraint("max_steps BETWEEN 1 AND 50", name="max_steps_range"),
    )

    version: Mapped[int] = mapped_column(unique=True)
    status: Mapped[ConfigStatus] = mapped_column(enum_column(ConfigStatus, "status"), default=ConfigStatus.DRAFT)
    note: Mapped[str] = mapped_column(Said, default="")
    system_prompt: Mapped[str] = mapped_column(Text)
    # Added when somebody speaks instead of types.
    voice_prompt: Mapped[str] = mapped_column(Text, default="")
    # Empty means the default model of the connected provider.
    model: Mapped[str | None] = mapped_column(String(80))
    effort: Mapped[str] = mapped_column(String(10), default="medium")
    voice_model: Mapped[str | None] = mapped_column(String(80))
    voice_effort: Mapped[str] = mapped_column(String(10), default="low")
    max_steps: Mapped[int] = mapped_column(default=12)
    max_output_tokens: Mapped[int] = mapped_column(default=16_000)
    # Replaces the built-in description of a tool, by tool name.
    tool_descriptions: Mapped[dict[str, str]] = mapped_column(default=dict)
    # Shown on an empty conversation.
    suggestions: Mapped[list[str]] = mapped_column(default=list)
    created_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    published_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    published_at: Mapped[datetime | None]

    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id], lazy="raise")
    published_by: Mapped[User | None] = relationship(foreign_keys=[published_by_id], lazy="raise")


class Permission(StrEnum):
    # The assistant cannot call it, and only knows that it is switched off.
    OFF = "off"
    # It prepares the action, and the person confirms it.
    ASK = "ask"
    AUTO = "auto"


class ToolPolicy(IdMixin, TimestampMixin, Base):
    """What the assistant may do for people of a role. Without a row, the tool's own default applies."""

    __tablename__ = "tool_policies"
    __table_args__ = (UniqueConstraint("role", "tool_name"),)

    role: Mapped[Role] = mapped_column(enum_column(Role, "role"))
    tool_name: Mapped[str] = mapped_column(String(64))
    permission: Mapped[Permission] = mapped_column(enum_column(Permission, "permission"))
    updated_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ToolException(IdMixin, CreatedMixin, Base):
    """An exception for one person. It goes before the policy of the role."""

    __tablename__ = "tool_exceptions"
    __table_args__ = (UniqueConstraint("user_id", "tool_name"),)

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    tool_name: Mapped[str] = mapped_column(String(64))
    permission: Mapped[Permission] = mapped_column(enum_column(Permission, "permission"))
    reason: Mapped[str] = mapped_column(String(300), default="")
    created_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    user: Mapped[User] = relationship(foreign_keys=[user_id], lazy="raise")
