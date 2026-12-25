from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.actor import Role, Via
from app.models.base import Base, CreatedMixin, IdMixin, Said, TimestampMixin, enum_column
from app.models.client import Client
from app.models.person import Team, User


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_final(self) -> bool:
        return self not in (RunStatus.QUEUED, RunStatus.RUNNING)


class StepStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"


class Workflow(IdMixin, TimestampMixin, Base):
    """An internal automation: a list of steps with typed inputs. See app/schemas/workflows.py."""

    __tablename__ = "workflows"
    __table_args__ = (CheckConstraint("version > 0", name="version_positive"),)

    name: Mapped[str] = mapped_column(String(120), unique=True)
    # Also what the assistant reads to decide whether this is the right one.
    description: Mapped[str] = mapped_column(Text, default="")
    inputs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    min_role: Mapped[Role] = mapped_column(enum_column(Role, "min_role"), default=Role.SUPPORT)
    # Only for this team, or for everybody.
    team_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"), index=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    version: Mapped[int] = mapped_column(default=1)
    # Webhook steps sign what they send with this.
    signing_secret_encrypted: Mapped[str] = mapped_column(Text)
    updated_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    team: Mapped[Team | None] = relationship(lazy="raise")


class WorkflowRun(IdMixin, CreatedMixin, Base):
    __tablename__ = "workflow_runs"
    __table_args__ = (
        Index("ix_workflow_runs_created_at", "created_at"),
        Index("ix_workflow_runs_workflow_id_created_at", "workflow_id", "created_at"),
        Index("ix_workflow_runs_status_next_attempt_at", "status", "next_attempt_at"),
    )

    workflow_id: Mapped[UUID] = mapped_column(ForeignKey("workflows.id", ondelete="CASCADE"))
    # The name and steps as they were when it started. Editing the workflow does not change a run.
    workflow_name: Mapped[str] = mapped_column(String(120))
    workflow_version: Mapped[int]
    # Who could start it. What was filled in is none of the business of anybody below that.
    min_role: Mapped[Role] = mapped_column(enum_column(Role, "min_role"), default=Role.SUPPORT)
    inputs: Mapped[dict[str, Any]] = mapped_column(default=dict)
    status: Mapped[RunStatus] = mapped_column(enum_column(RunStatus, "status"), default=RunStatus.QUEUED)
    started_by_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    via: Mapped[Via] = mapped_column(enum_column(Via, "via"), default=Via.APP)
    team_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id", ondelete="SET NULL"), index=True)
    client_id: Mapped[UUID | None] = mapped_column(ForeignKey("clients.id", ondelete="SET NULL"), index=True)
    conversation_id: Mapped[UUID | None]
    error: Mapped[str | None] = mapped_column(Said)
    # When a worker should look at it next. While one is busy with it, this lies a little in the future.
    next_attempt_at: Mapped[datetime | None]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]

    started_by: Mapped[User] = relationship(lazy="raise")
    client: Mapped[Client | None] = relationship(lazy="raise")
    steps: Mapped[list["WorkflowRunStep"]] = relationship(
        lazy="raise", order_by="WorkflowRunStep.position", passive_deletes=True
    )


class WorkflowRunStep(IdMixin, Base):
    __tablename__ = "workflow_run_steps"
    __table_args__ = (UniqueConstraint("run_id", "position"),)

    run_id: Mapped[UUID] = mapped_column(ForeignKey("workflow_runs.id", ondelete="CASCADE"))
    position: Mapped[int]
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)
    label: Mapped[str] = mapped_column(String(200))
    status: Mapped[StepStatus] = mapped_column(enum_column(StepStatus, "status"), default=StepStatus.PENDING)
    attempts: Mapped[int] = mapped_column(default=0)
    # What the step produced; later steps can refer to it.
    output: Mapped[dict[str, Any]] = mapped_column(default=dict)
    summary: Mapped[str | None] = mapped_column(Said)
    link: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(Said)
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
