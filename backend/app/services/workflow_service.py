"""Workflows: their definitions, starting them, and looking at runs. app/services/workflow_engine.py runs them."""

import secrets
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from pydantic import TypeAdapter
from sqlalchemy import case, exists, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.core.actor import Actor, Role
from app.core.basis import basis_of, require_basis
from app.core.db import after_commit, commit
from app.core.errors import Conflict, Forbidden, InvalidInput, NotFound
from app.core.language import say
from app.core.redis import enqueue
from app.core.security import encrypt
from app.models import Client, RunStatus, StepStatus, Team, User, Workflow, WorkflowRun, WorkflowRunStep
from app.schemas.common import ClientRef, Page, PersonOut, TeamRef
from app.schemas.workflows import (
    InputField,
    RunInput,
    RunOut,
    RunStepOut,
    RunSummary,
    Step,
    WorkflowChange,
    WorkflowInput,
    WorkflowOut,
    WorkflowSummary,
)
from app.services import activity_service, client_service, directory_service
from app.services.access import visible_runs, visible_workflows

STEPS: TypeAdapter[list[Step]] = TypeAdapter(list[Step])
_INPUTS: TypeAdapter[list[InputField]] = TypeAdapter(list[InputField])
_NO_RUN = say("This run does not exist, or you do not have access to it.")


def run_link(run_id: UUID) -> str:
    return f"/workflows/runs/{run_id}"


# --- Definitions -------------------------------------------------------------


def inputs_of(workflow: Workflow) -> list[InputField]:
    return _INPUTS.validate_python(workflow.inputs)


def to_summary(workflow: Workflow) -> WorkflowSummary:
    return WorkflowSummary(
        id=workflow.id,
        name=workflow.name,
        description=workflow.description,
        inputs=inputs_of(workflow),
        step_names=[step["name"] for step in workflow.steps],
        team=TeamRef.model_validate(workflow.team) if workflow.team else None,
    )


async def list_available(db: AsyncSession, actor: Actor) -> list[Workflow]:
    """What this person can start."""
    rows = await db.scalars(
        select(Workflow).options(joinedload(Workflow.team)).where(visible_workflows(actor)).order_by(Workflow.name)
    )
    return list(rows)


async def find_available(db: AsyncSession, actor: Actor, name: str) -> Workflow:
    """By name, as the assistant writes it."""
    available = await list_available(db, actor)
    wanted = name.strip().casefold()
    exact = [workflow for workflow in available if workflow.name.casefold() == wanted]
    similar = [workflow for workflow in available if wanted and wanted in workflow.name.casefold()]
    found = exact or similar
    if len(found) == 1:
        return found[0]
    names = [f"“{workflow.name}”" for workflow in (found or available)]
    if not names:
        raise NotFound(say("There is no workflow called “{name}”.", name=name))
    raise NotFound(say("There is no workflow called “{name}”. Available: {names}.", name=name, names=names))


def _to_out(workflow: Workflow, runs: int = 0, failed: int = 0) -> WorkflowOut:
    return WorkflowOut(
        id=workflow.id,
        name=workflow.name,
        description=workflow.description,
        inputs=inputs_of(workflow),
        steps=STEPS.validate_python(workflow.steps),
        min_role=workflow.min_role,
        team=TeamRef.model_validate(workflow.team) if workflow.team else None,
        is_active=workflow.is_active,
        version=workflow.version,
        updated_at=workflow.updated_at,
        basis=basis_of(_state_of(workflow)),
        runs_last_30_days=runs,
        failed_last_30_days=failed,
    )


async def list_all(db: AsyncSession) -> list[WorkflowOut]:
    """For administrators, with the ones that are switched off."""
    since = datetime.now(UTC) - timedelta(days=30)
    counts = {
        row[0]: (row[1], row[2])
        for row in await db.execute(
            select(
                WorkflowRun.workflow_id,
                func.count(),
                func.count(case((WorkflowRun.status == RunStatus.FAILED, 1))),
            )
            .where(WorkflowRun.created_at >= since)
            .group_by(WorkflowRun.workflow_id)
        )
    }
    workflows = await db.scalars(select(Workflow).options(joinedload(Workflow.team)).order_by(Workflow.name))
    return [_to_out(workflow, *counts.get(workflow.id, (0, 0))) for workflow in workflows]


