"""Tasks, also known as tickets."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, Text, and_, case, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.actor import SYSTEM, Actor, Role
from app.core.db import commit, policies_lifted, system_session
from app.core.errors import Forbidden, InvalidInput, NotFound
from app.core.language import Sentence, say
from app.models import Client, Task, TaskComment, TaskKind, TaskPriority, TaskStatus, Team, User
from app.schemas.common import ClientRef, PersonOut, TeamRef
from app.schemas.tasks import (
    CommentOut,
    Due,
    Order,
    TaskCreate,
    TaskList,
    TaskOut,
    TaskSummary,
    TaskUpdate,
)
from app.services import activity_service
from app.services.access import like, require_team, visible_clients, visible_tasks, words_in

OPEN = (TaskStatus.OPEN, TaskStatus.IN_PROGRESS, TaskStatus.WAITING)
STATUS_LABELS = {
    TaskStatus.OPEN: say("open"),
    TaskStatus.IN_PROGRESS: say("in progress"),
    TaskStatus.WAITING: say("waiting"),
    TaskStatus.DONE: say("done"),
    TaskStatus.CANCELLED: say("cancelled"),
}
PRIORITY_LABELS = {
    TaskPriority.URGENT: say("urgent"),
    TaskPriority.HIGH: say("high"),
    TaskPriority.NORMAL: say("normal"),
    TaskPriority.LOW: say("low"),
}
KIND_LABELS = {
    TaskKind.INCIDENT: say("incident"),
    TaskKind.REQUEST: say("request"),
    TaskKind.FOLLOW_UP: say("follow up"),
    TaskKind.INTERNAL: say("internal"),
}
_FIELDS = {
    "title": say("title"),
    "description": say("description"),
    "kind": say("kind"),
    "status": say("status"),
    "priority": say("priority"),
    "team_id": say("team"),
}
_REFS = (
    joinedload(Task.team),
    joinedload(Task.client),
    joinedload(Task.assignee),
    joinedload(Task.created_by),
)
_URGENCY = case(
    {TaskPriority.URGENT: 0, TaskPriority.HIGH: 1, TaskPriority.NORMAL: 2, TaskPriority.LOW: 3}, value=Task.priority
)
NOT_FOUND = say("This task does not exist, or belongs to another team.")


def task_link(number: int) -> str:
    return f"/tasks/{number}"


def today(actor: Actor) -> date:
    return datetime.now(ZoneInfo(actor.timezone)).date()


async def _clients_of(tasks: Sequence[Task]) -> dict[UUID | None, ClientRef]:
    """Whoever sees a task has to know for whom it is, even if the client belongs to a team they are not in.
    Then its name is part of the task, and no more."""
    refs: dict[UUID | None, ClientRef] = {
        task.client.id: ClientRef.model_validate(task.client) for task in tasks if task.client
    }
    if hidden := {task.client_id for task in tasks if task.client_id} - refs.keys():
        async with system_session("names of clients on visible tasks") as db:
            rows = await db.execute(select(Client.id, Client.name).where(Client.id.in_(hidden)))
            refs |= {id_: ClientRef(id=id_, name=name) for id_, name in rows}
    return refs


def _summary(task: Task, clients: dict[UUID | None, ClientRef]) -> dict[str, Any]:
    return {
        "id": task.id,
        "number": task.number,
        "title": task.title,
        "kind": task.kind,
        "status": task.status,
        "priority": task.priority,
        "due_on": task.due_on,
        "team": TeamRef.model_validate(task.team),
        "client": clients.get(task.client_id),
        "assignee": PersonOut.model_validate(task.assignee) if task.assignee else None,
        "created_via": task.created_via,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


def _due(actor: Actor, due: Due) -> ColumnElement[bool]:
    day = today(actor)
    match due:
        case "overdue":
            # What is finished is not late anymore, whenever it was done.
            return and_(Task.due_on < day, Task.status.in_(OPEN))
        case "today":
            return Task.due_on == day
        case "week":
            return Task.due_on.between(day, day + timedelta(days=6))
        case "none":
            return Task.due_on.is_(None)


def _fits(word: str) -> ColumnElement[bool]:
    """People remember a task by what it is about, whom it is for or who does it."""
    term = like(word)
    places = [
        Task.title.ilike(term),
        Task.description.ilike(term),
        Task.client.has(or_(Client.name.ilike(term), cast(Client.aliases, Text).ilike(term))),
        Task.assignee.has(User.full_name.ilike(term)),
    ]
    number = word.removeprefix("#")
    if number.isdecimal() and len(number) < 10:
        places.append(Task.number == int(number))
    return or_(*places)


async def list_tasks(
    db: AsyncSession,
    actor: Actor,
    *,
    search: str = "",
    statuses: list[TaskStatus] | None = None,
    priorities: list[TaskPriority] | None = None,
    kinds: list[TaskKind] | None = None,
    team_id: UUID | None = None,
    client_id: UUID | None = None,
    assignee_id: UUID | None = None,
    unassigned: bool = False,
    due: Due | None = None,
    order: Order = "urgency",
    limit: int = 50,
    offset: int = 0,
) -> TaskList:
    """`statuses` also decides the page; the counts per status ignore it, for the tabs."""
    conditions = [visible_tasks(actor), *(_fits(word) for word in words_in(search))]
    if priorities:
        conditions.append(Task.priority.in_(priorities))
    if kinds:
        conditions.append(Task.kind.in_(kinds))
    if team_id:
        conditions.append(Task.team_id == team_id)
    if client_id:
        conditions.append(Task.client_id == client_id)
    if assignee_id:
        conditions.append(Task.assignee_id == assignee_id)
    if unassigned:
        conditions.append(Task.assignee_id.is_(None))
    if due:
        conditions.append(_due(actor, due))

    grouped = await db.execute(select(Task.status, func.count()).where(*conditions).group_by(Task.status))
    counts = dict.fromkeys(TaskStatus, 0) | {row[0]: row[1] for row in grouped}
    wanted = statuses or list(TaskStatus)
    ordering: dict[Order, tuple[Any, ...]] = {
        "urgency": (_URGENCY, Task.due_on.asc().nulls_last(), Task.number.desc()),
        "newest": (Task.number.desc(),),
        "updated": (Task.updated_at.desc(), Task.number.desc()),
    }
    rows = await db.scalars(
        select(Task)
        .options(*_REFS)
        .where(*conditions, Task.status.in_(wanted))
        .order_by(*ordering[order])
        .limit(limit)
        .offset(offset)
    )
    tasks = rows.all()
    clients = await _clients_of(tasks)
    return TaskList(
        items=[TaskSummary(**_summary(task, clients)) for task in tasks],
        total=sum(counts[status] for status in wanted),
        counts=counts,
    )


async def count_open_by_person(db: AsyncSession, actor: Actor) -> dict[UUID, int]:
    rows = await db.execute(
        select(Task.assignee_id, func.count())
        .where(visible_tasks(actor), Task.status.in_(OPEN), Task.assignee_id.is_not(None))
        .group_by(Task.assignee_id)
    )
    return {row[0]: row[1] for row in rows if row[0]}


async def get_task(
    db: AsyncSession, actor: Actor, task_id: UUID | None = None, *, number: int | None = None
) -> TaskOut:
    which = Task.id == task_id if task_id else Task.number == number
    task = await db.scalar(
        select(Task).options(*_REFS).where(which, visible_tasks(actor)).execution_options(populate_existing=True)
    )
    if task is None:
        raise NotFound(NOT_FOUND)
    comments = await db.scalars(
        select(TaskComment)
        .options(joinedload(TaskComment.author))
        .where(TaskComment.task_id == task.id)
        .order_by(TaskComment.created_at, TaskComment.id)
    )
    return TaskOut(
        **_summary(task, await _clients_of([task])),
        description=task.description,
        created_by=PersonOut.model_validate(task.created_by) if task.created_by else None,
        closed_at=task.closed_at,
        comments=[CommentOut.model_validate(comment) for comment in comments],
    )


# --- Changing ----------------------------------------------------------------


async def team_for(db: AsyncSession, actor: Actor, team_id: UUID | None, client: Client | None) -> UUID:
    """The team a new task belongs to."""
    if team_id:
        require_team(actor, team_id)
        return team_id
    if client:
        return client.team_id
    if len(actor.team_ids) == 1:
        return actor.team_ids[0]
    options = select(Team.name).order_by(Team.name)
    if not actor.all_teams:
        options = options.where(Team.id.in_(actor.team_ids))
    names = list(await db.scalars(options))
    if not names and actor.all_teams:
        raise InvalidInput(
            say(
                "There is no team yet, and every task belongs to one. "
                "Administrators create teams under Administration → People."
            ),
            code="no_team",
        )
    if not names:
        raise InvalidInput(say("You do not belong to a team yet. Ask your administrator."), code="no_team")
    raise InvalidInput(say("Which team is this for? {names}", names=names), code="team_needed")


async def _find_client(db: AsyncSession, actor: Actor, client_id: UUID | None) -> Client | None:
    if client_id is None:
        return None
    client = await db.scalar(select(Client).where(Client.id == client_id, visible_clients(actor)))
    if client is None:
        raise InvalidInput(say("This client does not exist, or belongs to another team."))
    return client


async def _check_assignee(db: AsyncSession, assignee_id: UUID | None) -> User | None:
    if assignee_id is None:
        return None
    assignee = await db.get(User, assignee_id)
    if assignee is None or not assignee.is_active:
        raise InvalidInput(say("This person does not exist or is no longer active."))
    return assignee


async def add_task(db: AsyncSession, actor: Actor, data: TaskCreate, *, any_team: bool = False) -> Task:
    """Without committing, for callers that save something else together with it."""
    client = await _find_client(db, actor, data.client_id)
    team_id = data.team_id if any_team and data.team_id else await team_for(db, actor, data.team_id, client)
    await _check_assignee(db, data.assignee_id)
    task = Task(
        **data.model_dump(exclude={"team_id"}),
        team_id=team_id,
        created_by_id=actor.user_id,
        created_via=actor.via,
    )
    db.add(task)
    await db.flush()
    created = {"number": task.number, "title": task.title}
    summary = say("Created task #{number}: {title}", **created)
    if client:
        summary = say("Created task #{number} for {client}: {title}", **created, client=client.name)
    _log(db, actor, task, "task.created", summary)
    await _notify_assignee(db, actor, task)
    return task


async def create_task(db: AsyncSession, actor: Actor, data: TaskCreate) -> TaskOut:
    task = await add_task(db, actor, data)
    await commit(db)
    return await get_task(db, actor, task.id)


async def lock_task(db: AsyncSession, actor: Actor, task_id: UUID) -> Task:
    task = await db.scalar(select(Task).where(Task.id == task_id, visible_tasks(actor)).with_for_update())
    if task is None:
        raise NotFound(NOT_FOUND)
    return task


async def update_task(db: AsyncSession, actor: Actor, task_id: UUID, data: TaskUpdate, comment: str = "") -> TaskOut:
    """Changes and comment belong together: either both are saved, or neither."""
    task = await lock_task(db, actor, task_id)
    changes = data.model_dump(exclude_unset=True)
    for field in ("title", "description", "kind", "status", "priority", "team_id"):
        if field in changes and changes[field] is None:
            raise InvalidInput(say("The {field} cannot be empty.", field=_FIELDS[field]))
    changes = {field: value for field, value in changes.items() if getattr(task, field) != value}

    client = await _find_client(db, actor, changes.get("client_id"))
    if changes.keys() & {"team_id", "client_id"} and not actor.sees_team(task.team_id):
        # Those who only help with it may work on it, but not take it away from the others or show it to somebody else.
        raise InvalidInput(say("Only the team that this task belongs to can move it."), code="other_team")
    if "team_id" in changes:
        require_team(actor, changes["team_id"])
    assignee = await _check_assignee(db, changes.get("assignee_id"))
    if not changes and not comment:
        return await get_task(db, actor, task_id)

    # All is checked. The change may take the task out of this person's own sight.
    async with policies_lifted(db, "change of a task"):
        await _change(db, actor, task, changes, comment, client, assignee)
    await commit(db)
    return await _result(db, actor, task_id)


async def _result(db: AsyncSession, actor: Actor, task_id: UUID) -> TaskOut:
    try:
        return await get_task(db, actor, task_id)
    except NotFound:
        # They gave it away, and may not see it anymore. This answer still shows them the result.
        async with system_session("the result of one's own change") as everything:
            return await get_task(everything, SYSTEM, task_id)


async def _change(
    db: AsyncSession,
    actor: Actor,
    task: Task,
    changes: dict[str, Any],
    comment: str,
    client: Client | None,
    assignee: User | None,
) -> None:
    log: dict[str, Any] = {}
    former_team = task.team_id
    for field, value in changes.items():
        log[field] = [_plain(getattr(task, field)), _plain(value)]
        setattr(task, field, value)
    if "status" in changes:
        task.closed_at = datetime.now(UTC) if task.status.is_closed else None
    if changes:
        # Sets updated_at even if only a relation changed, and finds mistakes before the log is written.
        await db.flush()
        team = await db.get_one(Team, task.team_id)
        what = _describe(changes, client, assignee, team, today(actor))
        summary = say("Changed task #{number}: {changes}", number=task.number, changes=what)
        if set(changes) == {"status"} and task.status.is_closed:
            closed = {"number": task.number, "status": STATUS_LABELS[task.status], "title": task.title}
            summary = say("Closed task #{number} as {status}: {title}", **closed)
        _log(db, actor, task, "task.updated", summary, {"changes": log})
        if task.team_id != former_team:
            # It disappears from the lists of the team that had it before. They should find out where it is.
            given = {"number": task.number, "team": team.name, "title": task.title}
            summary = say("Gave task #{number} to {team}: {title}", **given)
            _log(db, actor, task, "task.moved", summary, team_id=former_team)
    if comment:
        await _add_comment(db, actor, task, comment)

    if "assignee_id" in changes:
        await _notify_assignee(db, actor, task)
    if "status" in changes and task.status.is_closed:
        await activity_service.notify(
            db,
            actor,
            [task.created_by_id],
            kind="task_closed",
            title=say("#{number} is {status}", number=task.number, status=STATUS_LABELS[task.status]),
            body=task.title,
            link=task_link(task.number),
        )


async def add_comment(db: AsyncSession, actor: Actor, task_id: UUID, body: str) -> TaskOut:
    return await update_task(db, actor, task_id, TaskUpdate(), body)


async def edit_comment(db: AsyncSession, actor: Actor, task_id: UUID, comment_id: UUID, body: str) -> TaskOut:
    """Only one's own. Others may have read it already, so it says from then on that it was changed."""
    task = await lock_task(db, actor, task_id)
    comment = await db.scalar(select(TaskComment).where(TaskComment.id == comment_id, TaskComment.task_id == task.id))
    if comment is None:
        raise NotFound(say("This comment does not exist anymore."))
    if comment.author_id != actor.user_id:
        raise Forbidden(say("You can only change your own comments."))
    if comment.body != body:
        comment.body, comment.edited_at = body, datetime.now(UTC)
        await db.flush()
        excerpt = activity_service.excerpt(body)
        summary = say("Corrected a comment on task #{number}: {excerpt}", number=task.number, excerpt=excerpt)
        _log(db, actor, task, "task.comment_edited", summary)
    await commit(db)
    return await get_task(db, actor, task_id)


