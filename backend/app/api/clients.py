from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.core.deps import CurrentActor, Db, Limit, ManagerActor, Offset
from app.models.client import ClientStatus
from app.schemas.clients import ClientCreate, ClientOut, ClientSummary, ClientUpdate, ContactInput, NoteInput
from app.schemas.common import Page
from app.services import client_service

router = APIRouter(prefix="/clients", tags=["Clients"])


@router.get("")
async def list_clients(
    actor: CurrentActor,
    db: Db,
    q: Annotated[str, Query(max_length=200)] = "",
    status: ClientStatus | None = None,
    team_id: UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[ClientSummary]:
    return await client_service.list_clients(
        db, actor, search=q.strip(), status=status, team_id=team_id, limit=limit, offset=offset
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_client(body: ClientCreate, actor: ManagerActor, db: Db) -> ClientOut:
    return client_service.to_out(actor, await client_service.create_client(db, actor, body))


@router.get("/{client_id}")
async def read_client(client_id: UUID, actor: CurrentActor, db: Db) -> ClientOut:
    return client_service.to_out(actor, await client_service.get_client(db, actor, client_id))


@router.patch("/{client_id}")
async def update_client(client_id: UUID, body: ClientUpdate, actor: ManagerActor, db: Db) -> ClientOut:
    return client_service.to_out(actor, await client_service.update_client(db, actor, client_id, body))


@router.post("/{client_id}/notes", status_code=status.HTTP_204_NO_CONTENT)
async def add_note(client_id: UUID, body: NoteInput, actor: CurrentActor, db: Db) -> None:
    """Something that happened, such as a phone call. It appears in the activity of the client."""
    await client_service.save_note(db, actor, client_id, body.note)


# Everybody keeps contacts up to date: whoever answers the phone learns first that somebody has left.
@router.post("/{client_id}/contacts", status_code=status.HTTP_201_CREATED)
async def add_contact(client_id: UUID, body: ContactInput, actor: CurrentActor, db: Db) -> ClientOut:
    return client_service.to_out(actor, await client_service.save_contact(db, actor, client_id, body))


@router.put("/{client_id}/contacts/{contact_id}")
async def update_contact(
    client_id: UUID, contact_id: UUID, body: ContactInput, actor: CurrentActor, db: Db
) -> ClientOut:
    return client_service.to_out(actor, await client_service.save_contact(db, actor, client_id, body, contact_id))


@router.delete("/{client_id}/contacts/{contact_id}")
async def delete_contact(client_id: UUID, contact_id: UUID, actor: CurrentActor, db: Db) -> ClientOut:
    return client_service.to_out(actor, await client_service.delete_contact(db, actor, client_id, contact_id))