async def create(db: AsyncSession, actor: Actor, data: WorkflowInput) -> tuple[WorkflowOut, str]:
    """Also returns the secret for webhooks. This is the only time that anybody sees it."""
    await _check_teams(db, data)
    secret = _new_secret()
    workflow = Workflow(id=uuid4(), version=1, signing_secret_encrypted=encrypt(secret))
    db.add(workflow)
    await _write(db, actor, workflow, _values(data), is_new=True)
    return await read(db, workflow.id), secret


async def change(db: AsyncSession, actor: Actor, workflow_id: UUID, data: WorkflowChange) -> WorkflowOut:
    await _check_teams(db, data)
    workflow = await _lock(db, workflow_id)
    before, values = _state_of(workflow), _values(data)
    if values != before:
        require_basis(data.basis, before)
        # The version is about what happens, not about how it is described.
        workflow.version += (before["inputs"], before["steps"]) != (values["inputs"], values["steps"])
        await _write(db, actor, workflow, values, is_new=False)
    return await read(db, workflow_id)


async def _write(db: AsyncSession, actor: Actor, workflow: Workflow, values: dict[str, Any], *, is_new: bool) -> None:
    for name, value in values.items():
        setattr(workflow, name, value)
    workflow.updated_by_id = actor.user_id
    try:
        await db.flush()
    except IntegrityError as exc:
        raise Conflict(say("There is already a workflow with this name."), code="name_taken") from exc
    if is_new:
        _audit(db, actor, workflow, "created", say("Created the workflow “{name}”", name=workflow.name))
    else:
        _audit(db, actor, workflow, "updated", say("Changed the workflow “{name}”", name=workflow.name))
    await commit(db)


_DEFINITION = tuple(WorkflowInput.model_fields)


def _state_of(workflow: Workflow) -> dict[str, Any]:
    """What somebody sees who opens it to change it."""
    return {name: getattr(workflow, name) for name in _DEFINITION}


def _values(data: WorkflowInput) -> dict[str, Any]:
    fields = {name: getattr(data, name) for name in _DEFINITION}
    # Lists of objects are kept as JSON.
    return fields | data.model_dump(mode="json", include={"inputs", "steps"})


async def _check_teams(db: AsyncSession, data: WorkflowInput) -> None:
    wanted = {data.team_id, *(getattr(step, "team_id", None) for step in data.steps)} - {None}
    known = set(await db.scalars(select(Team.id).where(Team.id.in_(wanted))))
    if wanted != known:
        raise InvalidInput(say("One of the chosen teams does not exist anymore."))


async def read(db: AsyncSession, workflow_id: UUID) -> WorkflowOut:
    workflow = await db.scalar(
        select(Workflow)
        .options(joinedload(Workflow.team))
        .where(Workflow.id == workflow_id)
        .execution_options(populate_existing=True)
    )
    if workflow is None:
        raise NotFound(say("This workflow does not exist."))
    return _to_out(workflow)


async def rotate_secret(db: AsyncSession, actor: Actor, workflow_id: UUID) -> str:
    workflow = await _lock(db, workflow_id)
    secret = _new_secret()
    workflow.signing_secret_encrypted = encrypt(secret)
    _audit(db, actor, workflow, "secret_replaced", say("Replaced the signing secret of “{name}”", name=workflow.name))
    await commit(db)
    return secret


async def delete(db: AsyncSession, actor: Actor, workflow_id: UUID) -> None:
    workflow = await _lock(db, workflow_id)
    active = await db.scalar(
        select(func.count())
        .select_from(WorkflowRun)
        .where(
            WorkflowRun.workflow_id == workflow_id,
            WorkflowRun.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]),
        )
    )
    if active:
        raise Conflict(say("This workflow is running right now. Wait for it, or cancel the run first."), code="running")
    _audit(db, actor, workflow, "deleted", say("Deleted the workflow “{name}” and its runs", name=workflow.name))
    await db.delete(workflow)
    await commit(db)


