"""People and teams, for the admin area."""

from collections.abc import Callable
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.actor import Actor, Role
from app.core.db import commit
from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.language import Sentence, say
from app.core.redis import SESSIONS_ENDED
from app.core.timezones import require_known_timezone
from app.models import Client, KnowledgeDocument, Task, Team, User, Workflow, team_members
from app.schemas.accounts import ProfileUpdate, TeamDetail, TeamInput, UserUpdate
from app.services import activity_service
from app.services.auth_service import ROLE_LABELS, revoke_all_sessions
from app.services.directory_service import require_free_name


async def list_users(db: AsyncSession, *, include_inactive: bool = True) -> list[User]:
    statement = select(User).options(selectinload(User.teams)).order_by(User.full_name)
    if not include_inactive:
        statement = statement.where(User.is_active)
    return list(await db.scalars(statement))


async def update_profile(db: AsyncSession, actor: Actor, data: ProfileUpdate) -> User:
    """What people decide about themselves."""
    changes = data.model_dump(exclude_none=True)
    # Locked, because two switches pressed quickly are two requests at the same time.
    user = await db.scalar(
        select(User)
        .options(selectinload(User.teams))
        .where(User.id == actor.user_id)
        .with_for_update(of=User, key_share=True)
    )
    assert user is not None
    if "timezone" in changes:
        await require_known_timezone(db, changes["timezone"])
    if (name := changes.get("full_name", user.full_name)) != user.full_name:
        await require_free_name(db, name, except_for=user.id)
        # Colleagues and the assistant know people by their names, so it has to be possible to look up who was who.
        summary = say("Changed their name from {former} to {name}", former=user.full_name, name=name)
        activity_service.audit(db, actor, "user.renamed", summary, entity=("user", user.id, name))
    for field in ("full_name", "job_title", "timezone"):
        if field in changes:
            setattr(user, field, changes.pop(field))
    if changes:
        user.preferences = {**user.preferences, **changes}
    await commit(db)
    return user


async def update_user(db: AsyncSession, actor: Actor, user_id: UUID, data: UserUpdate) -> User:
    # In one fixed order, so that two administrators who demote each other end up with one of them left.
    admins = set(
        await db.scalars(
            select(User.id)
            .where(User.role == Role.ADMIN, User.is_active)
            .order_by(User.id)
            .with_for_update(key_share=True)
        )
    )
    user = await db.scalar(
        select(User)
        .options(selectinload(User.teams))
        .where(User.id == user_id)
        .with_for_update(of=User, key_share=True)
        .execution_options(populate_existing=True)
    )
    if user is None:
        raise NotFound(say("This person does not exist."))

    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    team_ids = changes.pop("team_ids", None)
    if user.id == actor.user_id and (changes.get("role", user.role) != user.role or changes.get("is_active") is False):
        raise InvalidInput(say("You cannot take away your own access. Another administrator can."), code="own_account")
    loses_admin = changes.get("role", Role.ADMIN) != Role.ADMIN or changes.get("is_active") is False
    if admins == {user.id} and loses_admin:
        raise InvalidInput(say("There has to be at least one active administrator."), code="last_admin")

    if (name := changes.get("full_name", user.full_name)) != user.full_name:
        await require_free_name(db, name, except_for=user.id)

    before = {field: getattr(user, field) for field in changes}
    for field, value in changes.items():
        setattr(user, field, value)
    changed = [_describe(field, value) for field, value in changes.items() if before[field] != value]
    if team_ids is not None and set(team_ids) != {team.id for team in user.teams}:
        teams = list(await db.scalars(select(Team).where(Team.id.in_(team_ids)).order_by(Team.name)))
        if len(teams) != len(set(team_ids)):
            raise InvalidInput(say("One of these teams does not exist anymore."))
        user.teams = teams
        names = [team.name for team in teams]
        changed.append(say("teams: {names}", names=names) if names else say("no team"))
    if not changed:
        return user

    if changes.get("is_active") is False:
        await revoke_all_sessions(db, user.id)
    else:
        # Live connections keep the rights they were opened with, so they have to be opened again.
        activity_service.tell_person(db, user.id, SESSIONS_ENDED)
    activity_service.audit(
        db,
        actor,
        "user.updated",
        say("Changed {name}: {fields:;}", name=user.full_name, fields=changed),
        entity=("user", user.id, user.full_name),
    )
    await commit(db)
    return user


