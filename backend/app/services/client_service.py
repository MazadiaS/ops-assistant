"""Clients and their contacts."""

import json
import re
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, Text, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload, selectinload

from app.core.actor import Actor, Role
from app.core.db import commit
from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.language import say
from app.models import Client, ClientContact, ClientStatus, Task, TaskPriority, TaskStatus, Team, User
from app.schemas.clients import (
    ClientCreate,
    ClientOut,
    ClientSummary,
    ClientUpdate,
    ContactInput,
    ContactOut,
    Contract,
)
from app.schemas.common import Page, PersonOut, TeamRef
from app.services import activity_service
from app.services.access import every_word, like, require_team, visible_clients

_FULL = (joinedload(Client.team), joinedload(Client.account_manager), selectinload(Client.contacts))
_REQUIRED = ("name", "team_id", "status", "industry", "location", "plan", "about", "aliases")
# The words for the log. What a client pays is not for everybody, so it only says that something about it was changed.
STATUS_LABELS = {
    ClientStatus.ONBOARDING: say("onboarding"),
    ClientStatus.ACTIVE: say("active"),
    ClientStatus.PAUSED: say("paused"),
    ClientStatus.ENDED: say("ended"),
}
_FIELDS = {
    "name": say("name"),
    "team_id": say("team"),
    "aliases": say("other names"),
    "status": say("status"),
    "industry": say("industry"),
    "location": say("location"),
    "website": say("website"),
    "plan": say("plan"),
    "response_hours": say("response time"),
    "about": say("description"),
    "account_manager_id": say("account manager"),
    "monthly_value_cents": say("contract"),
    "renews_on": say("contract"),
}


def sees_contracts(actor: Actor) -> bool:
    return actor.at_least(Role.MANAGER)


def contract_of(actor: Actor, client: Client) -> Contract | None:
    """The one place that hands out what a client pays."""
    if not sees_contracts(actor):
        return None
    return Contract(monthly_value_cents=client.monthly_value_cents, renews_on=client.renews_on)


def to_out(actor: Actor, client: Client) -> ClientOut:
    return ClientOut(
        id=client.id,
        name=client.name,
        aliases=client.aliases,
        status=client.status,
        team=TeamRef.model_validate(client.team),
        industry=client.industry,
        location=client.location,
        website=client.website,
        plan=client.plan,
        response_hours=client.response_hours,
        about=client.about,
        account_manager=PersonOut.model_validate(client.account_manager) if client.account_manager else None,
        contacts=[ContactOut.model_validate(contact) for contact in client.contacts],
        contract=contract_of(actor, client),
        contract_visible=sees_contracts(actor),
        created_at=client.created_at,
        updated_at=client.updated_at,
    )


async def get_client(db: AsyncSession, actor: Actor, client_id: UUID) -> Client:
    client = await db.scalar(select(Client).options(*_FULL).where(Client.id == client_id, visible_clients(actor)))
    if client is None:
        raise NotFound(say("This client does not exist, or belongs to another team."))
    return client


def _open_tasks(*conditions: ColumnElement[bool]) -> ColumnElement[int]:
    return (
        select(func.count())
        .select_from(Task)
        .where(Task.client_id == Client.id, Task.status.not_in([TaskStatus.DONE, TaskStatus.CANCELLED]), *conditions)
        .scalar_subquery()
    )


