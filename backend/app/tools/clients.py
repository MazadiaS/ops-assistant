from typing import Annotated, Any

from pydantic import Field

from app.core.actor import Actor
from app.core.language import Sentence, say
from app.models import Client, ClientStatus
from app.schemas.tasks import TaskSummary
from app.services import activity_service, client_service, directory_service, knowledge_service, task_service
from app.services.knowledge_service import document_link
from app.tools.base import (
    Outcome,
    Plan,
    Tool,
    ToolArgs,
    ToolContext,
    client_link,
    given,
    local,
    quoted,
    with_distance,
)


class GetClientInfoArgs(ToolArgs):
    client: Annotated[str, Field(min_length=1, max_length=160)] = Field(
        description="Name of the client, or how people call it. Part of the name is enough."
    )


class GetClientInfo(Tool[GetClientInfoArgs]):
    name = "get_client_info"
    title = say("Look up a client")
    about = say("Shows the plan, the contacts, the tasks and the latest news of one client.")
    description = (
        "Everything about one client: what they do, service plan and response time, contacts with phone and email, "
        "account manager, open tasks, the latest activity and the documents about them. Use it whenever a question "
        "is about a particular client, also to find out whom to call. If several clients match, it returns their "
        "names instead; then ask which one is meant."
    )
    args = GetClientInfoArgs

    async def plan(self, context: ToolContext, args: GetClientInfoArgs) -> Plan:
        return Plan(say("Look up {client}", client=args.client))

    async def run(self, context: ToolContext, args: GetClientInfoArgs) -> Outcome:
        db, actor = context.db, context.actor
        found = await client_service.find_by_name(db, actor, args.client)
        if len(found) != 1:
            return _several(args.client, found)
        client = found[0]
        tasks = await task_service.list_tasks(
            db, actor, client_id=client.id, statuses=list(task_service.OPEN), limit=10
        )
        activity = await activity_service.list_work(db, actor, client_id=client.id, limit=8)
        documents = await knowledge_service.list_documents(db, actor, client_id=client.id, limit=10)
        data = {
            **_profile(actor, client),
            "open_tasks": {
                "count": tasks.total,
                "most_urgent": [_short_task(task, actor) for task in tasks.items],
            },
            "recent_activity": [
                {
                    "when": local(entry.created_at, actor).date().isoformat(),
                    "who": entry.actor_name,
                    "what": entry.summary,
                }
                for entry in activity.items
            ],
            "documents": [
                {"title": document.title, "kind": document.kind, "link": document_link(document.id)}
                for document in documents.items
            ],
        }
        return Outcome(
            data,
            say("{client}: {tasks}", client=client.name, tasks=_unfinished(tasks.total)),
            (client_link(client.id, client.name),),
        )


def _unfinished(count: int) -> Sentence:
    return say("{count} unfinished task | {count} unfinished tasks", count=count)


def _several(name: str, found: Any) -> Outcome:
    if not found:
        note = "No client of this person's teams has this name. It may belong to another team, or be misspelled."
        return Outcome({"matches": [], "note": note}, say("No client called “{name}”", name=name))
    matches = [
        {"name": client.name, "location": client.location, "industry": client.industry, "status": client.status}
        for client in found
    ]
    links = tuple(client_link(client.id, client.name) for client in found)
    summary = say("{count} client matches | {count} clients match", count=len(found))
    return Outcome({"matches": matches, "note": "Ask which one is meant."}, summary, links)


def _profile(actor: Actor, client: Client) -> dict[str, Any]:
    contract = client_service.contract_of(actor, client)
    return {
        "name": client.name,
        "also_called": client.aliases,
        "status": client.status,
        "industry": client.industry,
        "location": client.location,
        "website": client.website,
        "team": client.team.name,
        "plan": client.plan,
        "response_time_hours": client.response_hours,
        "about": client.about,
        "account_manager": client.account_manager.full_name if client.account_manager else None,
        "contacts": [
            {
                "name": contact.name,
                "title": contact.title,
                "email": contact.email,
                "phone": contact.phone,
                "main_contact": contact.is_primary,
            }
            for contact in client.contacts
        ],
        "contract": (
            {
                "monthly_value_usd": (contract.monthly_value_cents or 0) / 100
                if contract.monthly_value_cents
                else None,
                "renews_on": with_distance(contract.renews_on, actor),
            }
            if contract
            else "Only visible to managers and administrators."
        ),
        "link": f"/clients/{client.id}",
    }


def _short_task(task: TaskSummary, actor: Actor) -> dict[str, Any]:
    return {
        "number": task.number,
        "title": task.title,
        "status": task.status,
        "priority": task.priority,
        "due_on": with_distance(task.due_on, actor),
        "assignee": task.assignee.full_name if task.assignee else None,
        "link": task_service.task_link(task.number),
    }


class SearchClientsArgs(ToolArgs):
    query: Annotated[str, Field(max_length=160)] = Field(
        default="", description="Part of a name, an industry or a place. Leave it out to list all."
    )
    status: ClientStatus | None = Field(default=None, description="Only clients with this status.")
    team: Annotated[str, Field(max_length=80)] | None = Field(default=None, description="Only clients of this team.")
    limit: Annotated[int, Field(ge=1, le=50)] = 20


class SearchClients(Tool[SearchClientsArgs]):
    name = "search_clients"
    title = say("List clients")
    about = say("Finds clients by name, industry, place or status.")
    description = (
        "A list of clients with their status, plan and number of open and urgent tasks. Use it for questions about "
        "several clients, such as which ones are being onboarded or which have urgent problems. For details about "
        "one client, use get_client_info."
    )
    args = SearchClientsArgs

    async def plan(self, context: ToolContext, args: SearchClientsArgs) -> Plan:
        filters = given(
            quoted(args.query) if args.query else None,
            client_service.STATUS_LABELS[args.status] if args.status else None,
            say("of the team {team}", team=args.team) if args.team else None,
        )
        return Plan(say("Search clients: {filters}", filters=filters) if filters else say("Search clients"))

    async def run(self, context: ToolContext, args: SearchClientsArgs) -> Outcome:
        team = await directory_service.resolve_team(context.db, args.team) if args.team else None
        page = await client_service.list_clients(
            context.db,
            context.actor,
            search=args.query,
            status=args.status,
            team_id=team.id if team else None,
            limit=args.limit,
        )
        clients = [
            {
                "name": client.name,
                "status": client.status,
                "industry": client.industry,
                "location": client.location,
                "plan": client.plan,
                "team": client.team.name,
                "account_manager": client.account_manager.full_name if client.account_manager else None,
                "open_tasks": client.open_tasks,
                "urgent_tasks": client.urgent_tasks,
                "link": f"/clients/{client.id}",
            }
            for client in page.items
        ]
        links = tuple(client_link(client.id, client.name) for client in page.items[:5])
        summary = say("{count} client | {count} clients", count=page.total)
        return Outcome({"total": page.total, "clients": clients}, summary, links)
