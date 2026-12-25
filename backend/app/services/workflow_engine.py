"""Runs workflows, in the worker.

Every step is saved together with its result, so a worker that dies in the middle of a
run leaves nothing half done: the next one goes on with the first step that is not
finished. Steps inside our database therefore happen exactly once. A call to another
system can be repeated if the worker dies between sending it and writing that down, and
so every call carries an id that stays the same, for the receiver to recognize it by.
"""

import asyncio
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Self
from urllib.parse import urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx2 as httpx
from cryptography.fernet import InvalidToken
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.actor import Actor, Via
from app.core.config import get_settings
from app.core.db import commit, system_session, user_session
from app.core.deps import actor_for
from app.core.errors import AppError, reason
from app.core.language import say
from app.core.redis import enqueue, lost_job_id
from app.core.security import decrypt, sign_webhook
from app.core.sse import finish_anyway
from app.models import Client, RunStatus, StepStatus, Team, User, Workflow, WorkflowRun, WorkflowRunStep
from app.schemas.tasks import TaskCreate
from app.schemas.workflows import (
    REFERENCE,
    AddNoteStep,
    CreateTaskStep,
    NotifyStep,
    RunInput,
    Step,
    WebhookStep,
)
from app.services import activity_service, client_service, outbound, task_service, workflow_service
from app.services.workflow_service import STEPS, run_link, tell

logger = logging.getLogger(__name__)

# While a worker is busy with a run, nobody else may pick it up. Renewed with every step.
_LEASE = timedelta(minutes=3)
# Seconds before attempt 2, 3, ... of a call to another system.
_BACKOFF = (5, 30, 120, 600)


class StepError(Exception):
    """A step cannot be done. The message is for the person who started the workflow."""


class TemporaryError(StepError):
    """It may work in a moment."""


@dataclass(slots=True)
class Result:
    summary: str
    output: dict[str, Any] = field(default_factory=dict)
    link: str | None = None


# --- The run -----------------------------------------------------------------


async def run(run_id: UUID) -> None:
    """Do what is left of a run."""
    if not await _claim(run_id):
        return
    try:
        while (pause := await _next_step(run_id)) == 0:
            pass
    except asyncio.CancelledError:
        # The worker is being stopped. The next one need not wait until our claim runs out.
        await finish_anyway(_let_go(run_id))
        raise
    except Exception:
        # Not the fault of a step: the database was gone, for example. The sweep tries it again.
        logger.exception("workflow run interrupted", extra={"run_id": str(run_id)})
        return
    if pause is not None:
        await enqueue("run_workflow", str(run_id), defer_seconds=pause + 1)


async def _let_go(run_id: UUID) -> None:
    async with system_session("release a workflow run") as db:
        await db.execute(
            update(WorkflowRun)
            .where(WorkflowRun.id == run_id, WorkflowRun.status == RunStatus.RUNNING)
            .values(next_attempt_at=func.now())
        )
        await commit(db)


async def _claim(run_id: UUID) -> bool:
    async with system_session("claim a workflow run") as db:
        claimed = await db.scalar(
            update(WorkflowRun)
            .where(
                WorkflowRun.id == run_id,
                WorkflowRun.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
                # The clock of the database, because every server has a slightly different one.
                WorkflowRun.next_attempt_at <= func.now(),
            )
            .values(
                status=RunStatus.RUNNING,
                started_at=func.coalesce(WorkflowRun.started_at, func.now()),
                next_attempt_at=func.now() + _LEASE,
            )
            .returning(WorkflowRun.id)
        )
        await commit(db)
    return claimed is not None


