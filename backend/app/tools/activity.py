from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from pydantic import Field

from app.core.actor import Actor
from app.core.errors import InvalidInput
from app.core.language import Sentence, say
from app.models import Permission, TaskPriority
from app.schemas.tasks import TaskSummary
from app.services import activity_service, client_service, directory_service, task_service
from app.tools.base import (
    Fact,
    Link,
    Outcome,
    Plan,
    Tool,
    ToolArgs,
    ToolContext,
    client_link,
    find_client,
    find_person,
    local,
    with_distance,
)

_MOST_ENTRIES = 60


def _short(task: TaskSummary, actor: Actor) -> dict[str, Any]:
    return {
        "number": task.number,
        "title": task.title,
        "status": task.status,
        "due_on": with_distance(task.due_on, actor),
        "client": task.client.name if task.client else None,
        "link": task_service.task_link(task.number),
    }


class SummarizeRecentActivityArgs(ToolArgs):
    client: Annotated[str, Field(max_length=160)] | None = Field(default=None, description="Only about this client.")
    person: Annotated[str, Field(max_length=120)] | None = Field(
        default=None, description='Only what this colleague did. "me" for the person asking.'
    )
    team: Annotated[str, Field(max_length=80)] | None = Field(default=None, description="Only this team.")
    days: Annotated[int, Field(ge=1, le=90)] = Field(default=7, description="How far back to look, in days.")


def _days(count: int) -> Sentence:
    return say("{count} day | {count} days", count=count)


class SummarizeRecentActivity(Tool[SummarizeRecentActivityArgs]):
    name = "summarize_recent_activity"
    title = say("Review recent activity")
    about = say("Sums up what happened lately with a client, a colleague or a team.")
    description = (
        "What happened lately, for one client, one colleague, one team or everything the person can see: tasks created "
        "and closed, notes, comments, workflows, plus what is overdue or urgent right now. Use it for questions such "
        "as “what happened with this client this week?” or “catch me up”, and before a call with a client. Summarize "
        "the result; do not read out the list."
    )
    args = SummarizeRecentActivityArgs

    async def plan(self, context: ToolContext, args: SummarizeRecentActivityArgs) -> Plan:
        me = args.person is not None and args.person.casefold() == "me"
        team = say("team {name}", name=args.team) if args.team else None
        about = [part for part in (args.client, say("own work") if me else args.person, team) if part]
        return Plan(say("Review the last {days}: {what}", days=_days(args.days), what=about or say("everything")))

    async def run(self, context: ToolContext, args: SummarizeRecentActivityArgs) -> Outcome:
        db, actor = context.db, context.actor
        client = await find_client(context, args.client) if args.client else None
        person = await find_person(context, args.person) if args.person else None
        team = await directory_service.resolve_team(db, args.team) if args.team else None
        since = datetime.now(UTC) - timedelta(days=args.days)
        client_id: UUID | None = client.id if client else None
        team_id = team.id if team else None
        person_id = person.id if person else None

        counts = await activity_service.count_by_action(
            db, actor, client_id=client_id, person_id=person_id, team_id=team_id, since=since
        )
        log = await activity_service.list_work(
            db, actor, client_id=client_id, person_id=person_id, team_id=team_id, since=since, limit=_MOST_ENTRIES
        )
        overdue = await task_service.list_tasks(
            db,
            actor,
            client_id=client_id,
            team_id=team_id,
            assignee_id=person_id,
            due="overdue",
            statuses=list(task_service.OPEN),
            limit=10,
        )
        urgent = await task_service.list_tasks(
            db,
            actor,
            client_id=client_id,
            team_id=team_id,
            assignee_id=person_id,
            priorities=[TaskPriority.URGENT],
            statuses=list(task_service.OPEN),
            limit=10,
        )
        data = {
            "since": local(since, actor).date().isoformat(),
            "counts": counts,
            "entries": [
                {
                    "at": local(entry.created_at, actor).isoformat(timespec="minutes"),
                    "who": entry.actor_name + (" (through the assistant)" if entry.via.is_assistant else ""),
                    "what": entry.summary,
                    **({"client": entry.client.name} if entry.client and not client else {}),
                }
                for entry in log.items
            ],
            "entries_total": log.total,
            "overdue_now": [_short(task, actor) for task in overdue.items],
            "urgent_now": [_short(task, actor) for task in urgent.items],
        }
        links = (client_link(client.id, client.name),) if client else (Link(say("Tasks"), "/tasks"),)
        return Outcome(
            data,
            say(
                "{entries} in {days}",
                entries=say("{count} entry | {count} entries", count=log.total),
                days=_days(args.days),
            ),
            links,
        )


class LogActivityArgs(ToolArgs):
    note: Annotated[str, Field(min_length=3, max_length=2_000)] = Field(
        description="What happened, as one or two sentences in the past tense. Include who and what was agreed."
    )
    client: Annotated[str, Field(max_length=160)] | None = Field(
        default=None, description="The client it is about. Leave it out only for something internal."
    )


class LogActivity(Tool[LogActivityArgs]):
    name = "log_activity"
    title = say("Write a note")
    about = say("Writes a note about a call or a visit into the activity of a client. It cannot be changed later.")
    description = (
        "Writes a note into the activity of a client, for example about a phone call, a visit or something that was "
        "agreed. Use it when the person says that something happened or asks to write something down. If it belongs "
        "to a task, comment on the task with update_task instead."
    )
    args = LogActivityArgs
    writes = True
    # Others read it, and nobody can take it back.
    default_permission = Permission.ASK

    async def plan(self, context: ToolContext, args: LogActivityArgs) -> Plan:
        client = await find_client(context, args.client) if args.client else None
        if client is None and not context.actor.team_ids:
            raise InvalidInput(say("Say which client this is about."))
        facts = (Fact(say("About"), client.name if client else say("the team")), Fact(say("Note"), args.note))
        label = say("Write a note about {client}", client=client.name) if client else say("Write a note for the team")
        return Plan(label, facts)

    async def run(self, context: ToolContext, args: LogActivityArgs) -> Outcome:
        if args.client:
            client = await find_client(context, args.client)
            await client_service.save_note(context.db, context.actor, client.id, args.note)
            data = {"saved": True, "client": client.name, "link": f"/clients/{client.id}"}
            return Outcome(data, say("Noted for {name}", name=client.name), (client_link(client.id, client.name),))
        await activity_service.save_team_note(context.db, context.actor, args.note)
        return Outcome({"saved": True}, say("Noted for the team"))