async def _add_comment(db: AsyncSession, actor: Actor, task: Task, body: str) -> None:
    db.add(TaskComment(task_id=task.id, author_id=actor.user_id, created_via=actor.via, body=body))
    task.updated_at = datetime.now(UTC)
    await db.flush()
    excerpt = activity_service.excerpt(body)
    _log(
        db,
        actor,
        task,
        "task.commented",
        say("Commented on task #{number}: {excerpt}", number=task.number, excerpt=excerpt),
    )
    # Who has written here before, unless the task is none of their business anymore.
    their_team = or_(Team.id == task.team_id, Team.id.in_(select(Client.team_id).where(Client.id == task.client_id)))
    others = await db.scalars(
        select(User.id).where(
            User.id.in_(select(TaskComment.author_id).where(TaskComment.task_id == task.id)),
            or_(User.role == Role.ADMIN, User.all_teams, User.teams.any(their_team)),
        )
    )
    await activity_service.notify(
        db,
        actor,
        [task.assignee_id, task.created_by_id, *others],
        kind="task_comment",
        title=say("{who} commented on #{number}", who=actor.signature, number=task.number),
        body=excerpt,
        link=task_link(task.number),
    )


async def _notify_assignee(db: AsyncSession, actor: Actor, task: Task) -> None:
    await activity_service.notify(
        db,
        actor,
        [task.assignee_id],
        kind="task_assigned",
        title=say("{who} gave you #{number}", who=actor.signature, number=task.number),
        body=task.title,
        link=task_link(task.number),
    )


