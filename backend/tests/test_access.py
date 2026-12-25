"""Who may see and change what.

The rules exist twice: in app/services/access.py for the queries, and as policies in Postgres. Here both
are asked about the same rows, for every kind of person, and have to give the same answer.
"""

from dataclasses import dataclass
from itertools import product
from typing import Any
from uuid import UUID, uuid4

import asyncpg
import httpx2 as httpx
import pytest
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import DBAPIError

from app.core import db as database
from app.core.actor import Actor, Role, Via
from app.core.db import UnscopedSessionError, rls_is_enforced, system_session, user_session
from app.models import (
    ActivityLog,
    Client,
    ClientContact,
    Conversation,
    DocumentChunk,
    Invitation,
    KnowledgeDocument,
    LogKind,
    Message,
    MessageRole,
    Notification,
    Permission,
    RefreshToken,
    Task,
    TaskComment,
    Team,
    ToolCall,
    ToolCallStatus,
    ToolException,
    ToolPolicy,
    UsageEvent,
    UsageKind,
    User,
    Workflow,
    WorkflowRun,
    WorkflowRunStep,
)
from app.services import access
from tests.conftest import Make, Person


@dataclass
class Company:
    teams: list[Team]
    clients: list[Client]
    people: dict[str, Person]


@pytest.fixture
async def company(make_team: Make, make_client: Make, make_person: Make) -> Company:
    """Two teams with a client each, every kind of person, and one row for every combination that a rule looks at."""
    first, second = await make_team("First"), await make_team("Second")
    clients = [await make_client(first), await make_client(second)]
    people = {
        "support": await make_person("Support One", Role.SUPPORT, first),
        "colleague": await make_person("Colleague Two", Role.SUPPORT, second),
        "in both teams": await make_person("Both Three", Role.SUPPORT, first, second),
        "without a team": await make_person("None Four", Role.SUPPORT),
        "dispatcher": await make_person("Dispatcher Five", Role.SUPPORT, all_teams=True),
        "manager": await make_person("Manager Six", Role.MANAGER, first),
        "administrator": await make_person("Admin Seven", Role.ADMIN),
    }
    some = [people["support"].id, people["colleague"].id, None]
    team_ids = [first.id, second.id]
    client_ids = [clients[0].id, clients[1].id, None]
    rows: list[Any] = [
        *(
            Task(title="x", team_id=team, client_id=client, assignee_id=assignee, created_by_id=creator)
            for team, client, assignee, creator in product(team_ids, client_ids, some, some)
        ),
        *(
            KnowledgeDocument(
                title="x",
                team_id=team,
                client_id=client,
                min_role=role,
                uploaded_by_id=uploader,
                file_name="x.md",
                content_type="text/markdown",
                size_bytes=1,
                sha256="0",
                storage_key="x",
            )
            for team, client, role, uploader in product([*team_ids, None], client_ids, Role, some)
        ),
        *(
            Workflow(
                name=f"w{number}",
                min_role=role,
                team_id=team,
                is_active=is_active,
                signing_secret_encrypted="x",
                steps=[],
            )
            for number, (role, team, is_active) in enumerate(product(Role, [*team_ids, None], [True, False]))
        ),
        *(
            ActivityLog(kind=kind, via=Via.APP, actor_id=actor, actor_name="x", action="x", team_id=team, summary="x")
            for kind, actor, team in product(LogKind, some, [*team_ids, None])
        ),
    ]
    async with system_session("test data") as db:
        db.add_all(rows)
        await db.flush()
        workflow = next(row for row in rows if isinstance(row, Workflow))
        db.add_all(
            WorkflowRun(
                workflow_id=workflow.id,
                workflow_name="w",
                workflow_version=1,
                min_role=role,
                started_by_id=person,
                team_id=team,
            )
            for person, team, role in product(some[:2], [*team_ids, None], Role)
        )
        await db.commit()
    return Company([first, second], clients, people)


RULES: list[tuple[Any, Any]] = [
    (Client, access.visible_clients),
    (Task, access.visible_tasks),
    (KnowledgeDocument, access.visible_documents),
    (WorkflowRun, access.visible_runs),
    (Workflow, access.visible_workflows),
    (ActivityLog, access.visible_work_log),
]