async def list_clients(
    db: AsyncSession,
    actor: Actor,
    *,
    search: str = "",
    status: ClientStatus | None = None,
    team_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Page[ClientSummary]:
    conditions = [visible_clients(actor)]
    conditions += every_word(search, Client.name, cast(Client.aliases, Text), Client.industry, Client.location)
    if status:
        conditions.append(Client.status == status)
    if team_id:
        conditions.append(Client.team_id == team_id)

    total = await db.scalar(select(func.count()).select_from(Client).where(*conditions))
    rows = await db.execute(
        select(Client, _open_tasks(), _open_tasks(Task.priority == TaskPriority.URGENT))
        .options(joinedload(Client.team), joinedload(Client.account_manager))
        .where(*conditions)
        .order_by(Client.name)
        .limit(limit)
        .offset(offset)
    )
    return Page(
        items=[
            ClientSummary(
                id=client.id,
                name=client.name,
                status=client.status,
                team=TeamRef.model_validate(client.team),
                industry=client.industry,
                location=client.location,
                plan=client.plan,
                account_manager=PersonOut.model_validate(client.account_manager) if client.account_manager else None,
                open_tasks=open_tasks,
                urgent_tasks=urgent_tasks,
            )
            for client, open_tasks, urgent_tasks in rows
        ],
        total=total or 0,
    )


async def find_by_name(db: AsyncSession, actor: Actor, name: str, *, limit: int = 5) -> Sequence[Client]:
    """The client somebody means, or the likely ones. One result means there is no doubt.

    People abbreviate, mistype, and speech recognition writes what it hears ("Harbor Dentle").
    An exact name or alias wins, then a part of the name, then whatever looks similar.
    """
    name = " ".join(name.split())
    if not name:
        return []
    # With the quotes around it, a name in the list of aliases only matches as a whole.
    quoted = json.dumps(name.lower(), ensure_ascii=False)
    known_as = or_(
        func.lower(Client.name) == name.lower(),
        func.strpos(func.lower(cast(Client.aliases, Text)), quoted) > 0,
    )
    base = select(Client).options(*_FULL).where(visible_clients(actor))
    # "Harbor (Service Desk)", as the question says it when two teams have a client of the same name.
    if (named := re.fullmatch(r"(.+) \((.+)\)", name)) and (
        of_team := (
            await db.scalars(
                base.join(Client.team).where(
                    func.lower(Client.name) == named[1].lower(), func.lower(Team.name) == named[2].lower()
                )
            )
        ).all()
    ):
        return of_team
    exact = (await db.scalars(base.where(known_as).limit(limit))).all()
    if exact:
        return exact
    partial = (await db.scalars(base.where(Client.name.ilike(like(name))).order_by(Client.name).limit(limit))).all()
    if partial:
        return partial
    closeness = func.greatest(
        func.similarity(Client.name, name),
        func.word_similarity(name, Client.name),
        func.word_similarity(name, cast(Client.aliases, Text)),
    )
    similar = base.add_columns(closeness).where(closeness >= 0.35).order_by(closeness.desc(), Client.name)
    found = (await db.execute(similar.limit(limit))).all()
    if not found:
        return []
    # A clear winner is not a question.
    best = found[0][1]
    return [client for client, score in found if score >= best - 0.15]


async def resolve_client(db: AsyncSession, actor: Actor, name: str) -> Client:
    """Exactly one, or an error that says which ones it could be."""
    found = await find_by_name(db, actor, name)
    if len(found) == 1:
        return found[0]
    if not found:
        raise NotFound(say("There is no client called “{name}” in your teams.", name=name), code="client_unknown")
    names = [f"{client.name} ({client.team.name})" for client in found]
    raise InvalidInput(say("“{name}” could be: {names}. Which one?", name=name, names=names), code="client_ambiguous")


async def names_for_speech(db: AsyncSession, actor: Actor, *, limit: int = 80) -> list[str]:
    """Names that speech recognition should expect."""
    rows = await db.execute(
        select(Client.name, Client.aliases)
        .where(visible_clients(actor), Client.status != ClientStatus.ENDED)
        .order_by(Client.updated_at.desc())
        .limit(limit)
    )
    return [name for client_name, aliases in rows for name in (client_name, *aliases)]


async def _check(db: AsyncSession, actor: Actor, changes: dict[str, Any]) -> None:
    if "team_id" in changes:
        require_team(actor, changes["team_id"])
    if changes.get("account_manager_id"):
        manager = await db.get(User, changes["account_manager_id"])
        if manager is None or not manager.is_active:
            raise InvalidInput(say("This account manager does not exist or is no longer active."))
    if changes.get("website"):
        changes["website"] = str(changes["website"])
    if "aliases" in changes:
        changes["aliases"] = list(dict.fromkeys(changes["aliases"]))


async def _save(db: AsyncSession) -> None:
    try:
        await db.flush()
    except IntegrityError as exc:
        if "uq_clients_team_id_name" in str(exc.orig):
            raise Conflict(say("This team already has a client with this name."), code="name_taken") from exc
        raise


async def create_client(db: AsyncSession, actor: Actor, data: ClientCreate) -> Client:
    fields = data.model_dump()
    await _check(db, actor, fields)
    client = Client(**fields)
    db.add(client)
    await _save(db)
    _log(db, actor, client, "client.created", say("Added the client {name}", name=client.name))
    await commit(db)
    return await get_client(db, actor, client.id)


async def update_client(db: AsyncSession, actor: Actor, client_id: UUID, data: ClientUpdate) -> Client:
    client = await _lock(db, actor, client_id)
    changes = data.model_dump(exclude_unset=True)
    for field in _REQUIRED:
        if field in changes and changes[field] is None:
            raise InvalidInput(say("The {field} cannot be empty.", field=_FIELDS[field]))
    await _check(db, actor, changes)
    changed = [field for field, value in changes.items() if getattr(client, field) != value]
    if not changed:
        return await get_client(db, actor, client_id)
    former_team = client.team_id
    for field in changed:
        setattr(client, field, changes[field])
    await _save(db)
    if client.team_id != former_team:
        activity_service.tell_team(db, former_team, "client.changed", id=client.id)
    fields = list(dict.fromkeys(_FIELDS[field] for field in changed))
    _log(db, actor, client, "client.updated", say("Changed {name}: {fields}", name=client.name, fields=fields))
    await commit(db)
    return await get_client(db, actor, client_id)


async def _lock(db: AsyncSession, actor: Actor, client_id: UUID) -> Client:
    client = await db.scalar(
        select(Client).where(Client.id == client_id, visible_clients(actor)).with_for_update(key_share=True)
    )
    if client is None:
        raise NotFound(say("This client does not exist, or belongs to another team."))
    return client


def _log(db: AsyncSession, actor: Actor, client: Client, action: str, summary: str) -> None:
    activity_service.record(
        db,
        actor,
        action,
        summary,
        entity=("client", client.id, client.name),
        team_id=client.team_id,
        client_id=client.id,
    )
    activity_service.tell_team(db, client.team_id, "client.changed", id=client.id)


def add_note(db: AsyncSession, actor: Actor, client: Client, note: str) -> None:
    """Something that happened with a client, such as a phone call. The caller commits."""
    _log(db, actor, client, "note.added", note)


async def save_note(db: AsyncSession, actor: Actor, client_id: UUID, note: str) -> Client:
    client = await get_client(db, actor, client_id)
    add_note(db, actor, client, note)
    await commit(db)
    return client


# --- Contacts ----------------------------------------------------------------


async def save_contact(
    db: AsyncSession, actor: Actor, client_id: UUID, data: ContactInput, contact_id: UUID | None = None
) -> Client:
    client = await _lock(db, actor, client_id)
    contacts = list(await db.scalars(select(ClientContact).where(ClientContact.client_id == client.id)))
    if contact_id:
        contact = next((found for found in contacts if found.id == contact_id), None)
        if contact is None:
            raise NotFound(say("This contact does not exist anymore."))
        for field, value in data.model_dump().items():
            setattr(contact, field, value)
    else:
        contact = ClientContact(client_id=client.id, **data.model_dump())
        db.add(contact)
    if data.is_primary:
        for other in contacts:
            other.is_primary = other is contact
    names = {"name": contact.name, "client": client.name}
    changed, added = (
        say("Changed the contact {name} at {client}", **names),
        say("Added the contact {name} at {client}", **names),
    )
    _log(db, actor, client, "client.contact_saved", changed if contact_id else added)
    await commit(db)
    return await get_client(db, actor, client_id)


async def delete_contact(db: AsyncSession, actor: Actor, client_id: UUID, contact_id: UUID) -> Client:
    client = await _lock(db, actor, client_id)
    contact = await db.get(ClientContact, contact_id)
    if contact is None or contact.client_id != client.id:
        raise NotFound(say("This contact does not exist anymore."))
    await db.delete(contact)
    _log(
        db,
        actor,
        client,
        "client.contact_deleted",
        say("Removed the contact {name} from {client}", name=contact.name, client=client.name),
    )
    await commit(db)
    return await get_client(db, actor, client_id)
