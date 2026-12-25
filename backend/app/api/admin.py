"""The admin area: numbers, conversations, the configuration of the assistant, settings, audit log and workflows."""

from datetime import UTC, datetime
from functools import partial
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, status

from app.core.actor import Via
from app.core.basis import Basis
from app.core.deps import AdminActor, Db, Limit, Offset
from app.core.sse import EventStreamResponse, event_stream
from app.models import Conversation, ConversationStatus
from app.models.activity import LogKind
from app.schemas.assistant import (
    ConfigInput,
    ConfigOut,
    ConfigSummary,
    ConnectionOut,
    DraftBasis,
    ModelOption,
    TryInput,
)
from app.schemas.chat import AdminConversationDetail, AdminConversationOut, Channel
from app.schemas.common import AuditOut, Page
from app.schemas.events import AgentEvents
from app.schemas.settings import CompanySettingsOut, CompanySettingsUpdate
from app.schemas.stats import StatsOut
from app.schemas.workflows import SecretOut, WorkflowChange, WorkflowInput, WorkflowOut, WorkflowSaved
from app.services import (
    activity_service,
    agent_service,
    assistant_service,
    conversation_service,
    pricing,
    settings_service,
    stats_service,
    usage_service,
    workflow_service,
)
from app.services.llm.factory import find_provider, get_provider
from app.services.speech import factory as speech

router = APIRouter(prefix="/admin", tags=["Administration"])

# Including today, as days of the administrator who asks: the same ones that the numbers are about.
Days = Annotated[int | None, Query(ge=1, le=365, description="Only the last so many days")]


# --- Numbers -----------------------------------------------------------------


@router.get("/stats")
async def read_stats(actor: AdminActor, db: Db, days: Annotated[int, Query(ge=1, le=365)] = 30) -> StatsOut:
    """Use, cost, speed and quality of the assistant, compared with the same time before."""
    return await stats_service.read(db, actor, days)


# --- Conversations -----------------------------------------------------------


@router.get("/conversations")
async def list_conversations(
    actor: AdminActor,
    db: Db,
    q: Annotated[str, Query(max_length=200)] = "",
    user_id: UUID | None = None,
    channel: Channel | None = None,
    tool: Annotated[str | None, Query(max_length=64)] = None,
    badly_rated: bool = False,
    days: Days = None,
    limit: Limit = 30,
    offset: Offset = 0,
) -> Page[AdminConversationOut]:
    """The conversations of everybody. What is searched for is written to the audit log."""
    return await conversation_service.list_all(
        db,
        actor,
        search=q.strip(),
        user_id=user_id,
        channel=Via(channel) if channel else None,
        tool_name=tool,
        badly_rated=badly_rated,
        since=stats_service.start_of(days, actor) if days else None,
        limit=limit,
        offset=offset,
    )


@router.get("/conversations/{conversation_id}")
async def read_conversation(conversation_id: UUID, actor: AdminActor, db: Db) -> AdminConversationDetail:
    """Reading the conversation of somebody else is written to the audit log."""
    return await conversation_service.read_any(db, actor, conversation_id)


# --- The assistant -----------------------------------------------------------


@router.get("/assistant")
async def list_versions(_: AdminActor, db: Db) -> list[ConfigSummary]:
    return await assistant_service.list_versions(db)


@router.get("/assistant/connection")
async def read_connection(_: AdminActor) -> ConnectionOut:
    """Which model and which speech services are connected, and what the models cost."""
    provider = find_provider()
    names = list(pricing.TOKEN_PRICES.get(provider.name, {})) if provider else []
    if provider and provider.default_model not in names:
        names.insert(0, provider.default_model)
    options = []
    for name in names:
        price = pricing.price_of(provider.name, name) if provider else None
        options.append(
            ModelOption(
                name=name, input_price=price.input if price else None, output_price=price.output if price else None
            )
        )
    return ConnectionOut(
        provider=provider.name if provider else None,
        default_model=provider.default_model if provider else None,
        models=options,
        stt=await speech.stt_name(),
        tts=await speech.tts_name(),
    )


@router.put("/assistant/draft")
async def save_draft(body: ConfigInput, actor: AdminActor, db: Db) -> ConfigOut:
    """Starts a draft, or changes the one that exists."""
    return await assistant_service.save_draft(db, actor, body)


@router.delete("/assistant/draft", status_code=status.HTTP_204_NO_CONTENT)
async def discard_draft(basis: Annotated[Basis, Query()], actor: AdminActor, db: Db) -> None:
    await assistant_service.discard_draft(db, actor, basis)