async def both_answers(actor: Actor, model: Any, rule: Any) -> tuple[set[UUID], set[UUID], int]:
    async with system_session("test: only the condition") as db:
        by_the_code = set(await db.scalars(select(model.id).where(rule(actor))))
        total = await db.scalar(select(func.count()).select_from(model)) or 0
    async with user_session(actor) as db:
        by_the_database = set(await db.scalars(select(model.id)))
    return by_the_code, by_the_database, total


async def test_the_code_and_the_database_agree_on_who_sees_what(company: Company) -> None:
    seen: dict[tuple[str, str], int] = {}
    for (who, person), (model, rule) in product(company.people.items(), RULES):
        by_the_code, by_the_database, total = await both_answers(person.actor, model, rule)
        case = f"{who} looking at {model.__tablename__}"
        if who == "administrator" and model in (Workflow, ActivityLog):
            # In the admin area they also get those that are switched off, and the audit log.
            assert by_the_code < by_the_database, case
            assert len(by_the_database) == total, case
        else:
            assert by_the_code == by_the_database, case
        seen[who, model.__tablename__] = len(by_the_code)

    # So that the comparison is not one of nothing with nothing.
    assert [seen[who, "clients"] for who in company.people] == [1, 1, 2, 0, 2, 1, 2]
    assert 0 < seen["support", "tasks"] < seen["dispatcher", "tasks"] == 54
    assert 0 < seen["without a team", "knowledge_documents"] < seen["manager", "knowledge_documents"]
    assert seen["manager", "knowledge_documents"] < seen["administrator", "knowledge_documents"] == 81
    assert seen["without a team", "tasks"] == seen["without a team", "activity_logs"] == 0


async def test_what_belongs_to_something_is_as_visible_as_that(company: Company) -> None:
    """Comments, contacts, passages and steps have no rules of their own."""
    async with system_session("test data") as db:
        tasks, documents, runs = [
            list(await db.scalars(select(model))) for model in (Task, KnowledgeDocument, WorkflowRun)
        ]
        db.add_all(TaskComment(task_id=task.id, body="x") for task in tasks)
        db.add_all(ClientContact(client_id=client.id, name="x") for client in company.clients)
        db.add_all(WorkflowRunStep(run_id=run.id, position=1, definition={}, label="x") for run in runs)
        db.add_all(
            DocumentChunk(document_id=document.id, ordinal=0, content="x", embedding=[0.0] * 384, embedding_model="x")
            for document in documents
        )
        await db.commit()
    pairs: list[tuple[Any, Any, Any]] = [
        (Task, TaskComment, TaskComment.task_id),
        (Client, ClientContact, ClientContact.client_id),
        (WorkflowRun, WorkflowRunStep, WorkflowRunStep.run_id),
        (KnowledgeDocument, DocumentChunk, DocumentChunk.document_id),
    ]
    for (who, person), (parent, _, column) in product(company.people.items(), pairs):
        async with user_session(person.actor) as db:
            parents, belonging = set(await db.scalars(select(parent.id))), set(await db.scalars(select(column)))
        assert parents == belonging, f"{who} looking at {column}"


async def test_personal_things_are_personal(company: Company) -> None:
    owner, colleague, admin = (company.people[who] for who in ("support", "manager", "administrator"))
    conversation = Conversation(id=uuid4(), user_id=owner.id, title="Private")
    message = Message(id=uuid4(), conversation_id=conversation.id, seq=1, role=MessageRole.USER, content=[])
    call = ToolCall(
        conversation_id=conversation.id,
        message_id=message.id,
        provider_call_id="c",
        position=0,
        tool_name="x",
        input={},
        label="x",
        status=ToolCallStatus.SUCCEEDED,
        permission="auto",
    )
    rows: list[Any] = [
        UsageEvent(kind=UsageKind.LLM, purpose="chat", provider="x", model="x", user_id=owner.id),
        Notification(user_id=owner.id, kind="x", title="x"),
        ToolException(user_id=owner.id, tool_name="x", permission=Permission.OFF),
        Invitation(email="x@x.example", role=Role.SUPPORT, token_hash="x", expires_at=func.now()),
    ]
    async with system_session("test data") as db:
        for row in (conversation, message, call):
            db.add(row)
            await db.flush()
        db.add_all(rows)
        await db.commit()

    async def visible(person: Person) -> dict[str, int]:
        kinds = (Conversation, Message, ToolCall, UsageEvent, Notification, ToolException, Invitation, RefreshToken)
        async with user_session(person.actor) as db:
            return {
                kind.__tablename__: await db.scalar(select(func.count()).select_from(kind)) or 0  # type: ignore[attr-defined]
                for kind in kinds
            }

    mine = await visible(owner)
    assert mine.pop("invitations") == 0
    assert set(mine.values()) == {1}, mine
    theirs = await visible(colleague)
    assert theirs.pop("refresh_tokens") == 1, "the own one"
    assert set(theirs.values()) == {0}, theirs
    administrators = await visible(admin)
    assert administrators.pop("notifications") == 0
    assert administrators.pop("refresh_tokens") == len(company.people), "to end them, for example after a loss"
    assert set(administrators.values()) == {1}, administrators

    # Administrators read conversations. Writing in the name of somebody else is a different thing.
    async with user_session(admin.actor) as db:
        changed = await db.execute(update(Conversation).values(title="Changed"))
        assert changed.rowcount == 0
        removed = await db.execute(delete(Message))
        assert removed.rowcount == 0


