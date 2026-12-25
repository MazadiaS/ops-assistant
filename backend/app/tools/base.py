"""What a tool of the assistant is.

A tool is a thin adapter around the same service functions that the HTTP API uses, so
access rules, validation and the audit log work the same whoever acts. Whether a tool may
be used at all, and whether a person has to confirm it, is decided outside of it: see
app/services/permission_service.py.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, ClassVar
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor, Role
from app.core.errors import InvalidInput
from app.core.language import Sentence, say
from app.models import Client, Permission, User
from app.schemas.common import Input
from app.services import client_service, directory_service
from app.services.llm.base import ToolSpec
from app.services.task_service import today


class ToolArgs(Input):
    pass


@dataclass(frozen=True, slots=True)
class ToolContext:
    db: AsyncSession
    # The person who asked, marked as working through the assistant.
    actor: Actor


@dataclass(frozen=True, slots=True)
class Fact:
    """A line on the approval card."""

    label: str
    value: str
    # What it was before, if this is a change.
    before: str | None = None


@dataclass(frozen=True, slots=True)
class Plan:
    """What a call is going to do, in words for people."""

    label: str
    # What will be different afterwards, in full. Nobody should have to approve something they cannot see.
    preview: tuple[Fact, ...] = ()
    # Set when this particular call needs a person's OK even if the tool usually does not.
    always_ask: str | None = None
    # The version of what is going to happen, if somebody could change it after it was shown.
    basis: str | None = None


@dataclass(frozen=True, slots=True)
class Link:
    """A place in the application, such as the task that was created."""

    label: str
    href: str


@dataclass(frozen=True, slots=True)
class Outcome:
    # For the model.
    data: dict[str, Any]
    # For people, on one line.
    summary: str
    links: tuple[Link, ...] = field(default=())


class Tool[Args: ToolArgs](ABC):
    name: ClassVar[str]
    # Written for people. The second one is a sentence for whoever decides about the permission.
    title: ClassVar[Sentence]
    about: ClassVar[Sentence]
    # Written for the model. Administrators can replace it.
    description: ClassVar[str]
    args: type[Args]
    # Whether it changes anything.
    writes: ClassVar[bool] = False
    # Applies to every role until an administrator decides otherwise.
    default_permission: ClassVar[Permission] = Permission.AUTO

    @abstractmethod
    async def plan(self, context: ToolContext, args: Args) -> Plan:
        """Look at the call before it runs. Raises an AppError if it cannot work,
        so that nobody is asked to approve something impossible."""

    @abstractmethod
    async def run(self, context: ToolContext, args: Args) -> Outcome:
        """Do it. The caller commits what is left to commit."""

    def spec(self, description: str | None = None) -> ToolSpec:
        return ToolSpec(self.name, description or self.description, json_schema(self.args))


def json_schema(args: type[ToolArgs]) -> dict[str, Any]:
    """The schema of the arguments, without what only confuses a model: titles,
    references, and `null` where a field can simply be left out."""
    full = args.model_json_schema()
    definitions = full.pop("$defs", {})

    def tidy(schema: dict[str, Any]) -> dict[str, Any]:
        choices = [choice for choice in schema.get("anyOf", []) if choice != {"type": "null"}]
        if len(choices) == 1:
            schema = {**choices[0], **schema}
        if reference := schema.get("$ref"):
            schema = {**definitions[reference.rsplit("/", 1)[-1]], **schema}
        result: dict[str, Any] = {}
        for key, value in schema.items():
            if key in ("title", "$ref") or (key == "default" and value in (None, "", [], {})):
                continue
            if key == "anyOf":
                if len(choices) > 1:
                    result[key] = [tidy(choice) for choice in choices]
            elif key == "properties":
                result[key] = {name: tidy(field) for name, field in value.items()}
            elif key in ("items", "additionalProperties") and isinstance(value, dict):
                result[key] = tidy(value)
            else:
                result[key] = value
        return result

    return tidy(full)


# --- Shared by several tools -------------------------------------------------


async def find_client(context: ToolContext, name: str) -> Client:
    return await client_service.resolve_client(context.db, context.actor, name)


async def find_person(context: ToolContext, name: str) -> User:
    return await directory_service.resolve_person(context.db, context.actor, name)


def who(context: ToolContext, person: User) -> Sentence:
    """For the approval card. A name alone could be somebody else of the same or a similar name."""
    if person.id == context.actor.user_id:
        return say("{name} (you)", name=person.full_name)
    if person.all_teams or person.role is Role.ADMIN:
        return say("{name} (all teams)", name=person.full_name)
    return say("{name} ({teams})", name=person.full_name, teams=[team.name for team in person.teams] or person.email)


def client_link(client_id: UUID, name: str) -> Link:
    return Link(name, f"/clients/{client_id}")


def day(value: date | None) -> Sentence:
    """Tue, Mar 3, 2026"""
    return say("{day:full}", day=value) if value else say("none")


def with_distance(value: date | None, actor: Actor) -> str | None:
    """A day for the model. Models are bad at counting days, and "correct" a year that surprises them: at the end of
    December, one of them took last January for the next one, and called an overdue task not due yet."""
    if value is None:
        return None
    days = (value - today(actor)).days
    near = {-1: "yesterday", 0: "today", 1: "tomorrow"}
    return f"{value.isoformat()} ({near.get(days) or (f'in {days} days' if days > 0 else f'{-days} days ago')})"


def local(moment: datetime, actor: Actor) -> datetime:
    """As the clock of the person shows it. In UTC, what happened this morning can be yesterday."""
    return moment.astimezone(ZoneInfo(actor.timezone))


def quoted(words: str) -> Sentence:
    return say("“{words}”", words=words)


def given(*filters: str | None) -> list[str]:
    return [part for part in filters if part]


def parse_day(value: str) -> date | None:
    """The model writes "none" to take a date away."""
    if value.strip().casefold() in ("none", "null", ""):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise InvalidInput(say("Write the date like 2026-01-31.")) from exc
