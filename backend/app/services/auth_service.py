"""Signing in, token rotation, passwords and invitations.

These run before it is known who is asking, so they are the main users of system_session().
"""

import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import Select, exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, contains_eager, selectinload

from app.core import security
from app.core.actor import Actor, Role
from app.core.config import get_settings
from app.core.db import commit, system_session
from app.core.deps import SIGN_IN_AGAIN, actor_for
from app.core.errors import Conflict, Forbidden, InvalidInput, NotFound, Unauthorized
from app.core.language import Language, say
from app.core.network import address_block
from app.core.passwords import require_good_password
from app.core.redis import SESSIONS_ENDED, check_rate_limit, clear_rate_limit, give_back_rate_limit
from app.models import Invitation, RefreshToken, Team, User
from app.schemas.accounts import InvitationAccept, InvitationCreate
from app.services import activity_service
from app.services.directory_service import require_free_name
from app.services.settings_service import get_settings_row

logger = logging.getLogger(__name__)

ROLE_LABELS = {Role.ADMIN: say("administrator"), Role.MANAGER: say("manager"), Role.SUPPORT: say("support")}


@dataclass(frozen=True, slots=True)
class Session:
    user_id: UUID
    access_token: str
    refresh_token: str
    # For a browser in which this person has not signed in before.
    device_token: str | None = None


@dataclass(frozen=True, slots=True)
class Caller:
    """Somebody who is not signed in yet."""

    ip: str
    request_id: str | None
    device_token: str | None = None

    def as_actor(self, user: User) -> Actor:
        return actor_for(user, request_id=self.request_id, ip=self.ip)


def _with_teams() -> Select[User]:
    return select(User).options(selectinload(User.teams))


def _issue(db: AsyncSession, user: User, family_id: UUID | None = None) -> Session:
    refresh_token = security.new_opaque_token()
    family_id = family_id or uuid4()
    db.add(
        RefreshToken(
            user_id=user.id,
            family_id=family_id,
            token_hash=security.hash_opaque_token(refresh_token),
            expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_token_ttl_days),
        )
    )
    return Session(user.id, security.create_access_token(user.id, family_id), refresh_token)


async def login(email: str, password: str, caller: Caller, language: Language | None = None) -> Session:
    limit = get_settings().login_attempts_per_5_minutes
    too_many = say("Too many sign-in attempts. Please wait a few minutes and try again.")
    here = address_block(caller.ip)
    per_account, per_address = f"login:{here}:{email}", f"login-ip:{here}"
    await check_rate_limit(per_account, limit=limit, window_seconds=300, message=too_many)
    await check_rate_limit(per_address, limit=limit * 5, window_seconds=300, message=too_many)
    # Whoever guesses from many addresses still shares one counter per account. A browser in which this person has
    # signed in before has a counter of its own, so that nobody can lock a colleague out by guessing.
    device = security.known_device(caller.device_token, email)
    from_anywhere = f"login-account:{email}:{device or 'strangers'}"
    await check_rate_limit(
        from_anywhere,
        limit=limit * 10,
        window_seconds=3600,
        message=say(
            "Too many sign-in attempts for this account. Try again in an hour, or in a browser you used before."
        ),
    )

    async with system_session("login") as db:
        user = await db.scalar(_with_teams().where(User.email == email))
        if user is None:
            # Not logged: people type their password into the wrong field.
            await security.burn_password_check(password)
            raise Unauthorized(say("Wrong email or password."), code="wrong_credentials")
        if not await security.verify_password(password, user.password_hash):
            activity_service.audit(db, caller.as_actor(user), "auth.failed", say("Failed to sign in: wrong password"))
            await commit(db)
            raise Unauthorized(say("Wrong email or password."), code="wrong_credentials")
        # Only said after the password was right, so it does not leak who has an account.
        if not user.is_active:
            raise Forbidden(say("This account is deactivated. Please contact your administrator."), code="deactivated")

        fresh_hash = None
        if security.password_needs_rehash(user.password_hash):
            fresh_hash = await security.hash_password(password)
        # All this took a moment. Whoever chose a new password or closed the account meanwhile wanted everybody out.
        now = (await db.execute(_locked(user.id, User.password_hash, User.is_active))).one()
        if now.password_hash != user.password_hash or not now.is_active:
            raise Unauthorized(say("Wrong email or password."), code="wrong_credentials")
        user.password_hash = fresh_hash or user.password_hash
        user.last_login_at = datetime.now(UTC)
        if language:
            user.preferences = {**user.preferences, "language": language}
        session = _issue(db, user)
        activity_service.audit(db, caller.as_actor(user), "auth.signed_in", say("Signed in"))
        await commit(db)
    await clear_rate_limit(per_account)
    # A whole office shares one address, and starting work on Monday morning is not an attack.
    await give_back_rate_limit(per_address)
    await give_back_rate_limit(from_anywhere)
    return session if device else replace(session, device_token=security.create_device_token(email))