async def refused(person: Person, row: Any) -> None:
    async with user_session(person.actor) as db:
        db.add(row)
        with pytest.raises(DBAPIError, match="row-level security"):
            await db.flush()


async def test_nobody_gives_themselves_more_rights(company: Company) -> None:
    """People may change their own row. That is about their name and their settings."""
    person, admin = company.people["support"], company.people["administrator"]
    mine = update(User).where(User.id == person.id)
    changes: list[dict[str, Any]] = [
        {"role": Role.ADMIN},
        {"all_teams": True},
        {"email": "admin@fernhollow.example"},
        {"is_active": False},
    ]
    for change in changes:
        async with user_session(person.actor) as db:
            with pytest.raises(DBAPIError, match="only administrators change rights"):
                await db.execute(mine.values(**change))
    async with user_session(person.actor) as db:
        assert (await db.execute(mine.values(job_title="Technician"))).rowcount == 1
        await db.commit()
    async with user_session(admin.actor) as db:
        assert (await db.execute(mine.values(role=Role.MANAGER, all_teams=True))).rowcount == 1
        await db.commit()


async def test_nobody_writes_where_they_may_not(company: Company) -> None:
    first, second = company.teams
    support, manager = company.people["support"], company.people["manager"]
    await refused(support, Client(name="Mine now", team_id=second.id))
    await refused(support, Team(name="My own"))
    await refused(support, ToolPolicy(role=Role.SUPPORT, tool_name="create_task", permission=Permission.AUTO))
    await refused(support, ToolException(user_id=support.id, tool_name="create_task", permission=Permission.AUTO))
    await refused(manager, ToolPolicy(role=Role.MANAGER, tool_name="create_task", permission=Permission.AUTO))
    await refused(manager, Workflow(name="Mine", signing_secret_encrypted="x", steps=[]))
    await refused(support, Conversation(user_id=manager.id, title="Not mine"))
    await refused(support, UsageEvent(kind=UsageKind.LLM, purpose="x", provider="x", model="x", user_id=manager.id))

    async with user_session(support.actor) as db:
        # What they cannot see, they cannot change either.
        moved = await db.execute(update(Client).where(Client.team_id == second.id).values(team_id=first.id))
        assert moved.rowcount == 0
        promoted = await db.execute(update(User).where(User.id == manager.id).values(role=Role.SUPPORT))
        assert promoted.rowcount == 0
        members = await db.execute(delete(Team.__table__.metadata.tables["team_members"]))
        assert members.rowcount == 0