async def sign_out_everywhere(db: AsyncSession, actor: Actor, user_id: UUID) -> None:
    """For a lost laptop, for example. The password stays as it is."""
    user = await db.get(User, user_id, with_for_update={"key_share": True})
    if user is None:
        raise NotFound(say("This person does not exist."))
    await revoke_all_sessions(db, user.id)
    entity = ("user", user.id, user.full_name)
    activity_service.audit(
        db, actor, "user.signed_out", say("Signed {name} out everywhere", name=user.full_name), entity=entity
    )
    await commit(db)


def _describe(field: str, value: object) -> Sentence:
    match field, value:
        case "is_active", bool():
            return say("reactivated") if value else say("deactivated")
        case "all_teams", bool():
            return say("sees all teams") if value else say("sees only their own teams")
        case "role", Role():
            return say("role: {role}", role=ROLE_LABELS[value])
        case "job_title", _:
            return say("job title: {title}", title=value)
        case _:
            return say("name: {name}", name=value)


# --- Teams -------------------------------------------------------------------


async def list_teams(db: AsyncSession) -> list[TeamDetail]:
    members = (
        select(func.count())
        .select_from(team_members.join(User, User.id == team_members.c.user_id))
        .where(team_members.c.team_id == Team.id, User.is_active)
        .scalar_subquery()
    )
    clients = select(func.count()).select_from(Client).where(Client.team_id == Team.id).scalar_subquery()
    rows = await db.execute(select(Team, members, clients).order_by(Team.name))
    return [
        TeamDetail(
            id=team.id, name=team.name, description=team.description, member_count=people, client_count=companies
        )
        for team, people, companies in rows
    ]


async def save_team(db: AsyncSession, actor: Actor, data: TeamInput, team_id: UUID | None = None) -> Team:
    team = await db.get(Team, team_id, with_for_update={"key_share": True}) if team_id else Team()
    if team is None:
        raise NotFound(say("This team does not exist."))
    team.name, team.description = data.name, data.description
    db.add(team)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise Conflict(say("There is already a team with this name."), code="name_taken") from exc
    entity = ("team", team.id, team.name)
    if team_id:
        activity_service.audit(db, actor, "team.updated", say("Changed the team {name}", name=team.name), entity=entity)
    else:
        activity_service.audit(db, actor, "team.created", say("Created the team {name}", name=team.name), entity=entity)
    activity_service.tell_team(db, None, "teams.changed")
    await commit(db)
    return team


_BELONGINGS: tuple[tuple[Any, Callable[[int], Sentence]], ...] = (
    (Client.team_id, lambda count: say("{count} client | {count} clients", count=count)),
    (Task.team_id, lambda count: say("{count} task | {count} tasks", count=count)),
    (KnowledgeDocument.team_id, lambda count: say("{count} document | {count} documents", count=count)),
    (Workflow.team_id, lambda count: say("{count} workflow | {count} workflows", count=count)),
)


async def delete_team(db: AsyncSession, actor: Actor, team_id: UUID) -> None:
    team = await db.get(Team, team_id, with_for_update=True)
    if team is None:
        raise NotFound(say("This team does not exist."))
    for team_column, what in _BELONGINGS:
        count = await db.scalar(select(func.count()).where(team_column == team_id))
        if count:
            raise Conflict(
                say("This team still has {what}. Choose another team there first.", what=what(count)),
                code="team_in_use",
            )
    activity_service.audit(
        db, actor, "team.deleted", say("Deleted the team {name}", name=team.name), entity=("team", team.id, team.name)
    )
    activity_service.tell_team(db, None, "teams.changed")
    await db.delete(team)
    await commit(db)
