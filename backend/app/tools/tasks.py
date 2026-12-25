from typing import Annotated, Any, Literal

from pydantic import Field

from app.core.actor import Actor
from app.core.errors import InvalidInput
from app.core.language import Sentence, say
from app.models import Permission, TaskKind, TaskPriority, TaskStatus
from app.schemas.tasks import TaskCreate, TaskOut, TaskSummary, TaskUpdate
from app.services import directory_service, task_service
from app.services.task_service import KIND_LABELS, PRIORITY_LABELS, STATUS_LABELS, task_link
from app.tools.base import (
    Fact,
    Link,
    Outcome,
    Plan,
    Tool,
    ToolArgs,
    ToolContext,
    day,
    find_client,
    find_person,
    given,
    local,
    parse_day,
    quoted,
    who,
    with_distance,
)

Number = Annotated[int, Field(ge=1, le=2_000_000_000)]
_NUMBER = "The number of the task, for example 1042."
_NOBODY = ("nobody", "none", "no one", "unassigned")


def _link(task: TaskSummary) -> Link:
    return Link(f"#{task.number} {task.title}", task_link(task.number))


def _brief(task: TaskSummary, actor: Actor) -> dict[str, Any]:
    return {
        "number": task.number,
        "title": task.title,
        "kind": task.kind,
        "status": task.status,
        "priority": task.priority,
        "due_on": with_distance(task.due_on, actor),
        "client": {"name": task.client.name, "link": f"/clients/{task.client.id}"} if task.client else None,
        "assignee": task.assignee.full_name if task.assignee else None,
        "team": task.team.name,
        "link": task_link(task.number),
    }


def _full(task: TaskOut, actor: Actor) -> dict[str, Any]:
    return {
        **_brief(task, actor),
        "description": task.description,
        "created_by": task.created_by.full_name if task.created_by else None,
        "created_at": local(task.created_at, actor).isoformat(timespec="minutes"),
        "comments": [
            {
                "by": comment.author.full_name if comment.author else None,
                "at": local(comment.created_at, actor).isoformat(timespec="minutes"),
                "text": comment.body,
            }
            for comment in task.comments[-20:]
        ],
    }


# --- Reading -----------------------------------------------------------------


class SearchTasksArgs(ToolArgs):
    query: Annotated[str, Field(max_length=200)] = Field(
        default="", description="Words that all have to be in the task, in any order. One or two are usually enough."
    )
    client: Annotated[str, Field(max_length=160)] | None = Field(default=None, description="Only for this client.")
    assignee: Annotated[str, Field(max_length=120)] | None = Field(
        default=None, description='Name of a colleague, "me" for the person asking, or "nobody" for unassigned tasks.'
    )
    team: Annotated[str, Field(max_length=80)] | None = Field(default=None, description="Only tasks of this team.")
    status: list[TaskStatus] | None = Field(
        default=None, description="Left out: everything that is not finished (open, in_progress, waiting)."
    )
    priority: list[TaskPriority] | None = None
    due: Literal["overdue", "today", "week"] | None = Field(
        default=None, description="Overdue, due today, or due within the next seven days."
    )
    order: Literal["urgency", "newest", "updated"] = "urgency"
    limit: Annotated[int, Field(ge=1, le=50)] = 20


_DUE = {"overdue": say("overdue"), "today": say("due today"), "week": say("due within a week")}


def _of(assignee: str) -> Sentence:
    if assignee.strip().casefold() in _NOBODY:
        return say("nobody assigned")
    if assignee.casefold() == "me":
        return say("of the person asking")
    return say("of {name}", name=assignee)


