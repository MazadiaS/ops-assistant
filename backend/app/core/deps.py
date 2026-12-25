"""The checks every request passes: a valid token, an active account, a sufficient role."""

from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Annotated, NamedTuple
from uuid import UUID

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.requests import HTTPConnection

from app.core.actor import Actor, Role, Via
from app.core.config import get_settings
from app.core.db import system_session, user_session
from app.core.errors import Forbidden, Unauthorized
from app.core.language import Sentence, say
from app.core.logging import bind_log_context
from app.core.security import read_signed_token
from app.models import RefreshToken, User
from app.schemas.common import MAX_OFFSET

SIGN_IN_AGAIN = say("Your session has ended. Please sign in again.")
_CHALLENGE = {"WWW-Authenticate": "Bearer"}

_bearer = HTTPBearer(auto_error=False, description="Access token from /auth/login")


def client_ip(request: HTTPConnection) -> str:
    """The caller's address, trusting only as many proxies as are really there."""
    hops = get_settings().trusted_proxy_hops
    forwarded = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",") if part.strip()]
    if hops and len(forwarded) >= hops:
        return forwarded[-hops]
    return request.client.host if request.client else "unknown"


async def load_user(user_id: UUID, session_id: UUID) -> User:
    """The person and the session are looked up on every request, so deactivating somebody, another role
    or a new password takes effect at once, and not only when the token expires."""
    session_lives = exists().where(RefreshToken.family_id == session_id, RefreshToken.revoked_at.is_(None))
    async with system_session("who is asking") as db:
        found = await db.execute(
            select(User, session_lives).options(selectinload(User.teams)).where(User.id == user_id)
        )
        user, signed_in = found.one_or_none() or (None, False)
    if user is None or not user.is_active:
        raise Unauthorized(say("This account is no longer active."), headers=_CHALLENGE)
    if not signed_in:
        raise Unauthorized(SIGN_IN_AGAIN, code="session_ended", headers=_CHALLENGE)
    bind_log_context(user_id=user.id)
    return user


def actor_for(
    user: User,
    *,
    via: Via = Via.APP,
    request_id: str | None = None,
    ip: str | None = None,
    session_id: UUID | None = None,
) -> Actor:
    return Actor(
        user_id=user.id,
        name=user.full_name,
        role=user.role,
        team_ids=tuple(sorted(team.id for team in user.teams)),
        all_teams=user.all_teams or user.role is Role.ADMIN,
        timezone=user.timezone,
        via=via,
        request_id=request_id,
        ip=ip,
        session_id=session_id,
    )


class Claims(NamedTuple):
    user_id: UUID
    session_id: UUID


async def get_claims(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> Claims:
    claims = read_signed_token("access", credentials.credentials) if credentials else None
    if claims is None or not {"sub", "sid"} <= claims.keys():
        raise Unauthorized(say("Please sign in."), headers=_CHALLENGE)
    return Claims(UUID(claims["sub"]), UUID(claims["sid"]))


CurrentClaims = Annotated[Claims, Depends(get_claims)]


async def get_current_user(claims: CurrentClaims) -> User:
    return await load_user(claims.user_id, claims.session_id)


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_actor(request: Request, claims: CurrentClaims, user: CurrentUser) -> Actor:
    return actor_for(
        user,
        request_id=getattr(request.state, "request_id", None),
        ip=client_ip(request),
        session_id=claims.session_id,
    )


CurrentActor = Annotated[Actor, Depends(get_actor)]


async def identify(request: Request) -> Actor:
    """The same as CurrentActor, for code that has to know it before FastAPI reads the request."""
    claims = await get_claims(await _bearer(request))
    return await get_actor(request, claims, await get_current_user(claims))


def _require(role: Role, message: Sentence) -> Callable[[Actor], Awaitable[Actor]]:
    async def check(actor: CurrentActor) -> Actor:
        if not actor.at_least(role):
            raise Forbidden(message)
        return actor

    return check


require_manager = _require(Role.MANAGER, say("Only managers and administrators can do this."))
ManagerActor = Annotated[Actor, Depends(require_manager)]
AdminActor = Annotated[Actor, Depends(_require(Role.ADMIN, say("Only administrators can do this.")))]


async def _user_db(actor: CurrentActor) -> AsyncIterator[AsyncSession]:
    async with user_session(actor) as db:
        yield db


# scope="function" closes the session before the response is sent, so a slow
# download or a long stream never holds a database connection.
Db = Annotated[AsyncSession, Depends(_user_db, scope="function")]

Offset = Annotated[int, Query(ge=0, le=MAX_OFFSET)]
Limit = Annotated[int, Query(ge=1, le=100)]
