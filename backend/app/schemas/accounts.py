"""Signing in, people, teams and invitations."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from app.core.actor import Role
from app.core.language import Language
from app.schemas.common import Email, Input, NewPassword, PersonName, PersonOut, Schema, TeamRef, Timezone

VoiceMode = Literal["push_to_talk", "continuous"]
JobTitle = Annotated[str, StringConstraints(max_length=120)]


class Preferences(Schema):
    # None: they have never chosen one, so every browser goes by itself.
    language: Language | None = None
    notify_task_assigned: bool = True
    notify_task_comments: bool = True
    notify_workflows: bool = True
    voice_mode: VoiceMode = "push_to_talk"
    # Short tones when the microphone opens and closes.
    voice_cues: bool = True


class TeamOut(TeamRef):
    description: str


class UserOut(Schema):
    id: UUID
    email: str
    full_name: str
    job_title: str
    role: Role
    is_active: bool
    all_teams: bool
    teams: list[TeamRef]
    timezone: str
    last_login_at: datetime | None
    created_at: datetime


class ColleagueOut(Schema):
    """What everybody may know about each other."""

    id: UUID
    full_name: str
    job_title: str
    email: str
    role: Role
    teams: list[TeamRef]


class MeOut(Schema):
    user: UserOut
    preferences: Preferences
    # The teams this person can create work in.
    teams: list[TeamRef]
    company_name: str


class LoginIn(Input):
    email: Email
    password: Annotated[str, StringConstraints(strip_whitespace=False, min_length=1, max_length=128)]
    # If they have just chosen one on the sign-in page.
    language: Language | None = None


class TokenOut(Schema):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - the scheme name, not a secret
    expires_in: int
    # All tabs of a browser share the refresh cookie. This tells a tab that somebody else has signed in meanwhile.
    user_id: UUID


class ProfileUpdate(Input):
    full_name: PersonName | None = None
    job_title: JobTitle | None = None
    timezone: Timezone | None = None
    language: Language | None = None
    notify_task_assigned: bool | None = None
    notify_task_comments: bool | None = None
    notify_workflows: bool | None = None
    voice_mode: VoiceMode | None = None
    voice_cues: bool | None = None


class PasswordChange(Input):
    current_password: Annotated[str, StringConstraints(strip_whitespace=False, max_length=128)]
    new_password: NewPassword


class PasswordResetLink(Schema):
    # Shown once, to the administrator who asked for it.
    link: str
    expires_at: datetime


class PasswordResetPreview(Schema):
    email: str


class PasswordReset(Input):
    password: NewPassword


class UserUpdate(Input):
    full_name: PersonName | None = None
    job_title: JobTitle | None = None
    role: Role | None = None
    is_active: bool | None = None
    all_teams: bool | None = None
    team_ids: list[UUID] | None = None


class TeamInput(Input):
    name: Annotated[str, StringConstraints(min_length=2, max_length=80)]
    description: Annotated[str, StringConstraints(max_length=300)] = ""


class TeamDetail(TeamOut):
    member_count: int
    client_count: int


class InvitationCreate(Input):
    email: Email
    role: Role = Role.SUPPORT
    all_teams: bool = False
    team_ids: list[UUID] = Field(default_factory=list)


class InvitationOut(Schema):
    id: UUID
    email: str
    role: Role
    all_teams: bool
    team_ids: list[UUID]
    # The link works as long as this person is an administrator.
    invited_by: PersonOut
    expires_at: datetime
    created_at: datetime


class InvitationCreated(InvitationOut):
    # Shown once. Only its hash is stored.
    link: str


class InvitationPreview(Schema):
    company_name: str
    email: str
    role: Role
    expires_at: datetime


class InvitationAccept(Input):
    full_name: PersonName
    job_title: JobTitle = ""
    timezone: Timezone = "UTC"
    language: Language | None = None
    password: NewPassword
