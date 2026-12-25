from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Sequence, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.actor import Via
from app.models.base import Base, CreatedMixin, IdMixin, TimestampMixin, enum_column
from app.models.client import Client
from app.models.person import Team, User

# People say and type these numbers, so they start where they are easy to tell apart.
task_number_seq = Sequence("task_number_seq", start=1001, metadata=Base.metadata)


class TaskStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    WAITING = "waiting"
    DONE = "done"
    CANCELLED = "cancelled"

    @property
    def is_closed(self) -> bool:
        return self in (TaskStatus.DONE, TaskStatus.CANCELLED)


class TaskPriority(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class TaskKind(StrEnum):
    INCIDENT = "incident"
    REQUEST = "request"
    FOLLOW_UP = "follow_up"
    INTERNAL = "internal"


class Task(IdMixin, TimestampMixin, Base):
    """A piece of work. "Ticket" means the same thing."""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("(status IN ('done', 'cancelled')) = (closed_at IS NOT NULL)", name="closed_at_matches_status"),
        Index("ix_tasks_team_id_status_due_on", "team_id", "status", "due_on"),
        Index("ix_tasks_client_id_created_at", "client_id", "created_at"),
        Index("ix_tasks_assignee_id_status", "assignee_id", "status"),
        Index("ix_tasks_title_trgm", "title", postgresql_using="gin", postgresql_ops={"title": "gin_trgm_ops"}),
    )

    number: Mapped[int] = mapped_column(task_number_seq, server_default=task_number_seq.next_value(), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[TaskKind] = mapped_column(enum_column(TaskKind, "kind"), default=TaskKind.REQUEST)
    status: Mapped[TaskStatus] = mapped_column(enum_column(TaskStatus, "status"), default=TaskStatus.OPEN)
    priority: Mapped[TaskPriority] = mapped_column(enum_column(TaskPriority, "priority"), default=TaskPriority.NORMAL)
    due_on: Mapped[date | None]
    closed_at: Mapped[datetime | None]
    team_id: Mapped[UUID] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"))
    client_id: Mapped[UUID | None] = mapped_column(ForeignKey("clients.id", ondelete="RESTRICT"))
    assignee_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_via: Mapped[Via] = mapped_column(enum_column(Via, "created_via"), default=Via.APP)

    team: Mapped[Team] = relationship(lazy="raise")
    client: Mapped[Client | None] = relationship(lazy="raise")
    assignee: Mapped[User | None] = relationship(foreign_keys=[assignee_id], lazy="raise")
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id], lazy="raise")


class TaskComment(IdMixin, CreatedMixin, Base):
    __tablename__ = "task_comments"
    __table_args__ = (Index("ix_task_comments_task_id_created_at", "task_id", "created_at"),)

    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    author_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_via: Mapped[Via] = mapped_column(enum_column(Via, "created_via"), default=Via.APP)
    body: Mapped[str] = mapped_column(Text)
    edited_at: Mapped[datetime | None]

    author: Mapped[User | None] = relationship(lazy="raise")
