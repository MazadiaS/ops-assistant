"""Finding colleagues."""

import unicodedata
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.actor import Actor
from app.core.errors import Conflict, InvalidInput
from app.core.language import say
from app.models import Team, User
from app.services.access import like


async def list_colleagues(
    db: AsyncSession, *, search: str = "", team_id: UUID | None = None, limit: int = 100
) -> list[User]:
    statement = select(User).options(selectinload(User.teams)).where(User.is_active)
    if search:
        term = like(search)
        statement = statement.where(or_(User.full_name.ilike(term), User.job_title.ilike(term), User.email.ilike(term)))
    if team_id:
        statement = statement.where(User.teams.any(Team.id == team_id))
    return list(await db.scalars(statement.order_by(User.full_name).limit(limit)))


async def require_free_name(db: AsyncSession, name: str, *, except_for: UUID | None = None) -> None:
    """People and the assistant tell colleagues apart by their names. Nobody may look like somebody else."""
    wanted = _bare(name)
    others = await db.execute(select(User.id, User.full_name).where(User.is_active))
    if any(_bare(taken) == wanted for user_id, taken in others if user_id != except_for):
        raise Conflict(
            say(
                "There is already somebody called {name}. "
                "Add something that tells you apart, such as a middle initial.",
                name=name,
            ),
            code="name_taken",
        )


def _bare(name: str) -> str:
    """Without what the eye passes over: capitals, accents, spaces and signs."""
    return "".join(sign for sign in unicodedata.normalize("NFKD", name.casefold()) if sign.isalnum())


async def find_people(db: AsyncSession, actor: Actor, name: str, *, limit: int = 5) -> list[User]:
    """Who somebody means: "me", a full name, a first name, or something that sounds like it."""
    name = " ".join(name.split())
    base = select(User).options(selectinload(User.teams)).where(User.is_active)
    if name.casefold() in ("me", "myself", "i"):
        return list(await db.scalars(base.where(User.id == actor.user_id)))
    if not name:
        return []
    in_full = or_(func.lower(User.full_name) == name.lower(), User.email == name.lower())
    in_part = User.full_name.ilike(like(name))
    # A single word may be all there is to one name and a part of another, so it always looks at both.
    for condition in (in_full, in_part) if " " in name or "@" in name else (or_(in_full, in_part),):
        if found := (await db.scalars(base.where(condition).order_by(User.full_name).limit(limit))).all():
            return list(found)
    closeness = func.greatest(func.similarity(User.full_name, name), func.word_similarity(name, User.full_name))
    rows = (
        await db.execute(base.add_columns(closeness).where(closeness >= 0.4).order_by(closeness.desc()).limit(limit))
    ).all()
    # A clear winner is not a question.
    return [user for user, score in rows if score >= rows[0][1] - 0.15]


async def resolve_person(db: AsyncSession, actor: Actor, reference: str) -> User:
    """Exactly one, by id or name, or an error that says who it could be."""
    try:
        user = await db.scalar(
            select(User).options(selectinload(User.teams)).where(User.id == UUID(reference), User.is_active)
        )
        found = [user] if user else []
    except ValueError:
        found = await find_people(db, actor, reference)
    if len(found) == 1:
        return found[0]
    if not found:
        raise InvalidInput(
            say("There is no colleague called “{reference}”.", reference=reference), code="person_unknown"
        )
    names = "; ".join(f"{user.full_name} ({', '.join(filter(None, (user.job_title, user.email)))})" for user in found)
    raise InvalidInput(
        say("“{reference}” could be: {names}. Which one?", reference=reference, names=names), code="person_ambiguous"
    )


async def get_team(db: AsyncSession, team_id: UUID) -> Team:
    return await db.get_one(Team, team_id)


async def resolve_team(db: AsyncSession, name: str) -> Team:
    teams = list(await db.scalars(select(Team).order_by(Team.name)))
    # "the network team" is called "Network".
    wanted = name.strip().casefold().removeprefix("the ").removesuffix(" team")
    exact = [team for team in teams if team.name.casefold() in (wanted, name.strip().casefold())]
    found = exact or [team for team in teams if wanted and wanted in team.name.casefold()]
    if len(found) == 1:
        return found[0]
    names = [team.name for team in teams]
    raise InvalidInput(
        say("There is no team called “{name}”. The teams are: {names}.", name=name, names=names), code="team_unknown"
    )
