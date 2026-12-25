from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.actor import Via
from app.models.base import Base, CreatedMixin, IdMixin, Said, enum_column
from app.models.client import Client


class LogKind(StrEnum):
    # What happened with clients, tasks and documents. Everybody sees it for their teams.
    WORK = "work"
    # Sign-ins, permissions, what the assistant looked up or was refused. Only administrators see it.
    AUDIT = "audit"


class ActivityLog(IdMixin, CreatedMixin, Base):
    """The record of every action. Append-only: the application's database role can neither
    change nor delete rows here, and a trigger refuses it for every other role too."""

    __tablename__ = "activity_logs"
    __table_args__ = (
        Index("ix_activity_logs_created_at", "created_at"),
        Index("ix_activity_logs_team_id_created_at", "team_id", "created_at"),
        Index("ix_activity_logs_client_id_created_at", "client_id", "created_at"),
        Index("ix_activity_logs_actor_id_created_at", "actor_id", "created_at"),
        Index("ix_activity_logs_entity", "entity_type", "entity_id"),
    )
    # Do not ask Postgres to return the new row: whoever writes to the log may not read it.
    __mapper_args__ = {"eager_defaults": False}

    kind: Mapped[LogKind] = mapped_column(enum_column(LogKind, "kind"))
    via: Mapped[Via] = mapped_column(enum_column(Via, "via"))
    # For what the assistant does, this is the person it was working for. No foreign keys in
    # this table: a log must not change because something it mentions was deleted.
    actor_id: Mapped[UUID | None]
    actor_name: Mapped[str] = mapped_column(String(120))
    action: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str | None] = mapped_column(String(32))
    entity_id: Mapped[UUID | None]
    entity_label: Mapped[str | None] = mapped_column(String(255))
    team_id: Mapped[UUID | None]
    client_id: Mapped[UUID | None]
    # With its name of today. None as well when it was deleted, or belongs to another team by now.
    client: Mapped[Client | None] = relationship(
        primaryjoin="foreign(ActivityLog.client_id) == Client.id", viewonly=True, lazy="raise"
    )
    summary: Mapped[str] = mapped_column(Said)
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    conversation_id: Mapped[UUID | None]
    tool_call_id: Mapped[UUID | None]
    request_id: Mapped[str | None] = mapped_column(String(64))
    ip: Mapped[str | None] = mapped_column(String(64))


class Notification(IdMixin, CreatedMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user_id_created_at", "user_id", "created_at"),)
    # As above: people write notifications for others.
    __mapper_args__ = {"eager_defaults": False}

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(Said)
    body: Mapped[str] = mapped_column(Said, default="")
    link: Mapped[str | None] = mapped_column(String(300))
    read_at: Mapped[datetime | None]