def _locked(user_id: UUID, *columns: InstrumentedAttribute[Any]) -> Select[Any]:
    """Whatever begins or ends sessions first takes the row of the person. Otherwise a new session could
    slip through while all sessions are being ended."""
    return select(*columns).where(User.id == user_id).with_for_update(key_share=True)


async def _lock_owner(db: AsyncSession, token_hash: str) -> None:
    owner = await db.scalar(select(RefreshToken.user_id).where(RefreshToken.token_hash == token_hash))
    if owner:
        await db.execute(_locked(owner, User.id))


async def refresh(token: str, caller: Caller) -> Session:
    """Exchange a refresh token for a new pair. Each token works once."""
    token_hash = security.hash_opaque_token(token)
    async with system_session("refresh token") as db:
        await _lock_owner(db, token_hash)
        now = datetime.now(UTC)
        current = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
        if current is None or current.revoked_at or current.expires_at <= now:
            raise Unauthorized(SIGN_IN_AGAIN, code="session_ended")

        user = await db.scalar(_with_teams().where(User.id == current.user_id))
        if user is None or not user.is_active:
            await _end_session(db, current)
            await commit(db)
            raise Unauthorized(SIGN_IN_AGAIN, code="session_ended")

        if current.rotated_at is None:
            current.rotated_at = now
        elif now - current.rotated_at > timedelta(seconds=get_settings().refresh_reuse_grace_seconds):
            # Someone holds a copy. We cannot tell who is who, so both lose access.
            await _end_session(db, current)
            activity_service.audit(
                db,
                caller.as_actor(user),
                "auth.token_reuse_detected",
                say("A used session token was presented again; the session was ended"),
            )
            await commit(db)
            logger.warning("refresh token reuse detected", extra={"user_id": str(user.id)})
            raise Unauthorized(SIGN_IN_AGAIN, code="session_ended")

        session = _issue(db, user, current.family_id)
        await commit(db)
    return session


async def logout(token: str, caller: Caller) -> None:
    token_hash = security.hash_opaque_token(token)
    async with system_session("logout") as db:
        await _lock_owner(db, token_hash)
        current = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
        if current is None or current.revoked_at:
            return
        await _end_session(db, current)
        user = await db.scalar(_with_teams().where(User.id == current.user_id))
        if user:
            activity_service.audit(db, caller.as_actor(user), "auth.signed_out", say("Signed out"))
        await commit(db)


async def _end_session(db: AsyncSession, token: RefreshToken) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=func.now())
    )
    # Open connections look whether they were meant. The person's other browsers stay signed in.
    activity_service.tell_person(db, token.user_id, SESSIONS_ENDED)


async def revoke_all_sessions(db: AsyncSession, user_id: UUID, *, keep_token: str | None = None) -> None:
    """End every session of a person, optionally except the one they are using now. The caller has locked them."""
    statement = update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
    if keep_token:
        family_id = await db.scalar(
            select(RefreshToken.family_id).where(RefreshToken.token_hash == security.hash_opaque_token(keep_token))
        )
        if family_id:
            statement = statement.where(RefreshToken.family_id != family_id)
    await db.execute(statement.values(revoked_at=func.now()))
    activity_service.tell_person(db, user_id, SESSIONS_ENDED)


