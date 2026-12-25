from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Path, Query, status

from app.core.deps import CurrentActor, Db, Limit, Offset
from app.models.task import TaskKind, TaskPriority, TaskStatus
from app.schemas.tasks import CommentInput, Due, Order, TaskCreate, TaskList, TaskOut, TaskUpdate
from app.services import task_service

router = APIRouter(prefix="/tasks", tags=["Tasks"])


@router.get("")
async def list_tasks(
    actor: CurrentActor,
    db: Db,
    q: Annotated[str, Query(max_length=200)] = "",
    status: Annotated[list[TaskStatus] | None, Query()] = None,
    priority: Annotated[list[TaskPriority] | None, Query()] = None,
    kind: Annotated[list[TaskKind] | None, Query()] = None,
    team_id: UUID | None = None,
    client_id: UUID | None = None,
    assignee_id: UUID | None = None,
    unassigned: bool = False,
    due: Due | None = None,
    order: Order = "urgency",
    limit: Limit = 50,
    offset: Offset = 0,
) -> TaskList:
    return await task_service.list_tasks(
        db,
        actor,
        search=q.strip(),
        statuses=status,
        priorities=priority,
        kinds=kind,
        team_id=team_id,
        client_id=client_id,
        assignee_id=assignee_id,
        unassigned=unassigned,
        due=due,
        order=order,
        limit=limit,
        offset=offset,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_task(body: TaskCreate, actor: CurrentActor, db: Db) -> TaskOut:
    return await task_service.create_task(db, actor, body)


@router.get("/by-number/{number}")
async def read_by_number(number: Annotated[int, Path(ge=1, le=2_000_000_000)], actor: CurrentActor, db: Db) -> TaskOut:
    return await task_service.get_task(db, actor, number=number)


@router.patch("/{task_id}")
async def update_task(task_id: UUID, body: TaskUpdate, actor: CurrentActor, db: Db) -> TaskOut:
    return await task_service.update_task(db, actor, task_id, body)


@router.post("/{task_id}/comments", status_code=status.HTTP_201_CREATED)
async def add_comment(task_id: UUID, body: CommentInput, actor: CurrentActor, db: Db) -> TaskOut:
    return await task_service.add_comment(db, actor, task_id, body.body)


@router.put("/{task_id}/comments/{comment_id}")
async def edit_comment(task_id: UUID, comment_id: UUID, body: CommentInput, actor: CurrentActor, db: Db) -> TaskOut:
    return await task_service.edit_comment(db, actor, task_id, comment_id, body.body)