def _log(
    db: AsyncSession,
    actor: Actor,
    task: Task,
    action: str,
    summary: str,
    data: dict[str, Any] | None = None,
    *,
    team_id: UUID | None = None,
) -> None:
    """For the team that has the task, or for the one that had it."""
    team_id = team_id or task.team_id
    activity_service.record(
        db,
        actor,
        action,
        summary,
        entity=("task", task.id, f"#{task.number} {task.title}"),
        team_id=team_id,
        client_id=task.client_id,
        data={"number": task.number, **(data or {})},
    )
    activity_service.tell_team(db, team_id, "task.changed", id=task.id, number=task.number)


def _plain(value: Any) -> Any:
    return value if value is None or isinstance(value, int) else str(value)


def _describe(
    changes: dict[str, Any], client: Client | None, assignee: User | None, team: Team, now: date
) -> list[Sentence]:
    parts: list[Sentence] = []
    for field, value in changes.items():
        match field:
            case "status":
                parts.append(say("status {status}", status=STATUS_LABELS[value]))
            case "priority":
                parts.append(say("priority {priority}", priority=PRIORITY_LABELS[value]))
            case "due_on":
                when = (
                    say("due {day}", day=value)
                    if value and value.year != now.year
                    else say("due {day:short}", day=value)
                )
                parts.append(when if value else say("no due date"))
            case "assignee_id":
                parts.append(say("assigned to {name}", name=assignee.full_name) if assignee else say("nobody assigned"))
            case "client_id":
                parts.append(say("client {name}", name=client.name) if client else say("no client"))
            case "team_id":
                parts.append(say("team {name}", name=team.name))
            case _:
                parts.append(say("new {field}", field=_FIELDS[field]))
    return parts