async def _next_step(run_id: UUID) -> int | None:
    """Returns 0 to go on, None when the run is over, or how many seconds to wait before trying a step again."""
    async with system_session("workflow run: next step") as db:
        loaded = await _load(db, run_id)
        if loaded is None:
            return None
        current, starter = loaded
        step = next((step for step in current.steps if step.status in (StepStatus.PENDING, StepStatus.RUNNING)), None)
        if step is None:
            await _finish(db, current, None)
            return None
        if not starter.is_active:
            await _fail(db, current, step, say("The person who started this workflow no longer has an account."))
            return None
        definition = STEPS.validate_python([step.definition])[0]
        context = _Context.of(current, starter)
        if definition.only_if and not context.has(definition.only_if.input, definition.only_if.equals):
            step.status, step.finished_at = StepStatus.SKIPPED, datetime.now(UTC)
            tell(db, current)
            await commit(db)
            return 0
        step.status, step.started_at = StepStatus.RUNNING, step.started_at or datetime.now(UTC)
        step.attempts += 1
        current.next_attempt_at = func.now() + _LEASE
        tell(db, current)
        await commit(db)
        attempt, step_id = step.attempts, step.id

    # With the rights of the person who started it, and not one more.
    actor = actor_for(starter).through(Via.WORKFLOW, conversation_id=current.conversation_id)
    try:
        if isinstance(definition, WebhookStep):
            result = await _call(current, step_id, definition, context)
            async with system_session("workflow run: store the answer") as db:
                await _store(db, run_id, step_id, result)
        else:
            async with user_session(actor) as db:
                result = await _do(db, actor, definition, context)
                await _store(db, run_id, step_id, result)
    except (StepError, AppError) as exc:
        problem, temporary = reason(exc), isinstance(exc, TemporaryError)
    except Exception:
        logger.exception("workflow step failed", extra={"run_id": str(run_id), "step": definition.name})
        problem, temporary = say("Something unexpected went wrong."), True
    else:
        return 0

    async with system_session("workflow run: failed step") as db:
        loaded = await _load(db, run_id)
        if loaded is None:
            return None
        current = loaded[0]
        step = next(step for step in current.steps if step.id == step_id)
        if temporary and attempt < get_settings().workflow_step_attempts:
            pause = _BACKOFF[min(attempt, len(_BACKOFF)) - 1]
            step.status, step.error = StepStatus.PENDING, say("{problem} Trying again soon.", problem=problem)
            current.next_attempt_at = func.now() + timedelta(seconds=pause)
            tell(db, current)
            await commit(db)
            return pause
        await _fail(db, current, step, problem)
        return None


async def _load(db: AsyncSession, run_id: UUID) -> tuple[WorkflowRun, User] | None:
    """None if it was cancelled in the meantime."""
    found = await db.scalar(
        select(WorkflowRun)
        .options(selectinload(WorkflowRun.steps))
        .where(WorkflowRun.id == run_id, WorkflowRun.status == RunStatus.RUNNING)
        .with_for_update(of=WorkflowRun)
    )
    if found is None:
        return None
    return found, await workflow_service.starter_of(db, found)


async def _store(db: AsyncSession, run_id: UUID, step_id: UUID, result: Result) -> None:
    """In the same transaction as whatever the step did."""
    # Whoever cancelled the run in the meantime wins: the step is rolled back together with this.
    still_running = await db.scalar(
        select(WorkflowRun).where(WorkflowRun.id == run_id, WorkflowRun.status == RunStatus.RUNNING).with_for_update()
    )
    if still_running is None:
        await db.rollback()
        db.info.pop("after_commit", None)
        return
    await db.execute(
        update(WorkflowRunStep)
        .where(WorkflowRunStep.id == step_id)
        .values(
            status=StepStatus.SUCCEEDED,
            summary=result.summary,
            output=result.output,
            link=result.link,
            error=None,
            finished_at=datetime.now(UTC),
        )
    )
    tell(db, still_running)
    await commit(db)


async def _fail(db: AsyncSession, current: WorkflowRun, step: WorkflowRunStep, problem: str) -> None:
    now = datetime.now(UTC)
    step.status, step.error, step.finished_at = StepStatus.FAILED, problem, now
    await _finish(db, current, say("{step}: {problem}", step=step.label, problem=problem))