class SearchTasks(Tool[SearchTasksArgs]):
    name = "search_tasks"
    title = say("Search tasks")
    about = say("Finds tasks by words, client, colleague, priority or date.")
    description = (
        "Finds tasks, which people also call tickets. Without filters it returns everything that is not finished, "
        "the most urgent first. `total` says how many there are altogether, also when only some are listed."
    )
    args = SearchTasksArgs

    async def plan(self, context: ToolContext, args: SearchTasksArgs) -> Plan:
        filters = given(
            quoted(args.query) if args.query else None,
            say("for {client}", client=args.client) if args.client else None,
            _of(args.assignee) if args.assignee else None,
            say("of the team {team}", team=args.team) if args.team else None,
            say("{priorities:or} priority", priorities=[PRIORITY_LABELS[level] for level in args.priority])
            if args.priority
            else None,
            _DUE[args.due] if args.due else None,
            say("{statuses:or}", statuses=[STATUS_LABELS[status] for status in args.status]) if args.status else None,
        )
        return Plan(say("Search tasks: {filters}", filters=filters) if filters else say("Search tasks"))

    async def run(self, context: ToolContext, args: SearchTasksArgs) -> Outcome:
        db = context.db
        client = await find_client(context, args.client) if args.client else None
        team = await directory_service.resolve_team(db, args.team) if args.team else None
        unassigned = bool(args.assignee and args.assignee.strip().casefold() in _NOBODY)
        person = await find_person(context, args.assignee) if args.assignee and not unassigned else None
        found = await task_service.list_tasks(
            db,
            context.actor,
            search=args.query,
            statuses=args.status or list(task_service.OPEN),
            priorities=args.priority,
            team_id=team.id if team else None,
            client_id=client.id if client else None,
            assignee_id=person.id if person else None,
            unassigned=unassigned,
            due=args.due,
            order=args.order,
            limit=args.limit,
        )
        links = tuple(_link(task) for task in found.items[:5])
        data = {"total": found.total, "tasks": [_brief(task, context.actor) for task in found.items]}
        return Outcome(data, say("{count} task | {count} tasks", count=found.total), links)


class GetTaskArgs(ToolArgs):
    number: Number = Field(description=_NUMBER)


class GetTask(Tool[GetTaskArgs]):
    name = "get_task"
    title = say("Read a task")
    about = say("Reads one task with its description and its comments.")
    description = "One task with its description and comments, by its number."
    args = GetTaskArgs

    async def plan(self, context: ToolContext, args: GetTaskArgs) -> Plan:
        return Plan(say("Read task #{number}", number=args.number))

    async def run(self, context: ToolContext, args: GetTaskArgs) -> Outcome:
        task = await task_service.get_task(context.db, context.actor, number=args.number)
        return Outcome(
            _full(task, context.actor),
            say("#{number} is {status}", number=task.number, status=STATUS_LABELS[task.status]),
            (_link(task),),
        )


# --- Creating ----------------------------------------------------------------


class CreateTaskArgs(ToolArgs):
    title: Annotated[str, Field(min_length=3, max_length=200)] = Field(
        description="Short and specific: what is wrong, or what has to be done."
    )
    description: Annotated[str, Field(max_length=10_000)] = Field(
        default="",
        description="Details that the person gave or that a tool returned: symptoms, names, steps tried, documents. "
        "Nothing that you only assume, and nothing that is on the page of the client anyway, such as contacts or plan.",
    )
    client: Annotated[str, Field(max_length=160)] | None = Field(
        default=None, description="The client it is for. Leave it out for internal work."
    )
    kind: TaskKind = Field(
        default=TaskKind.REQUEST,
        description=(
            "incident: something is broken. request: a client wants something. follow_up: get back to somebody. "
            "internal: work for ourselves."
        ),
    )
    priority: TaskPriority = Field(
        default=TaskPriority.NORMAL,
        description="urgent: people cannot work. high: a serious problem with a workaround. Otherwise normal.",
    )
    assignee: Annotated[str, Field(max_length=120)] | None = Field(
        default=None, description='Name of a colleague, or "me". Leave it out if nobody was named.'
    )
    due_on: Annotated[str, Field(max_length=10)] | None = Field(default=None, description="As YYYY-MM-DD.")
    team: Annotated[str, Field(max_length=80)] | None = Field(
        default=None, description="Only needed for internal work of somebody who belongs to several teams."
    )


