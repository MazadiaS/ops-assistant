from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import StringConstraints

from app.core.actor import Via
from app.models.task import TaskKind, TaskPriority, TaskStatus
from app.schemas.common import ClientRef, Input, Page, PersonOut, Schema, TeamRef

TaskTitle = Annotated[str, StringConstraints(min_length=3, max_length=200)]
Description = Annotated[str, StringConstraints(max_length=10_000)]
CommentBody = Annotated[str, StringConstraints(min_length=1, max_length=5_000)]

Due = Literal["overdue", "today", "week", "none"]
Order = Literal["urgency", "newest", "updated"]


class TaskSummary(Schema):
    id: UUID
    number: int
    title: str
    kind: TaskKind
    status: TaskStatus
    priority: TaskPriority
    due_on: date | None
    team: TeamRef
    client: ClientRef | None
    assignee: PersonOut | None
    created_via: Via
    created_at: datetime
    updated_at: datetime


class CommentOut(Schema):
    id: UUID
    author: PersonOut | None
    created_via: Via
    body: str
    created_at: datetime
    edited_at: datetime | None


class TaskOut(TaskSummary):
    description: str
    created_by: PersonOut | None
    closed_at: datetime | None
    comments: list[CommentOut]


class TaskList(Page[TaskSummary]):
    # How many there are per status with the other filters as they are.
    counts: dict[TaskStatus, int]


class TaskCreate(Input):
    title: TaskTitle
    description: Description = ""
    kind: TaskKind = TaskKind.REQUEST
    priority: TaskPriority = TaskPriority.NORMAL
    due_on: date | None = None
    # Without a team, it goes to the client's team, or to the only team of whoever creates it.
    team_id: UUID | None = None
    client_id: UUID | None = None
    assignee_id: UUID | None = None


class TaskUpdate(Input):
    """Only what is sent is changed."""

    title: TaskTitle | None = None
    description: Description | None = None
    kind: TaskKind | None = None
    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    due_on: date | None = None
    team_id: UUID | None = None
    client_id: UUID | None = None
    assignee_id: UUID | None = None


class CommentInput(Input):
    body: CommentBody
