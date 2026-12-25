from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.core.deps import CurrentActor, Db, Limit, Offset
from app.core.errors import InvalidInput
from app.core.language import say
from app.schemas.common import ActivityOut, Input, NotificationList, Page
from app.services import activity_service

router = APIRouter(tags=["Activity"])

EntityType = Literal["client", "task", "document", "workflow_run"]


@router.get("/activity")
async def list_activity(
    actor: CurrentActor,
    db: Db,
    about: activity_service.About | None = None,
    client_id: UUID | None = None,
    entity_type: EntityType | None = None,
    entity_id: UUID | None = None,
    person_id: UUID | None = None,
    team_id: UUID | None = None,
    since: datetime | None = None,
    limit: Limit = 30,
    offset: Offset = 0,
) -> Page[ActivityOut]:
    """What happened to clients, tasks, documents and workflows of the own teams."""
    if (entity_type is None) != (entity_id is None):
        raise InvalidInput(say("Give both entity_type and entity_id, or neither."))
    if since and since.tzinfo is None:
        raise InvalidInput(say("The time needs a time zone, for example 2026-01-31T09:00:00Z."))
    entity = (entity_type, entity_id) if entity_type and entity_id else None
    return await activity_service.list_work(
        db,
        actor,
        about=about,
        client_id=client_id,
        entity=entity,
        person_id=person_id,
        team_id=team_id,
        since=since,
        limit=limit,
        offset=offset,
    )


@router.get("/notifications")
async def list_notifications(
    actor: CurrentActor, db: Db, limit: Annotated[int, Query(ge=1, le=100)] = 30
) -> NotificationList:
    assert actor.user_id is not None
    return await activity_service.list_notifications(db, actor.user_id, limit=limit)


class ReadIn(Input):
    # Without an id, all of them.
    notification_id: UUID | None = None


@router.post("/notifications/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_read(body: ReadIn, actor: CurrentActor, db: Db) -> None:
    assert actor.user_id is not None
    await activity_service.mark_read(db, actor.user_id, body.notification_id)