@router.post("/assistant/draft/publish")
async def publish_draft(body: DraftBasis, actor: AdminActor, db: Db) -> ConfigOut:
    """From now on every new answer uses it."""
    return await assistant_service.publish_draft(db, actor, body.basis)


_EVENTS: dict[int | str, dict[str, Any]] = {200: {"model": AgentEvents}}


@router.post("/assistant/try", response_class=EventStreamResponse, responses=_EVENTS)
async def try_version(body: TryInput, actor: AdminActor, db: Db) -> EventStreamResponse:
    """Ask any version a question. Lookups are real; actions only pretend. Nothing is stored but the cost."""
    provider = get_provider()
    await usage_service.require_budget(actor)
    now = datetime.now(UTC)
    conversation = Conversation(
        id=uuid4(),
        user_id=actor.user_id,
        title="Test",
        channel=Via.CHAT,
        status=ConversationStatus.IDLE,
        pinned=False,
        created_at=now,
        last_message_at=now,
    )
    assignment = agent_service.Assignment(
        provider,
        await assistant_service.setup_of(db, body.version),
        actor.through(Via.VOICE if body.speaking else Via.CHAT),
        conversation,
        is_test=True,
    )
    return await event_stream(partial(agent_service.answer, assignment=assignment, text=body.message))


@router.get("/assistant/{version}")
async def read_version(version: int, _: AdminActor, db: Db) -> ConfigOut:
    return await assistant_service.read_version(db, version)


@router.post("/assistant/{version}/restore")
async def restore_version(version: int, actor: AdminActor, db: Db) -> ConfigOut:
    """Publishes a copy of an old version as the newest one."""
    return await assistant_service.restore(db, actor, version)


# --- Settings ----------------------------------------------------------------


@router.get("/settings")
async def read_settings(_: AdminActor, db: Db) -> CompanySettingsOut:
    return CompanySettingsOut.model_validate(await settings_service.get_settings_row(db))


@router.patch("/settings")
async def update_settings(body: CompanySettingsUpdate, actor: AdminActor, db: Db) -> CompanySettingsOut:
    return CompanySettingsOut.model_validate(await settings_service.update_settings(db, actor, body))


# --- Audit log ---------------------------------------------------------------


@router.get("/audit")
async def read_audit_log(
    actor: AdminActor,
    db: Db,
    q: Annotated[str, Query(max_length=200)] = "",
    kind: LogKind | None = None,
    via: Via | None = None,
    action: Annotated[str | None, Query(pattern=r"^[a-z_]+(\.[a-z_]+)?$", max_length=64)] = None,
    person_id: UUID | None = None,
    conversation_id: UUID | None = None,
    days: Days = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[AuditOut]:
    """Every action of every person, of the assistant and of the application itself."""
    return await activity_service.list_everything(
        db,
        actor,
        kind=kind,
        via=via,
        action=action,
        person_id=person_id,
        conversation_id=conversation_id,
        search=q.strip(),
        since=stats_service.start_of(days, actor) if days else None,
        limit=limit,
        offset=offset,
    )


# --- Workflows ---------------------------------------------------------------


@router.get("/workflows")
async def list_workflows(_: AdminActor, db: Db) -> list[WorkflowOut]:
    return await workflow_service.list_all(db)


@router.post("/workflows", status_code=status.HTTP_201_CREATED)
async def create_workflow(body: WorkflowInput, actor: AdminActor, db: Db) -> WorkflowSaved:
    workflow, secret = await workflow_service.create(db, actor, body)
    return WorkflowSaved(**workflow.model_dump(), signing_secret=secret)


@router.get("/workflows/{workflow_id}")
async def read_workflow(workflow_id: UUID, _: AdminActor, db: Db) -> WorkflowOut:
    return await workflow_service.read(db, workflow_id)


@router.put("/workflows/{workflow_id}")
async def update_workflow(workflow_id: UUID, body: WorkflowChange, actor: AdminActor, db: Db) -> WorkflowOut:
    return await workflow_service.change(db, actor, workflow_id, body)


@router.delete("/workflows/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workflow(workflow_id: UUID, actor: AdminActor, db: Db) -> None:
    await workflow_service.delete(db, actor, workflow_id)


@router.post("/workflows/{workflow_id}/secret")
async def rotate_secret(workflow_id: UUID, actor: AdminActor, db: Db) -> SecretOut:
    return SecretOut(signing_secret=await workflow_service.rotate_secret(db, actor, workflow_id))