class CreateTask(Tool[CreateTaskArgs]):
    name = "create_task"
    title = say("Create a task")
    about = say("Creates a new task, for example a request from a client.")
    description = (
        "Creates a task (a ticket). Fill in what the person said and what you have looked up; do not invent details "
        "and do not ask for optional ones. Before creating one about a problem of a client, check with search_tasks "
        "whether there already is one about the same thing."
    )
    args = CreateTaskArgs
    writes = True
    default_permission = Permission.ASK

    async def _resolve(self, context: ToolContext, args: CreateTaskArgs) -> tuple[TaskCreate, tuple[Fact, ...]]:
        client = await find_client(context, args.client) if args.client else None
        person = await find_person(context, args.assignee) if args.assignee else None
        named = await directory_service.resolve_team(context.db, args.team) if args.team else None
        due_on = parse_day(args.due_on) if args.due_on else None
        team_id = await task_service.team_for(context.db, context.actor, named.id if named else None, client)
        team = await directory_service.get_team(context.db, team_id)
        data = TaskCreate(
            title=args.title,
            description=args.description,
            kind=args.kind,
            priority=args.priority,
            client_id=client.id if client else None,
            assignee_id=person.id if person else None,
            due_on=due_on,
            team_id=team_id,
        )
        facts = [
            Fact(say("Title"), args.title),
            Fact(say("Client"), client.name) if client else None,
            Fact(say("Kind"), KIND_LABELS[args.kind]),
            Fact(say("Priority"), PRIORITY_LABELS[args.priority]),
            Fact(say("Assigned to"), who(context, person) if person else say("nobody yet")),
            Fact(say("Due"), day(due_on)) if due_on else None,
            Fact(say("Team"), team.name),
            Fact(say("Description"), args.description) if args.description else None,
        ]
        return data, tuple(fact for fact in facts if fact)

    async def plan(self, context: ToolContext, args: CreateTaskArgs) -> Plan:
        _, facts = await self._resolve(context, args)
        client = next((fact.value for fact in facts if fact.label == "Client"), None)
        if client:
            return Plan(say("Create the task “{title}” for {client}", title=args.title, client=client), facts)
        return Plan(say("Create the task “{title}”", title=args.title), facts)

    async def run(self, context: ToolContext, args: CreateTaskArgs) -> Outcome:
        data, _ = await self._resolve(context, args)
        task = await task_service.create_task(context.db, context.actor, data)
        return Outcome(_brief(task, context.actor), say("Created #{number}", number=task.number), (_link(task),))


# --- Changing ----------------------------------------------------------------


class UpdateTaskArgs(ToolArgs):
    number: Number = Field(description=_NUMBER)
    status: TaskStatus | None = None
    priority: TaskPriority | None = None
    assignee: Annotated[str, Field(max_length=120)] | None = Field(
        default=None, description='Name of a colleague, "me", or "nobody" to take the assignment away.'
    )
    due_on: Annotated[str, Field(max_length=10)] | None = Field(
        default=None, description='As YYYY-MM-DD, or "none" to remove the date.'
    )
    title: Annotated[str, Field(min_length=3, max_length=200)] | None = None
    description: Annotated[str, Field(max_length=10_000)] | None = Field(
        default=None, description="Replaces the whole description. To add something, write a comment."
    )
    comment: Annotated[str, Field(min_length=1, max_length=5_000)] | None = Field(
        default=None, description="Added to the task, for example what was done or what was agreed on the phone."
    )


# What is written in capitals at the beginning of a line, in the middle of a sentence.
_IN_A_LIST: dict[str, Sentence] = {
    "Status": say("status"),
    "Priority": say("priority"),
    "Assigned to": say("assigned to"),
    "Due": say("due"),
    "Title": say("title"),
    "Description": say("description"),
    "Comment": say("comment"),
}


