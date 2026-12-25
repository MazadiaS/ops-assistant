from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from app.core.actor import SYSTEM, Via
from app.core.language import say, told
from app.core.timezones import current_timezone
from app.models.activity import LogKind

# Far more than anyone turns pages, and still a number that Postgres can handle.
MAX_OFFSET = 1_000_000


class Schema(BaseModel):
    """Response bodies."""

    model_config = ConfigDict(
        from_attributes=True,
        # A field with a default is still always sent. The frontend's types should say so.
        json_schema_serialization_defaults_required=True,
    )


class Input(BaseModel):
    """What people and the assistant send us. Unknown fields are an error, so typos do not pass silently."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="before")
    @classmethod
    def _storable(cls, data: Any) -> Any:
        if _contains_nul(data):
            raise ValueError(say("The text contains a character that cannot be stored (NUL)."))
        return data


def _contains_nul(value: Any) -> bool:
    """The one character that Postgres refuses in a text."""
    match value:
        case str():
            return "\x00" in value
        case dict():
            return any(_contains_nul(part) for pair in value.items() for part in pair)
        case list():
            return any(map(_contains_nul, value))
        case _:
            return False


def _known_timezone(value: str) -> str:
    name = current_timezone(value)
    if name is None:
        raise ValueError(say("Unknown time zone. Use a name like America/New_York."))
    return name


# A text of the application. Whoever has asked gets it in their language.
Told = Annotated[str, BeforeValidator(told)]
# People have a name of their own, the application has one in every language.
ActorName = Annotated[str, BeforeValidator(lambda name: told(SYSTEM.name) if name == SYSTEM.name else name)]
Email = Annotated[EmailStr, AfterValidator(lambda value: value.lower())]
Timezone = Annotated[str, AfterValidator(_known_timezone)]
PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
# Not stripped: spaces are legal in passwords.
NewPassword = Annotated[str, StringConstraints(strip_whitespace=False), Field(min_length=10, max_length=128)]


class PersonOut(Schema):
    id: UUID
    full_name: str


class TeamRef(Schema):
    id: UUID
    name: str


class ClientRef(Schema):
    id: UUID
    name: str


class Page[Item](Schema):
    items: list[Item]
    total: int


class LinkOut(Schema):
    """A place in the application, such as a task the assistant just created."""

    label: Told
    href: str


class ActivityOut(Schema):
    id: UUID
    created_at: datetime
    kind: LogKind
    via: Via
    actor_id: UUID | None
    actor_name: ActorName
    action: str
    entity_type: str | None
    entity_id: UUID | None
    entity_label: str | None
    client: ClientRef | None
    summary: Told
    data: dict[str, Any]
    conversation_id: UUID | None


class AuditOut(ActivityOut):
    """With what only administrators get to see."""

    tool_call_id: UUID | None
    request_id: str | None
    ip: str | None


class NotificationOut(Schema):
    id: UUID
    kind: str
    title: Told
    body: Told
    link: str | None
    read_at: datetime | None
    created_at: datetime


class NotificationList(Schema):
    items: list[NotificationOut]
    unread: int
