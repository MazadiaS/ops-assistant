"""Fills an empty installation with the invented company from app/demo/data.py."""

import logging
import random
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor, Role, Via
from app.core.db import commit, system_session, user_session
from app.core.deps import actor_for
from app.core.errors import Conflict, ServiceUnavailable
from app.core.language import say
from app.core.security import hash_password
from app.demo import data
from app.models import (
    ActivityLog,
    Client,
    ClientContact,
    Conversation,
    LogKind,
    Message,
    MessageRole,
    Task,
    TaskComment,
    Team,
    ToolCall,
    ToolCallStatus,
    UsageEvent,
    UsageKind,
    User,
    Workflow,
)
from app.models.knowledge import DocumentKind
from app.schemas.knowledge import Audience
from app.schemas.workflows import WorkflowInput
from app.services import knowledge_service, pricing, workflow_engine, workflow_service
from app.services.embeddings import get_embedder
from app.services.llm.base import Usage
from app.services.settings_service import get_settings_row
from app.services.task_service import STATUS_LABELS

logger = logging.getLogger(__name__)

TIMEZONE = "America/New_York"
_HISTORY_DAYS = 30
_DOCUMENTS = Path(__file__).parent / "documents"


class _Seed:
    def __init__(self, password_hash: str) -> None:
        self.password_hash = password_hash
        # The same every time, so that screenshots and tests can rely on it.
        self.random = random.Random(20)  # noqa: S311 - invented numbers, not secrets
        self.now = datetime.now(UTC)
        self.today = self.now.astimezone(ZoneInfo(TIMEZONE)).date()
        self.teams: dict[str, Team] = {}
        self.people: dict[str, User] = {}
        self.clients: dict[str, Client] = {}

    def at(self, days_ago: int, *, early: int = 7, late: int = 17) -> datetime:
        """Some moment of that working day, but never in the future."""
        day = self.today - timedelta(days=days_ago)
        moment = time(self.random.randint(early, late), self.random.randint(0, 59))
        return min(
            datetime.combine(day, moment, ZoneInfo(TIMEZONE)).astimezone(UTC),
            self.now - timedelta(minutes=self.random.randint(2, 50)),
        )

    def day(self, offset: int | None) -> date | None:
        return self.today + timedelta(days=offset) if offset is not None else None

    async def people_and_clients(self, db: AsyncSession) -> None:
        for name, description in data.TEAMS.items():
            self.teams[name] = Team(id=uuid4(), name=name, description=description)
        for person in data.PEOPLE:
            self.people[person.name] = User(
                id=uuid4(),
                email=person.email,
                full_name=person.name,
                job_title=person.title,
                role=Role(person.role),
                password_hash=self.password_hash,
                timezone=TIMEZONE,
                teams=[self.teams[team] for team in person.teams],
            )
        db.add_all([*self.teams.values(), *self.people.values()])
        await db.flush()
        for given in data.CLIENTS:
            client = Client(
                id=uuid4(),
                name=given.name,
                aliases=list(given.aliases),
                team_id=self.teams[given.team].id,
                status=given.status,
                industry=given.industry,
                location=given.location,
                website=f"https://{given.domain}",
                plan=given.plan,
                response_hours=given.hours,
                about=given.about,
                account_manager_id=self.people[given.manager].id,
                monthly_value_cents=given.monthly * 100 or None,
                renews_on=self.day(given.renews_in),
                created_at=self.at(given.since),
            )
            self.clients[given.name] = client
            db.add(client)
        await db.flush()
        for given in data.CLIENTS:
            for position, (name, title, phone) in enumerate(given.contacts):
                mailbox = name.lower().replace("dr. ", "").split()[0]
                db.add(
                    ClientContact(
                        client_id=self.clients[given.name].id,
                        name=name,
                        title=title,
                        email=f"{mailbox}@{given.domain}",
                        phone=f"(614) 555-{phone}",
                        is_primary=position == 0,
                    )
                )

    def _log(self, at: datetime, author: User, action: str, summary: str, **details: Any) -> ActivityLog:
        return ActivityLog(
            kind=LogKind.WORK,
            via=details.pop("via", Via.APP),
            actor_id=author.id,
            actor_name=author.full_name,
            action=action,
            summary=summary,
            created_at=at,
            data={"demo": True},
            **details,
        )

    async def work(self, db: AsyncSession) -> None:
        for given in data.TASKS:
            created, author = self.at(given.created, late=15), self.people[given.by]
            closed = self.at(given.closed, early=16, late=18) if given.closed is not None else None
            client = self.clients[given.client] if given.client else None
            team = self.teams[given.team]
            task = Task(
                id=uuid4(),
                title=given.title,
                description=given.text,
                kind=given.kind,
                status=given.status,
                priority=given.priority,
                due_on=self.day(given.due),
                closed_at=closed,
                team_id=team.id,
                client_id=client.id if client else None,
                assignee_id=self.people[given.assignee].id if given.assignee else None,
                created_by_id=author.id,
                created_via=Via(given.via),
                created_at=created,
                updated_at=closed or created,
            )
            db.add(task)
            # One after the other: the numbers should rise with the dates.
            await db.flush()
            await db.refresh(task, ["number"])
            about: dict[str, Any] = {
                "entity_type": "task",
                "entity_id": task.id,
                "entity_label": f"#{task.number} {task.title}"[:255],
                "team_id": team.id,
                "client_id": client.id if client else None,
            }
            text = say("Created task #{number}: {title}", number=task.number, title=task.title)
            if client:
                text = say(
                    "Created task #{number} for {client}: {title}",
                    number=task.number,
                    client=client.name,
                    title=task.title,
                )
            db.add(self._log(created, author, "task.created", text, via=Via(given.via), **about))
            latest = created
            for name, body in given.comments:
                commented = min(
                    latest + timedelta(hours=self.random.randint(1, 5), minutes=self.random.randint(0, 59)),
                    self.now - timedelta(minutes=1),
                )
                latest = min(commented, closed) if closed else commented
                writer = self.people[name]
                db.add(TaskComment(task_id=task.id, author_id=writer.id, body=body, created_at=latest))
                text = say("Commented on task #{number}: {excerpt}", number=task.number, excerpt=body)
                db.add(self._log(latest, writer, "task.commented", text, **about))
            if closed:
                worker = self.people[given.assignee or given.by]
                text = say(
                    "Closed task #{number} as {status}: {title}",
                    number=task.number,
                    status=STATUS_LABELS[task.status],
                    title=task.title,
                )
                db.add(self._log(closed, worker, "task.updated", text, **about))
        for days_ago, name, writer_name, note in data.NOTES:
            client = self.clients[name]
            db.add(
                self._log(
                    self.at(days_ago),
                    self.people[writer_name],
                    "note.added",
                    note,
                    entity_type="client",
                    entity_id=client.id,
                    entity_label=client.name,
                    team_id=client.team_id,
                    client_id=client.id,
                )
            )

    async def history(self, db: AsyncSession) -> None:
        """Conversations of the last weeks, so that the admin area has numbers to show. All of them are invented."""
        for days_ago in range(_HISTORY_DAYS, 0, -1):
            weekend = (self.today - timedelta(days=days_ago)).weekday() >= 5
            for _ in range(self.random.randint(0, 1) if weekend else self.random.randint(3, 8)):
                exchange = self.random.choice(data.EXCHANGES)
                person = self.random.choice([user for user in self.people.values() if user.role in exchange.roles])
                await self._conversation(db, person, exchange, self.at(days_ago))

    async def _conversation(self, db: AsyncSession, person: User, exchange: data.Exchange, at: datetime) -> None:
        dice = self.random
        via = Via.VOICE if dice.random() < 0.3 else Via.CHAT
        model = "claude-opus-5-6"
        conversation_id, first_id, call_id = uuid4(), uuid4(), uuid4()
        failed = not exchange.decision and dice.random() < 0.03
        first_text = dice.randint(700, 1_500) if via is Via.VOICE else dice.randint(900, 2_600)
        run_ms = first_text + dice.randint(1_200, 4_500)
        # Conversations are only the start of a prompt: most of it is read from the cache.
        steps = [
            Usage(input=dice.randint(60, 400), cache_read=dice.randint(5_200, 5_900), output=dice.randint(60, 180)),
            Usage(input=dice.randint(300, 1_800), cache_read=dice.randint(5_300, 6_200), output=dice.randint(70, 260)),
        ]
        db.add(
            Conversation(
                id=conversation_id,
                user_id=person.id,
                title=exchange.question[:120],
                channel=via,
                last_message_at=at,
                created_at=at,
            )
        )
        await db.flush()

        def answer(content: list[dict[str, Any]], text: str, step: int, **extra: Any) -> dict[str, Any]:
            usage = steps[step]
            return {
                "conversation_id": conversation_id,
                "seq": step + 2,
                "role": MessageRole.ASSISTANT,
                "via": via,
                "content": content,
                "text": text,
                "provider": "anthropic",
                "model": model,
                "config_version": 0,
                "usage": usage.as_dict(),
                "cost_micros": pricing.of_tokens("anthropic", model, usage).micros,
                "created_at": at + timedelta(seconds=2 + step * 3),
                **extra,
            }

        provider_id = f"toolu_demo{call_id.hex[:16]}"
        wanted = {"type": "tool_use", "id": provider_id, "name": exchange.tool, "input": exchange.input}
        text = "That did not work because of a technical problem. Please try again." if failed else exchange.answer
        timings = {"first_text_ms": first_text, "run_ms": run_ms, "steps": 2}
        if via is Via.VOICE:
            timings["first_audio_ms"] = first_text + dice.randint(250, 600)
        rating = dice.choices((None, 1, -1), (0.72, 0.24, 0.04))[0]
        note = "Not what I asked" if rating == -1 else None
        question = {"type": "text", "text": exchange.question}
        db.add_all(
            [
                Message(
                    conversation_id=conversation_id,
                    seq=1,
                    role=MessageRole.USER,
                    via=via,
                    content=[question],
                    text=exchange.question,
                    created_at=at,
                ),
                Message(id=first_id, **answer([wanted], "", 0, stop_reason="tool_use", timings={})),
                Message(
                    **answer(
                        [{"type": "text", "text": text}],
                        text,
                        1,
                        stop_reason="end",
                        timings=timings,
                        rating=rating,
                        rating_note=note,
                    )
                ),
            ]
        )
        await db.flush()
        status = {"": ToolCallStatus.SUCCEEDED, "approved": ToolCallStatus.SUCCEEDED}.get(
            exchange.decision, ToolCallStatus.DECLINED
        )
        if failed:
            status = ToolCallStatus.FAILED
        summary = exchange.summary
        if failed:
            summary = say("This did not work because of a technical problem in the application.")
        # Every action is in the audit log as well, see agent_service.
        db.add(
            ActivityLog(
                kind=LogKind.AUDIT,
                via=via,
                actor_id=person.id,
                actor_name=person.full_name,
                action=f"tool.{status.value}",
                summary=say("{action} ({result})", action=exchange.label, result=summary) if failed else exchange.label,
                entity_type="tool_call",
                entity_id=call_id,
                entity_label=exchange.tool,
                conversation_id=conversation_id,
                tool_call_id=call_id,
                created_at=at + timedelta(seconds=2),
                data={"demo": True, "tool": exchange.tool, "input": exchange.input},
            )
        )
        db.add(
            ToolCall(
                id=call_id,
                conversation_id=conversation_id,
                message_id=first_id,
                provider_call_id=provider_id,
                position=0,
                tool_name=exchange.tool,
                input=exchange.input,
                label=exchange.label,
                status=status,
                permission="ask" if exchange.decision else "auto",
                decided_by_id=person.id if exchange.decision else None,
                decided_at=at + timedelta(seconds=4) if exchange.decision else None,
                decided_via=via if exchange.decision else None,
                output="Example",
                summary=summary,
                duration_ms=dice.randint(12, 240),
                created_at=at + timedelta(seconds=2),
            )
        )
        shared = {
            "purpose": via.value,
            "user_id": person.id,
            "conversation_id": conversation_id,
            "created_at": at,
        }
        for usage in steps:
            db.add(
                UsageEvent(
                    kind=UsageKind.LLM,
                    provider="anthropic",
                    model=model,
                    config_version=0,
                    input_tokens=usage.input,
                    cache_read_tokens=usage.cache_read,
                    output_tokens=usage.output,
                    cost_micros=pricing.of_tokens("anthropic", model, usage).micros,
                    latency_ms=run_ms // 2,
                    first_result_ms=first_text // 2,
                    **shared,
                )
            )
        if via is Via.VOICE:
            audio = len(exchange.question) * 62
            db.add_all(
                [
                    UsageEvent(
                        kind=UsageKind.STT,
                        provider="openai",
                        model="gpt-transcribe",
                        audio_ms=audio,
                        cost_micros=pricing.of_transcription("openai", "gpt-transcribe", audio).micros,
                        latency_ms=dice.randint(300, 700),
                        **shared,
                    ),
                    UsageEvent(
                        kind=UsageKind.TTS,
                        provider="elevenlabs",
                        model="eleven_v4_turbo",
                        characters=len(text),
                        cost_micros=pricing.of_speech("elevenlabs", "eleven_v4_turbo", characters=len(text)).micros,
                        latency_ms=dice.randint(400, 900),
                        **shared,
                    ),
                ]
            )