async def _finish(db: AsyncSession, current: WorkflowRun, error: str | None) -> None:
    starter = await workflow_service.starter_of(db, current)
    current.status = RunStatus.FAILED if error else RunStatus.SUCCEEDED
    current.error, current.finished_at, current.next_attempt_at = error, datetime.now(UTC), None
    actor = Actor(
        starter.id, starter.full_name, starter.role, via=Via.WORKFLOW, conversation_id=current.conversation_id
    )
    name = current.workflow_name
    title, summary = say("“{name}” is finished", name=name), say("The workflow “{name}” is finished", name=name)
    if error:
        title = say("“{name}” stopped", name=name)
        summary = say("The workflow “{name}” stopped: {error}", name=name, error=error)
    workflow_service.record(db, actor, current, "workflow.failed" if error else "workflow.finished", summary)
    await activity_service.notify(
        db,
        actor,
        [current.started_by_id],
        kind="workflow",
        title=title,
        body=error or "",
        link=run_link(current.id),
        include_actor=True,
    )
    await commit(db)


async def queue_lost_runs() -> None:
    """Runs whose job got lost, because Redis or a worker went down."""
    overdue = datetime.now(UTC) - timedelta(seconds=30)
    async with system_session("workflow sweep") as db:
        lost = (
            await db.execute(
                select(WorkflowRun.id, WorkflowRun.next_attempt_at)
                .where(
                    WorkflowRun.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
                    or_(WorkflowRun.next_attempt_at <= overdue, WorkflowRun.next_attempt_at.is_(None)),
                )
                .order_by(WorkflowRun.next_attempt_at)
                .limit(100)
            )
        ).all()
    for run_id, due in lost:
        await enqueue("run_workflow", str(run_id), job_id=lost_job_id(run_id, int(due.timestamp()) if due else 0))


# --- Filling in templates ----------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Context:
    """What {{...}} can refer to."""

    inputs: Mapping[str, RunInput]
    steps: Mapping[int, WorkflowRunStep]
    run: Mapping[str, str]

    @classmethod
    def of(cls, current: WorkflowRun, starter: User) -> Self:
        return cls(
            inputs={key: RunInput.model_validate(value) for key, value in current.inputs.items()},
            steps={step.position: step for step in current.steps},
            run={
                "id": str(current.id),
                "workflow": current.workflow_name,
                "started_by": starter.full_name,
                # The day it is for them. In the evening, it may be tomorrow already where the server counts.
                "date": current.created_at.astimezone(ZoneInfo(starter.timezone)).date().isoformat(),
            },
        )

    def has(self, key: str, expected: str) -> bool:
        return self._input(key, "name").casefold() == expected.strip().casefold()

    def id_of(self, key: str | None) -> UUID | None:
        """The client or person that was chosen."""
        value = self.inputs[key].value if key and key in self.inputs else None
        return UUID(value["id"]) if value else None

    def fill(self, template: str) -> str:
        return REFERENCE.sub(lambda match: self._look_up(match[1]), template).strip()

    def last_link(self) -> str | None:
        links = [step.link for _, step in sorted(self.steps.items()) if step.link]
        return links[-1] if links else None

    def _input(self, key: str, part: str) -> str:
        value = self.inputs[key].value if key in self.inputs else None
        if isinstance(value, dict):
            value = value.get(part)
        return "" if value is None else str(value)

    def _look_up(self, reference: str) -> str:
        # The definition was checked when it was saved, so everything here exists. What an optional input
        # or a skipped step did not provide is left out.
        match reference.split("."):
            case ["inputs", key, *part]:
                return self._input(key, part[0] if part else "name")
            case ["steps", number, part]:
                step = self.steps.get(int(number))
                return str(step.output.get(part, "")) if step else ""
            case ["run", part]:
                return self.run.get(part, "")
            case _:
                return ""


# --- Steps -------------------------------------------------------------------


async def _do(db: AsyncSession, actor: Actor, step: Step, context: _Context) -> Result:
    """Everything that happens in our own database. The caller commits."""
    match step:
        case CreateTaskStep():
            return await _create_task(db, actor, step, context)
        case NotifyStep():
            return await _notify(db, actor, step, context)
        case AddNoteStep():
            client = await client_service.get_client(db, actor, _required(context.id_of(step.client_input)))
            client_service.add_note(db, actor, client, context.fill(step.note))
            return Result(say("Added a note to {name}", name=client.name), link=f"/clients/{client.id}")
        case _:
            raise StepError(say("This kind of step is not known."))


