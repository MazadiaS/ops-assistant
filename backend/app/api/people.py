"""Colleagues, for everybody; accounts, teams and invitations, for administrators."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.core.deps import AdminActor, CurrentActor, Db
from app.schemas.accounts import (
    ColleagueOut,
    InvitationCreate,
    InvitationCreated,
    InvitationOut,
    PasswordResetLink,
    TeamDetail,
    TeamInput,
    TeamOut,
    UserOut,
    UserUpdate,
)
from app.services import auth_service, directory_service, people_service

router = APIRouter(tags=["People"])


@router.get("/colleagues")
async def list_colleagues(
    _: CurrentActor,
    db: Db,
    q: Annotated[str, Query(max_length=100)] = "",
    team_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[ColleagueOut]:
    found = await directory_service.list_colleagues(db, search=q.strip(), team_id=team_id, limit=limit)
    return [ColleagueOut.model_validate(person) for person in found]


@router.get("/teams")
async def list_teams(_: CurrentActor, db: Db) -> list[TeamDetail]:
    return await people_service.list_teams(db)


@router.post("/admin/teams", status_code=status.HTTP_201_CREATED)
async def create_team(body: TeamInput, actor: AdminActor, db: Db) -> TeamOut:
    return TeamOut.model_validate(await people_service.save_team(db, actor, body))


@router.put("/admin/teams/{team_id}")
async def update_team(team_id: UUID, body: TeamInput, actor: AdminActor, db: Db) -> TeamOut:
    return TeamOut.model_validate(await people_service.save_team(db, actor, body, team_id))


@router.delete("/admin/teams/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_team(team_id: UUID, actor: AdminActor, db: Db) -> None:
    await people_service.delete_team(db, actor, team_id)


@router.get("/admin/people")
async def list_people(_: AdminActor, db: Db) -> list[UserOut]:
    return [UserOut.model_validate(user) for user in await people_service.list_users(db)]


@router.patch("/admin/people/{user_id}")
async def update_person(user_id: UUID, body: UserUpdate, actor: AdminActor, db: Db) -> UserOut:
    return UserOut.model_validate(await people_service.update_user(db, actor, user_id, body))


@router.post("/admin/people/{user_id}/password-reset")
async def create_password_reset(user_id: UUID, actor: AdminActor, db: Db) -> PasswordResetLink:
    """A link to choose a new password. The administrator passes it on; the application sends no e-mail."""
    link, expires_at = await auth_service.create_password_reset(db, actor, user_id)
    return PasswordResetLink(link=link, expires_at=expires_at)


@router.post("/admin/people/{user_id}/sign-out", status_code=status.HTTP_204_NO_CONTENT)
async def sign_out_everywhere(user_id: UUID, actor: AdminActor, db: Db) -> None:
    await people_service.sign_out_everywhere(db, actor, user_id)


@router.get("/admin/invitations")
async def list_invitations(_: AdminActor, db: Db) -> list[InvitationOut]:
    return [InvitationOut.model_validate(found) for found in await auth_service.list_invitations(db)]


@router.post("/admin/invitations", status_code=status.HTTP_201_CREATED)
async def create_invitation(body: InvitationCreate, actor: AdminActor, db: Db) -> InvitationCreated:
    invitation, link = await auth_service.create_invitation(db, actor, body)
    return InvitationCreated(**InvitationOut.model_validate(invitation).model_dump(), link=link)


@router.delete("/admin/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(invitation_id: UUID, actor: AdminActor, db: Db) -> None:
    await auth_service.revoke_invitation(db, actor, invitation_id)