async def change_password(actor: Actor, current: str, new: str, *, refresh_token: str | None) -> None:
    # A computer that was left unlocked is no place to guess the password at leisure.
    await check_rate_limit(
        f"password:{actor.user_id}",
        limit=get_settings().login_attempts_per_5_minutes,
        window_seconds=300,
        message=say("Too many attempts. Please wait a few minutes and try again."),
    )
    async with system_session("password change") as db:
        user = await db.get_one(User, actor.user_id, with_for_update={"key_share": True})
        if not await security.verify_password(current, user.password_hash):
            raise InvalidInput(say("Your current password is not correct."), code="wrong_password")
        if new == current:
            raise InvalidInput(say("The new password must be different from the current one."))
        await _require_good_password(db, new, user.full_name, user.email)
        user.password_hash = await security.hash_password(new)
        await revoke_all_sessions(db, user.id, keep_token=refresh_token)
        activity_service.audit(db, actor, "auth.password_changed", say("Changed their password"))
        await commit(db)


async def _require_good_password(db: AsyncSession, password: str, *about_the_person: str) -> None:
    company = await get_settings_row(db)
    require_good_password(password, company.company_name, *about_the_person)


async def _is_administrator(db: AsyncSession, user_id: UUID | None) -> bool:
    """A link is worth what its maker may do now. Administrators who have left do not keep a way in."""
    found = exists().where(User.id == user_id, User.role == Role.ADMIN, User.is_active)
    return bool(await db.scalar(select(found)))


# --- New password by link ----------------------------------------------------


async def create_password_reset(db: AsyncSession, actor: Actor, user_id: UUID) -> tuple[str, datetime]:
    """A link with which someone who cannot sign in chooses a new password. The administrator passes it on."""
    user = await db.get(User, user_id)
    if user is None:
        raise NotFound(say("This person does not exist."))
    if user.id == actor.user_id:
        # Would replace a password without knowing it, for example on a computer that was left unlocked.
        raise InvalidInput(say("Change your own password in the settings."))
    if not user.is_active:
        raise InvalidInput(say("This account is deactivated. Reactivate it first."))
    assert actor.user_id is not None
    token = security.create_password_reset_token(user.id, user.password_hash, actor.user_id)
    expires_at = datetime.now(UTC) + timedelta(hours=get_settings().password_reset_ttl_hours)
    activity_service.audit(
        db,
        actor,
        "user.password_reset",
        say("Created a link for {name} to choose a new password", name=user.full_name),
        entity=("user", user.id, user.full_name),
    )
    await commit(db)
    return f"{get_settings().public_url.rstrip('/')}/reset/{token}", expires_at


async def find_password_reset(db: AsyncSession, token: str) -> User:
    claims = security.read_signed_token("password-reset", token)
    user = None
    if claims and await _is_administrator(db, UUID(claims["by"])):
        user = await db.scalar(
            _with_teams().where(User.id == UUID(claims["sub"])).with_for_update(of=User, key_share=True)
        )
    if claims is None or user is None or not security.is_reset_of(claims, user.password_hash) or not user.is_active:
        raise NotFound(
            say("This link is no longer valid. Ask your administrator for a new one."),
            code="reset_invalid",
        )
    return user


async def reset_password(token: str, password: str, caller: Caller) -> None:
    """Everyone who was signed in to the account is signed out, and nobody is signed in by the link alone."""
    async with system_session("password reset") as db:
        user = await find_password_reset(db, token)
        await _require_good_password(db, password, user.full_name, user.email)
        user.password_hash = await security.hash_password(password)
        await revoke_all_sessions(db, user.id)
        activity_service.audit(
            db, caller.as_actor(user), "auth.password_changed", say("Chose a new password with a link")
        )
        await commit(db)


# --- Invitations -------------------------------------------------------------