def _required(value: UUID | None) -> UUID:
    if value is None:
        raise StepError(say("Nobody said which client this is for."))
    return value


async def _create_task(db: AsyncSession, actor: Actor, step: CreateTaskStep, context: _Context) -> Result:
    due_on = None
    if step.due_in_days is not None:
        due_on = task_service.today(actor) + timedelta(days=step.due_in_days)
    data = TaskCreate(
        title=context.fill(step.title)[:200],
        description=context.fill(step.description),
        kind=step.kind,
        priority=step.priority,
        due_on=due_on,
        team_id=step.team_id,
        client_id=context.id_of(step.client_input),
        assignee_id=actor.user_id if step.assignee == "starter" else context.id_of(step.assignee),
    )
    # The administrator who wrote the workflow chose the team, so it may be one that the starter is not in.
    task = await task_service.add_task(db, actor, data, any_team=True)
    link = task_service.task_link(task.number)
    return Result(
        say("Created task #{number}: {title}", number=task.number, title=task.title),
        {"number": task.number, "title": task.title, "link": f"{get_settings().public_url.rstrip('/')}{link}"},
        link,
    )


async def _notify(db: AsyncSession, actor: Actor, step: NotifyStep, context: _Context) -> Result:
    recipients: list[UUID | None]
    match step.to:
        case "starter":
            recipients = [actor.user_id]
        case "account_manager":
            client = await db.get(Client, _required(context.id_of(step.client_input)))
            recipients = [client.account_manager_id if client else None]
        case "team":
            recipients = list(await db.scalars(select(User.id).where(User.teams.any(Team.id == step.team_id))))
        case key:
            recipients = [context.id_of(key)]
    client_id = context.id_of(step.client_input)
    count = await activity_service.notify(
        db,
        actor,
        recipients,
        kind="workflow",
        title=context.fill(step.title),
        body=context.fill(step.message),
        link=context.last_link() or (f"/clients/{client_id}" if client_id else None),
        include_actor=True,
    )
    notified = say("Notified {count} person | Notified {count} people", count=count)
    return Result(notified if count else say("Nobody to notify"), {"count": count})


async def _call(current: WorkflowRun, step_id: UUID, step: WebhookStep, context: _Context) -> Result:
    """Tell another system. The signature proves that it was us, see docs/WEBHOOKS.md."""
    async with system_session("signing secret of a workflow") as db:
        encrypted = await db.scalar(select(Workflow.signing_secret_encrypted).where(Workflow.id == current.workflow_id))
    try:
        secret = decrypt(encrypted or "")
    except InvalidToken as exc:
        raise StepError(
            say("The signing secret can no longer be read, because SECRET_KEY has changed. Create a new one.")
        ) from exc
    body = json.dumps(
        {
            "id": str(step_id),
            "workflow": current.workflow_name,
            "run_id": str(current.id),
            "step": step.name,
            "started_by": context.run["started_by"],
            "data": {key: context.fill(template) for key, template in step.data.items()},
        },
        ensure_ascii=False,
    ).encode()
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "OpsAssistant-Workflows/1.0",
        "X-Ops-Delivery": str(step_id),
        "X-Ops-Signature": sign_webhook(secret, int(datetime.now(UTC).timestamp()), body),
    }
    host = urlsplit(step.url).hostname
    try:
        status = await outbound.post(step.url, body, headers)
    except outbound.BlockedAddressError as exc:
        raise StepError(reason(exc)) from exc
    except outbound.UnknownHostError as exc:
        raise TemporaryError(reason(exc)) from exc
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise TemporaryError(say("{host} did not answer in time.", host=host)) from exc
    except httpx.HTTPError as exc:
        raise TemporaryError(say("{host} could not be reached.", host=host)) from exc
    if 200 <= status < 300:
        return Result(say("{host} accepted it ({status})", host=host, status=status), {"status": status})
    problem = say("{host} answered with status {status}.", host=host, status=status)
    # These say "not now". Any other 4xx would be the same again.
    if status in (408, 425, 429) or status >= 500:
        raise TemporaryError(problem)
    raise StepError(problem)