async def _lock(db: AsyncSession, workflow_id: UUID) -> Workflow:
    workflow = await db.get(Workflow, workflow_id, with_for_update={"key_share": True})
    if workflow is None:
        raise NotFound(say("This workflow does not exist."))
    return workflow


def _new_secret() -> str:
    return f"whsec_{secrets.token_urlsafe(32)}"


def _audit(db: AsyncSession, actor: Actor, workflow: Workflow, what: str, summary: str) -> None:
    activity_service.audit(db, actor, f"workflow.{what}", summary, entity=("workflow", workflow.id, workflow.name))
    activity_service.tell_team(db, None, "workflows.changed")


# --- Starting ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Prepared:
    """Everything is known and correct, but nothing has happened yet."""

    workflow: Workflow
    inputs: dict[str, RunInput]
    client: Client | None


async def prepare(db: AsyncSession, actor: Actor, workflow: Workflow, given: dict[str, Any]) -> Prepared:
    fields = {field.key: field for field in inputs_of(workflow)}
    if unknown := sorted(given.keys() - fields.keys()):
        listing = [f"{key} ({field.label})" for key, field in fields.items()]
        problem = say("“{name}” has no input {unknown}. It has no inputs.", name=workflow.name, unknown=unknown)
        if listing:
            known = {"name": workflow.name, "unknown": unknown, "listing": listing}
            problem = say("“{name}” has no input {unknown}. It has: {listing}.", **known)
        raise InvalidInput(problem)
    inputs: dict[str, RunInput] = {}
    missing: list[str] = []
    first_client: Client | None = None
    for position, (key, field) in enumerate(fields.items()):
        raw = given.get(key)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            if field.required:
                missing.append(field.label)
            inputs[key] = RunInput(label=field.label, type=field.type, value=None, position=position)
            continue
        value: Any
        match field.type:
            case "client":
                client = await _resolve_client(db, actor, str(raw))
                first_client = first_client or client
                value = {"id": str(client.id), "name": client.name}
            case "person":
                person = await directory_service.resolve_person(db, actor, str(raw))
                value = {"id": str(person.id), "name": person.full_name, "email": person.email}
            case _:
                value = _parse(field, raw)
        inputs[key] = RunInput(label=field.label, type=field.type, value=value, position=position)
    if missing:
        questions = [f"“{label}”" for label in missing]
        raise InvalidInput(
            say("The workflow “{name}” still needs: {questions}.", name=workflow.name, questions=questions),
            code="inputs_missing",
        )
    return Prepared(workflow, inputs, first_client)


def _parse(field: InputField, raw: Any) -> str | int | float:
    text = str(raw).strip()
    match field.type:
        case "number":
            try:
                number = float(text)
            except ValueError as exc:
                raise InvalidInput(say("{label}: “{text}” is not a number.", label=field.label, text=text)) from exc
            if number != number or abs(number) > 1e15:
                raise InvalidInput(say("{label}: this number cannot be used.", label=field.label))
            return int(number) if number.is_integer() else number
        case "date":
            try:
                return date.fromisoformat(text).isoformat()
            except ValueError as exc:
                raise InvalidInput(say("{label}: write the date like 2026-01-31.", label=field.label)) from exc
        case "choice":
            for option in field.options:
                if option.casefold() == text.casefold():
                    return option
            raise InvalidInput(say("{label}: choose one of {options}.", label=field.label, options=field.options))
        case "text" if len(text) > 300:
            raise InvalidInput(
                say("{label}: this can be at most {length:,} characters long.", label=field.label, length=300)
            )
        case _ if len(text) > 4_000:
            raise InvalidInput(
                say("{label}: this can be at most {length:,} characters long.", label=field.label, length=4_000)
            )
        case _:
            return text


async def _resolve_client(db: AsyncSession, actor: Actor, reference: str) -> Client:
    try:
        return await client_service.get_client(db, actor, UUID(reference))
    except ValueError:
        return await client_service.resolve_client(db, actor, reference)