async def create_invitation(db: AsyncSession, actor: Actor, data: InvitationCreate) -> tuple[Invitation, str]:
    if await db.scalar(select(User.id).where(User.email == data.email)):
        raise Conflict(say("Someone with this email already has an account."), code="email_taken")
    if data.role is not Role.ADMIN and not data.all_teams and not data.team_ids:
        raise InvalidInput(say("Choose at least one team, or access to all teams."), code="no_team")
    known = set(await db.scalars(select(Team.id).where(Team.id.in_(data.team_ids))))
    if known != set(data.team_ids):
        raise InvalidInput(say("One of these teams does not exist anymore."))

    # A new invitation replaces an older open one, so only one link works.
    await db.execute(
        update(Invitation)
        .where(
            Invitation.email == data.email,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
        .values(revoked_at=func.now())
    )
    token = security.new_opaque_token()
    invitation = Invitation(
        email=data.email,
        role=data.role,
        all_teams=data.all_teams,
        team_ids=[str(team_id) for team_id in data.team_ids],
        token_hash=security.hash_opaque_token(token),
        invited_by_id=actor.user_id,
        expires_at=datetime.now(UTC) + timedelta(days=get_settings().invitation_ttl_days),
    )
    db.add(invitation)
    await db.flush()
    await db.refresh(invitation, ["invited_by"])
    activity_service.audit(
        db,
        actor,
        "user.invited",
        say("Invited {email} ({role})", email=data.email, role=ROLE_LABELS[data.role]),
        entity=("invitation", invitation.id, data.email),
    )
    await commit(db)
    return invitation, f"{get_settings().public_url.rstrip('/')}/invite/{token}"


async def list_invitations(db: AsyncSession) -> list[Invitation]:
    """The ones that somebody can still accept."""
    rows = await db.scalars(
        select(Invitation)
        .join(Invitation.invited_by)
        .options(contains_eager(Invitation.invited_by))
        .where(
            User.role == Role.ADMIN,
            User.is_active,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > func.now(),
        )
        .order_by(Invitation.created_at.desc())
    )
    return list(rows)


async def revoke_invitation(db: AsyncSession, actor: Actor, invitation_id: UUID) -> None:
    invitation = await db.get(Invitation, invitation_id, with_for_update=True)
    if invitation is None:
        raise NotFound(say("This invitation does not exist."))
    if invitation.accepted_at:
        raise Conflict(say("This invitation was accepted already."), code="accepted")
    invitation.revoked_at = invitation.revoked_at or datetime.now(UTC)
    activity_service.audit(
        db,
        actor,
        "user.invitation_revoked",
        say("Withdrew the invitation for {email}", email=invitation.email),
        entity=("invitation", invitation.id, invitation.email),
    )
    await commit(db)


async def find_invitation(db: AsyncSession, token: str) -> Invitation:
    invitation = await db.scalar(
        select(Invitation).where(Invitation.token_hash == security.hash_opaque_token(token)).with_for_update()
    )
    if (
        invitation is None
        or invitation.accepted_at
        or invitation.revoked_at
        or invitation.expires_at <= datetime.now(UTC)
        or not await _is_administrator(db, invitation.invited_by_id)
    ):
        raise NotFound(
            say("This invitation is no longer valid. Ask your administrator for a new one."),
            code="invitation_invalid",
        )
    return invitation


async def accept_invitation(token: str, data: InvitationAccept, caller: Caller) -> Session:
    async with system_session("accept invitation") as db:
        invitation = await find_invitation(db, token)
        await require_free_name(db, data.full_name)
        await _require_good_password(db, data.password, data.full_name, invitation.email)
        teams = list(await db.scalars(select(Team).where(Team.id.in_([UUID(id_) for id_ in invitation.team_ids]))))
        user = User(
            email=invitation.email,
            full_name=data.full_name,
            job_title=data.job_title,
            timezone=data.timezone,
            preferences={"language": data.language} if data.language else {},
            password_hash=await security.hash_password(data.password),
            role=invitation.role,
            all_teams=invitation.all_teams,
            teams=teams,
            last_login_at=datetime.now(UTC),
        )
        db.add(user)
        try:
            await db.flush()
        except IntegrityError as exc:
            raise Conflict(say("Someone with this email already has an account."), code="email_taken") from exc
        invitation.accepted_at = datetime.now(UTC)
        session = _issue(db, user)
        activity_service.audit(
            db,
            caller.as_actor(user),
            "user.joined",
            say("{name} accepted the invitation", name=user.full_name),
            entity=("user", user.id, user.full_name),
        )
        await commit(db)
    return replace(session, device_token=security.create_device_token(user.email))