async def seed(password: str, *, history: bool) -> list[tuple[str, str]]:
    """Returns the accounts that were created, as pairs of email and role."""
    password_hash = await hash_password(password)
    try:
        # The first time, this downloads the model. If that does not work, nothing has been written yet.
        await get_embedder().embed_query("Is everything there?")
    except Exception as exc:
        logger.warning("embedding model not loaded", exc_info=True)
        raise ServiceUnavailable(
            "The model that finds documents by their meaning could not be loaded, so nothing was created. "
            "The first time it needs an internet connection. Please try again."
        ) from exc
    async with system_session("fill in the demo company") as db:
        if await db.scalar(select(exists().where(Team.id.is_not(None)))) or await db.scalar(
            select(exists().where(Client.id.is_not(None)))
        ):
            raise Conflict("There are teams or clients already. The demo company is only for an empty installation.")
        run = _Seed(password_hash)
        settings = await get_settings_row(db)
        settings.company_name, settings.company_about = data.COMPANY, data.ABOUT
        await run.people_and_clients(db)
        await run.work(db)
        if history:
            await run.history(db)
        await commit(db)

    boss = run.people["Morgan Ellery"]
    actor = Actor(
        user_id=boss.id, name=boss.full_name, role=Role.ADMIN, timezone=TIMEZONE, all_teams=True, via=Via.SYSTEM
    )
    workflows: dict[str, UUID] = {}
    async with user_session(actor) as db:
        for definition in data.workflows({name: str(team.id) for name, team in run.teams.items()}):
            workflows[definition["name"]] = (
                await workflow_service.create(db, actor, WorkflowInput.model_validate(definition))
            )[0].id
    await _add_documents(actor, run.clients)
    if history:
        await _run_workflows(run, workflows)
    return [(person.email, person.role) for person in data.PEOPLE]


async def _run_workflows(run: _Seed, workflows: dict[str, UUID]) -> None:
    for name, starter, via, given in data.RUNS:
        actor = actor_for(run.people[starter], via=Via(via))
        inputs = {key: str(run.day(value)) if isinstance(value, int) else value for key, value in given.items()}
        async with user_session(actor) as db:
            workflow = await db.get_one(Workflow, workflows[name])
            started = await workflow_service.start(
                db, actor, await workflow_service.prepare(db, actor, workflow, inputs)
            )
        await workflow_engine.run(started.id)


async def _add_documents(actor: Actor, clients: dict[str, Client]) -> None:
    ids: list[UUID] = []
    for file_name, title, kind, audience in data.DOCUMENTS:
        wanted = Audience(
            client_id=clients[audience["client"]].id if "client" in audience else None,
            min_role=Role(audience.get("min_role", "support")),
        )
        content = (_DOCUMENTS / file_name).read_bytes()
        async with user_session(actor) as db:
            document = await knowledge_service.upload(db, actor, file_name, content, title, DocumentKind(kind), wanted)
            ids.append(document.id)
    # Here and not only by the worker, so that the demo is complete when this command has finished.
    for document_id in ids:
        await knowledge_service.process(document_id)