class UpdateTask(Tool[UpdateTaskArgs]):
    name = "update_task"
    title = say("Change a task")
    about = say("Changes or closes a task, or writes a comment on it. To cancel one, it always asks first.")
    description = (
        "Changes a task or comments on it: status, priority, assignee, due date, title, description. Only the fields "
        "you give are changed. Use it to close a task (status done) and to write down progress as a comment. If the "
        "person does not name a number, find the task with search_tasks first."
    )
    args = UpdateTaskArgs
    writes = True
    default_permission = Permission.ASK

    async def _resolve(
        self, context: ToolContext, args: UpdateTaskArgs
    ) -> tuple[TaskOut, TaskUpdate, tuple[Fact, ...]]:
        task = await task_service.get_task(context.db, context.actor, number=args.number)
        changes: dict[str, Any] = {}
        facts: list[Fact] = []
        if args.status and args.status != task.status:
            changes["status"] = args.status
            facts.append(Fact(say("Status"), STATUS_LABELS[args.status], STATUS_LABELS[task.status]))
        if args.priority and args.priority != task.priority:
            changes["priority"] = args.priority
            facts.append(Fact(say("Priority"), PRIORITY_LABELS[args.priority], PRIORITY_LABELS[task.priority]))
        if args.assignee is not None:
            nobody = args.assignee.strip().casefold() in _NOBODY
            person = None if nobody else await find_person(context, args.assignee)
            if (person.id if person else None) != (task.assignee.id if task.assignee else None):
                changes["assignee_id"] = person.id if person else None
                before = task.assignee.full_name if task.assignee else say("nobody")
                facts.append(Fact(say("Assigned to"), who(context, person) if person else say("nobody"), before))
        if args.due_on is not None and (due_on := parse_day(args.due_on)) != task.due_on:
            changes["due_on"] = due_on
            facts.append(Fact(say("Due"), day(due_on), day(task.due_on)))
        if args.title and args.title != task.title:
            changes["title"] = args.title
            facts.append(Fact(say("Title"), args.title, task.title))
        if args.description is not None and args.description != task.description:
            changes["description"] = args.description
            facts.append(Fact(say("Description"), args.description or say("none"), task.description or say("none")))
        if args.comment:
            facts.append(Fact(say("Comment"), args.comment))
        if not facts:
            raise InvalidInput(say("Nothing would change: task #{number} is like that already.", number=task.number))
        return task, TaskUpdate(**changes), tuple(facts)

    async def plan(self, context: ToolContext, args: UpdateTaskArgs) -> Plan:
        task, changes, facts = await self._resolve(context, args)
        which = {"number": task.number, "title": task.title}
        if changes.status is TaskStatus.DONE:
            label = say("Close #{number} “{title}”", **which)
        elif changes.status is TaskStatus.CANCELLED:
            label = say("Cancel #{number} “{title}”", **which)
        elif not changes.model_fields_set:
            label = say("Comment on #{number} “{title}”", **which)
        else:
            label = say("Change #{number} “{title}”: {fields}", **which, fields=[_IN_A_LIST[f.label] for f in facts])
        # Cancelling says that nobody will do it anymore. That should never happen by the way.
        reason = say("Cancelling a task always needs your OK.") if changes.status is TaskStatus.CANCELLED else None
        return Plan(label, facts, always_ask=reason)

    async def run(self, context: ToolContext, args: UpdateTaskArgs) -> Outcome:
        task, changes, _ = await self._resolve(context, args)
        updated = await task_service.update_task(context.db, context.actor, task.id, changes, args.comment or "")
        summary = say("Changed #{number}", number=task.number)
        if changes.status:
            summary = say("#{number} is {status}", number=task.number, status=STATUS_LABELS[updated.status])
        elif not changes.model_fields_set:
            summary = say("Commented on #{number}", number=task.number)
        return Outcome(_brief(updated, context.actor), summary, (_link(updated),))
