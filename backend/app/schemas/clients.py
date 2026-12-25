from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field, HttpUrl, StringConstraints

from app.models.client import ClientStatus
from app.schemas.common import Email, Input, PersonOut, Schema, TeamRef

ClientName = Annotated[str, StringConstraints(min_length=2, max_length=160)]
Short = Annotated[str, StringConstraints(max_length=80)]
Alias = Annotated[str, StringConstraints(min_length=2, max_length=80)]


class ContactOut(Schema):
    id: UUID
    name: str
    title: str
    email: str | None
    phone: str | None
    is_primary: bool


class ContactInput(Input):
    name: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    title: Annotated[str, StringConstraints(max_length=120)] = ""
    email: Email | None = None
    phone: Annotated[str, StringConstraints(max_length=40)] | None = None
    is_primary: bool = False


class Contract(Schema):
    """Only for managers and administrators."""

    monthly_value_cents: int | None
    renews_on: date | None


class ClientSummary(Schema):
    id: UUID
    name: str
    status: ClientStatus
    team: TeamRef
    industry: str
    location: str
    plan: str
    account_manager: PersonOut | None
    open_tasks: int
    urgent_tasks: int


class ClientOut(Schema):
    id: UUID
    name: str
    aliases: list[str]
    status: ClientStatus
    team: TeamRef
    industry: str
    location: str
    website: str | None
    plan: str
    response_hours: int | None
    about: str
    account_manager: PersonOut | None
    contacts: list[ContactOut]
    # Empty for people who may not see it, which `contract_visible` tells apart from "not filled in".
    contract: Contract | None
    contract_visible: bool
    created_at: datetime
    updated_at: datetime


class ClientCreate(Input):
    name: ClientName
    team_id: UUID
    aliases: Annotated[list[Alias], Field(max_length=10)] = []
    status: ClientStatus = ClientStatus.ACTIVE
    industry: Short = ""
    location: Annotated[str, StringConstraints(max_length=160)] = ""
    website: HttpUrl | None = None
    plan: Short = ""
    response_hours: Annotated[int, Field(ge=1, le=720)] | None = None
    about: Annotated[str, StringConstraints(max_length=5000)] = ""
    account_manager_id: UUID | None = None
    monthly_value_cents: Annotated[int, Field(ge=0, le=10**12)] | None = None
    renews_on: date | None = None


class ClientUpdate(Input):
    """Only what is sent is changed."""

    name: ClientName | None = None
    team_id: UUID | None = None
    aliases: Annotated[list[Alias], Field(max_length=10)] | None = None
    status: ClientStatus | None = None
    industry: Short | None = None
    location: Annotated[str, StringConstraints(max_length=160)] | None = None
    website: HttpUrl | None = None
    plan: Short | None = None
    response_hours: Annotated[int, Field(ge=1, le=720)] | None = None
    about: Annotated[str, StringConstraints(max_length=5000)] | None = None
    account_manager_id: UUID | None = None
    monthly_value_cents: Annotated[int, Field(ge=0, le=10**12)] | None = None
    renews_on: date | None = None


class NoteInput(Input):
    note: Annotated[str, StringConstraints(min_length=3, max_length=2000)]