async def test_the_log_can_only_grow(company: Company, owner: asyncpg.Connection) -> None:
    support, manager = company.people["support"], company.people["manager"]

    def entry(actor_id: UUID | None) -> ActivityLog:
        return ActivityLog(kind=LogKind.AUDIT, via=Via.APP, actor_id=actor_id, actor_name="x", action="x", summary="x")

    async with user_session(support.actor) as db:
        db.add(entry(support.id))
        await db.commit()  # although this person cannot read it
        assert await db.scalar(select(func.count()).select_from(ActivityLog).where(ActivityLog.kind == "audit")) == 0
    await refused(support, entry(manager.id))
    await refused(support, entry(None))

    for statement in (update(ActivityLog).values(summary="Nothing happened"), delete(ActivityLog)):
        for session in (user_session(company.people["administrator"].actor), system_session("test")):
            async with session as db:
                with pytest.raises(DBAPIError, match="permission denied"):
                    await db.execute(statement)
    for sql in ("UPDATE activity_logs SET actor_name = ''", "DELETE FROM activity_logs", "TRUNCATE activity_logs"):
        async with owner.transaction():
            # The session that cleans up between the tests has switched the triggers off.
            await owner.execute("SET LOCAL session_replication_role = origin")
            with pytest.raises(asyncpg.InsufficientPrivilegeError, match="can only be added to"):
                async with owner.transaction():
                    await owner.execute(sql)


async def test_a_session_without_a_person_does_nothing(company: Company) -> None:
    assert database._factory is not None
    async with database._factory() as session:
        with pytest.raises(UnscopedSessionError):
            await session.scalar(select(func.count()).select_from(Client))
    assert await rls_is_enforced()
    # And if somebody reaches the database without telling it who they are, they get nothing at all.
    async with database.get_engine().connect() as connection:
        for table in ("clients", "tasks", "users", "activity_logs", "conversations", "company_settings"):
            assert (await connection.exec_driver_sql(f"SELECT count(*) FROM {table}")).scalar() == 0, table


async def test_who_somebody_is_does_not_stay_on_the_connection(company: Company) -> None:
    """The next person gets the same connection from the pool."""
    async with user_session(company.people["administrator"].actor) as db:
        assert await db.scalar(select(func.count()).select_from(Client)) == 2
        await db.commit()
        # A session goes on after a commit, and is still the same person.
        assert await db.scalar(select(func.count()).select_from(Client)) == 2
    async with database.get_engine().connect() as connection:
        assert (await connection.exec_driver_sql("SELECT count(*) FROM clients")).scalar() == 0


# --- The API as a whole ------------------------------------------------------

# Before somebody has signed in, there is nothing else to do than this.
PUBLIC = {
    "GET /api/v1/health/live",
    "GET /api/v1/health/ready",
    "POST /api/v1/auth/login",
    "POST /api/v1/auth/refresh",
    "POST /api/v1/auth/logout",
    "GET /api/v1/auth/invitations/{token}",
    "POST /api/v1/auth/invitations/{token}/accept",
    "GET /api/v1/auth/password-resets/{token}",
    "POST /api/v1/auth/password-resets/{token}",
    # The token in the address is the permission.
    "GET /api/v1/files/{token}",
}


def every_endpoint(app: Any) -> list[tuple[str, str]]:
    return [(method.upper(), path) for path, methods in app.openapi()["paths"].items() for method in methods]


def filled(path: str) -> str:
    for name, value in {"number": "1", "version": "1", "tool_name": "create_task", "role": "support"}.items():
        path = path.replace(f"{{{name}}}", value)
    while "{" in path:
        path = path[: path.index("{")] + str(uuid4()) + path[path.index("}") + 1 :]
    return path


async def test_everything_else_needs_a_session(app: Any, anonymous: httpx.AsyncClient) -> None:
    endpoints = every_endpoint(app)
    assert {f"{method} {path}" for method, path in endpoints} >= PUBLIC
    assert len(endpoints) > 70
    for method, path in endpoints:
        if f"{method} {path}" in PUBLIC:
            continue
        response = await anonymous.request(method, filled(path))
        assert response.status_code == 401, f"{method} {path}: {response.status_code}"


async def test_the_admin_area_is_for_administrators(app: Any, dana: Person, priya: Person, morgan: Person) -> None:
    endpoints = [(method, path) for method, path in every_endpoint(app) if "/admin/" in path]
    assert len(endpoints) > 30
    for (method, path), person in product(endpoints, (dana, priya)):
        response = await person.request(method, filled(path).removeprefix("/api/v1"))
        assert response.status_code == 403, f"{method} {path}: {response.status_code}"
    for method, path in endpoints:
        if method == "GET":
            response = await morgan.request(method, filled(path).removeprefix("/api/v1"))
            assert response.status_code in (200, 404), f"{method} {path}: {response.text}"
