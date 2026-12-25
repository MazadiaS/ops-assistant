"""Starting workflows and following them. Editing them is in app/api/admin.py."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.deps import CurrentActor, Db, Limit, Offset
from app.core.errors import NotFound
from app.core.language import say
from app.models import RunStatus, Workflow
from app.schemas.common import Page
from app.schemas.workflows import RunOut, RunStart, RunSummary, WorkflowSummary
from app.services import workflow_service
from app.services.access import visible_workflows

router = APIRouter(prefix="/workflows", tags=["Workflows"])


@router.get("")
async def list_workflows(actor: CurrentActor, db: Db) -> list[WorkflowSummary]:
    return [workflow_service.to_summary(found) for found in await workflow_service.list_available(db, actor)]


@router.post("/{workflow_id}/runs", status_code=status.HTTP_201_CREATED)
async def start_workflow(workflow_id: UUID, body: RunStart, actor: CurrentActor, db: Db) -> RunOut:
    workflow = await db.scalar(
        select(Workflow).options(joinedload(Workflow.team)).where(Workflow.id == workflow_id, visible_workflows(actor))
    )
    if workflow is None:
        raise NotFound(say("This workflow does not exist, or you cannot start it."))
    return await workflow_service.start(db, actor, await workflow_service.prepare(db, actor, workflow, body.inputs))


@router.get("/runs")
async def list_runs(
    actor: CurrentActor,
    db: Db,
    workflow_id: UUID | None = None,
    client_id: UUID | None = None,
    status: Annotated[RunStatus | None, Query()] = None,
    limit: Limit = 30,
    offset: Offset = 0,
) -> Page[RunSummary]:
    return await workflow_service.list_runs(
        db, actor, workflow_id=workflow_id, client_id=client_id, status=status, limit=limit, offset=offset
    )


@router.get("/runs/{run_id}")
async def read_run(run_id: UUID, actor: CurrentActor, db: Db) -> RunOut:
    return await workflow_service.get_run(db, actor, run_id)


@router.post("/runs/{run_id}/cancel")
async def cancel_run(run_id: UUID, actor: CurrentActor, db: Db) -> RunOut:
    return await workflow_service.cancel_run(db, actor, run_id)


@router.post("/runs/{run_id}/retry")
async def retry_run(run_id: UUID, actor: CurrentActor, db: Db) -> RunOut:
    return await workflow_service.retry_run(db, actor, run_id)
