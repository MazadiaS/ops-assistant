"""Who is acting, with which rights, and through which door."""

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, Self
from uuid import UUID

from app.core.language import say


class Role(StrEnum):
    SUPPORT = "support"
    MANAGER = "manager"
    ADMIN = "admin"

    @property
    def rank(self) -> int:
        """Each role may do everything the one below it may."""
        return {Role.SUPPORT: 1, Role.MANAGER: 2, Role.ADMIN: 3}[self]


class Via(StrEnum):
    """The door an action came through. Stored with everything that is written."""

    APP = "app"  # a person, in the interface
    CHAT = "chat"  # the assistant, asked in writing
    VOICE = "voice"  # the assistant, asked aloud
    WORKFLOW = "workflow"  # a workflow that somebody started
    SYSTEM = "system"  # the application itself

    @property
    def is_assistant(self) -> bool:
        return self in (Via.CHAT, Via.VOICE)


@dataclass(frozen=True, slots=True)
class Actor:
    """Passed to every service call.

    The assistant acts with the Actor of the person who asked, only the door is a
    different one. It therefore has exactly that person's rights and no others,
    and the audit log can tell the two apart.
    """

    user_id: UUID | None
    name: str
    role: Role
    team_ids: tuple[UUID, ...] = ()
    all_teams: bool = False
    timezone: str = "UTC"
    via: Via = Via.APP
    request_id: str | None = None
    ip: str | None = None
    # The sign-in behind it. Work that takes long looks again whether it still lives.
    session_id: UUID | None = None
    # Where the assistant was asked, so that an entry in the log leads back to it.
    conversation_id: UUID | None = None
    tool_call_id: UUID | None = None

    @property
    def is_admin(self) -> bool:
        return self.role is Role.ADMIN

    def at_least(self, role: Role) -> bool:
        return self.role.rank >= role.rank

    def sees_team(self, team_id: UUID | None) -> bool:
        return self.all_teams or team_id in self.team_ids

    @property
    def signature(self) -> str:
        """What others read. Nothing the assistant does may look as if the person had done it."""
        if self.via.is_assistant:
            return say("Assistant, for {name}", name=self.name)
        if self.via is Via.WORKFLOW:
            return say("Workflow, started by {name}", name=self.name)
        return self.name

    def through(self, via: Via, **links: Any) -> Self:
        return replace(self, via=via, **links)


SYSTEM = Actor(user_id=None, name=say("System"), role=Role.ADMIN, all_teams=True, via=Via.SYSTEM)