async def start(db: AsyncSession, actor: Actor, prepared: Prepared) -> RunOut:
    workflow = prepared.workflow
    assert actor.user_id is not None
    run = WorkflowRun(
        id=uuid4(),
        workflow_id=workflow.id,
        workflow_name=workflow.name,
        workflow_version=workflow.version,
        min_role=workflow.min_role,
        inputs={key: value.model_dump(mode="json") for key, value in prepared.inputs.items()},
        started_by_id=actor.user_id,
        via=actor.via,
        client_id=prepared.client.id if prepared.client else None,
        team_id=prepared.client.team_id if prepared.client else workflow.team_id,
        conversation_id=actor.conversation_id,
        next_attempt_at=func.now(),
        steps=[
            WorkflowRunStep(position=position, definition=step, label=step["name"])
            for position, step in enumerate(workflow.steps, 1)
        ],
    )
    db.add(run)
    await db.flush()
    summary = say("Started the workflow “{name}”", name=workflow.name)
    if prepared.client:
        summary = say("Started the workflow “{name}” for {client}", name=workflow.name, client=prepared.client.name)
    record(db, actor, run, "workflow.started", summary)
    after_commit(db, lambda: enqueue("run_workflow", str(run.id)))
    await commit(db)
    return await get_run(db, actor, run.id)


def record(db: AsyncSession, actor: Actor, run: WorkflowRun, action: str, summary: str) -> None:
    """For the activity of the team, unless the workflow is not meant for everybody in it."""
    activity_service.record(
        db,
        actor,
        action,
        summary,
        entity=("workflow_run", run.id, run.workflow_name),
        team_id=run.team_id if run.min_role is Role.SUPPORT else None,
        client_id=run.client_id,
    )
    tell(db, run)


def tell(db: AsyncSession, run: WorkflowRun) -> None:
    activity_service.tell_person(db, run.started_by_id, "run.changed", id=run.id)
    if run.team_id:
        activity_service.tell_team(db, run.team_id, "run.changed", id=run.id)


# --- Runs --------------------------------------------------------------------


def _run_inputs(run: WorkflowRun) -> dict[str, RunInput]:
    """In the order in which they are asked for."""
    given = {key: RunInput.model_validate(value) for key, value in run.inputs.items()}
    return dict(sorted(given.items(), key=lambda item: item[1].position))


def _about(run: WorkflowRun) -> str | None:
    for given in _run_inputs(run).values():
        if given.type == "client" or given.value in (None, ""):
            continue
        shown = given.value["name"] if isinstance(given.value, dict) else given.value
        return activity_service.excerpt(f"{given.label}: {shown}", 80)
    return None


def _run_summary(run: WorkflowRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "workflow_id": run.workflow_id,
        "workflow_name": run.workflow_name,
        "status": run.status,
        "started_by": PersonOut.model_validate(run.started_by),
        "via": run.via,
        "client": ClientRef.model_validate(run.client) if run.client else None,
        "about": _about(run),
        "error": run.error,
        "created_at": run.created_at,
        "finished_at": run.finished_at,
    }


async def list_runs(
    db: AsyncSession,
    actor: Actor,
    *,
    workflow_id: UUID | None = None,
    client_id: UUID | None = None,
    status: RunStatus | None = None,
    limit: int = 30,
    offset: int = 0,
) -> Page[RunSummary]:
    conditions = [visible_runs(actor)]
    if workflow_id:
        conditions.append(WorkflowRun.workflow_id == workflow_id)
    if client_id:
        conditions.append(WorkflowRun.client_id == client_id)
    if status:
        conditions.append(WorkflowRun.status == status)
    total = await db.scalar(select(func.count()).select_from(WorkflowRun).where(*conditions))
    rows = await db.scalars(
        select(WorkflowRun)
        .options(joinedload(WorkflowRun.started_by), joinedload(WorkflowRun.client))
        .where(*conditions)
        .order_by(WorkflowRun.created_at.desc(), WorkflowRun.id)
        .limit(limit)
        .offset(offset)
    )
    return Page(items=[RunSummary(**_run_summary(run)) for run in rows], total=total or 0)


async def get_run(db: AsyncSession, actor: Actor, run_id: UUID) -> RunOut:
    run = await db.scalar(
        select(WorkflowRun)
        .options(joinedload(WorkflowRun.started_by), joinedload(WorkflowRun.client), selectinload(WorkflowRun.steps))
        .where(WorkflowRun.id == run_id, visible_runs(actor))
        .execution_options(populate_existing=True)
    )
    if run is None:
        raise NotFound(_NO_RUN)
    mine = actor.is_admin or run.started_by_id == actor.user_id
    return RunOut(
        **_run_summary(run),
        inputs=_run_inputs(run),
        steps=[
            RunStepOut(type=step.definition["type"], **{name: getattr(step, name) for name in _STEP_FIELDS})
            for step in run.steps
        ],
        conversation_id=run.conversation_id if run.started_by_id == actor.user_id else None,
        can_cancel=mine and not run.status.is_final,
        can_retry=mine and run.status is RunStatus.FAILED and await _may_start(db, actor, run.workflow_id),
    )


async def _may_start(db: AsyncSession, actor: Actor, workflow_id: UUID) -> bool:
    found = exists().where(Workflow.id == workflow_id, visible_workflows(actor))
    return bool(await db.scalar(select(found)))


_STEP_FIELDS = [name for name in RunStepOut.model_fields if name != "type"]


async def _lock_own_run(db: AsyncSession, actor: Actor, run_id: UUID) -> WorkflowRun:
    # First without a lock: Postgres hides rows from a locking query that the person may see, but not change.
    starter_id = await db.scalar(select(WorkflowRun.started_by_id).where(WorkflowRun.id == run_id, visible_runs(actor)))
    if starter_id is None:
        raise NotFound(_NO_RUN)
    if not actor.is_admin and starter_id != actor.user_id:
        raise Forbidden(say("Only the person who started this run, or an administrator, can do that."))
    run = await db.scalar(
        select(WorkflowRun)
        .options(selectinload(WorkflowRun.steps))
        .where(WorkflowRun.id == run_id)
        .with_for_update(of=WorkflowRun)
        .execution_options(populate_existing=True)
    )
    if run is None:
        raise NotFound(_NO_RUN)
    return run


async def cancel_run(db: AsyncSession, actor: Actor, run_id: UUID) -> RunOut:
    run = await _lock_own_run(db, actor, run_id)
    if run.status.is_final:
        raise Conflict(say("This run has finished already."), code="finished")
    run.status, run.finished_at, run.next_attempt_at = RunStatus.CANCELLED, datetime.now(UTC), None
    for step in run.steps:
        if step.status in (StepStatus.PENDING, StepStatus.RUNNING):
            step.status = StepStatus.SKIPPED
    record(
        db,
        actor,
        run,
        "workflow.cancelled",
        say("Cancelled the workflow “{name}”", name=run.workflow_name),
    )
    await commit(db)
    return await get_run(db, actor, run_id)


async def retry_run(db: AsyncSession, actor: Actor, run_id: UUID) -> RunOut:
    """Goes on with the step that failed. What has been done already is not done again."""
    run = await _lock_own_run(db, actor, run_id)
    if run.status is not RunStatus.FAILED:
        raise Conflict(say("Only a run that failed can be tried again."), code="not_failed")
    if not await _may_start(db, actor, run.workflow_id):
        raise Conflict(say("This workflow has been switched off, or you may no longer start it."), code="not_available")
    failed_at = min(step.position for step in run.steps if step.status is StepStatus.FAILED)
    for step in run.steps:
        if step.position >= failed_at:
            step.status, step.error, step.attempts, step.finished_at = StepStatus.PENDING, None, 0, None
    run.status, run.error, run.finished_at = RunStatus.QUEUED, None, None
    run.next_attempt_at = func.now()
    record(
        db,
        actor,
        run,
        "workflow.retried",
        say("Tried the workflow “{name}” again", name=run.workflow_name),
    )
    after_commit(db, lambda: enqueue("run_workflow", str(run_id)))
    await commit(db)
    return await get_run(db, actor, run_id)


async def starter_of(db: AsyncSession, run: WorkflowRun) -> User:
    return (await db.scalars(select(User).options(selectinload(User.teams)).where(User.id == run.started_by_id))).one()
