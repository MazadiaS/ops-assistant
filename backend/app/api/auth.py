from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from sqlalchemy import select

from app.core.actor import Actor
from app.core.config import get_settings
from app.core.db import system_session, user_session
from app.core.deps import CurrentActor, CurrentUser, Db, client_ip
from app.core.errors import Unauthorized
from app.core.language import say
from app.core.security import DEVICE_TTL_SECONDS
from app.models import Team, User
from app.schemas.accounts import (
    InvitationAccept,
    InvitationPreview,
    LoginIn,
    MeOut,
    PasswordChange,
    PasswordReset,
    PasswordResetPreview,
    Preferences,
    ProfileUpdate,
    TokenOut,
    UserOut,
)
from app.schemas.common import TeamRef
from app.services import auth_service, people_service, settings_service

router = APIRouter(prefix="/auth", tags=["Signing in"])

# The refresh token lives in a cookie that JavaScript cannot read and that the
# browser only sends to these routes. The access token is returned in the body
# and kept in memory by the frontend.
REFRESH_COOKIE = "ops_refresh"
_COOKIE_PATH = "/api/v1/auth"
# Carries no secret. It lets the frontend send signed-out visitors straight to
# the sign-in page without a flash of the application.
SESSION_HINT_COOKIE = "ops_session"
# Stays after signing out. It opens nothing, see auth_service.login().
DEVICE_COOKIE = "ops_device"

RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE)]


def _caller(request: Request) -> auth_service.Caller:
    return auth_service.Caller(
        ip=client_ip(request),
        request_id=request.state.request_id,
        device_token=request.cookies.get(DEVICE_COOKIE),
    )


Caller = Annotated[auth_service.Caller, Depends(_caller)]


def _start_session(response: Response, session: auth_service.Session) -> TokenOut:
    settings = get_settings()
    max_age = settings.refresh_token_ttl_days * 24 * 3600
    response.set_cookie(
        REFRESH_COOKIE,
        session.refresh_token,
        max_age=max_age,
        path=_COOKIE_PATH,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )
    response.set_cookie(
        SESSION_HINT_COOKIE,
        "1",
        max_age=max_age,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    if session.device_token:
        response.set_cookie(
            DEVICE_COOKIE,
            session.device_token,
            max_age=DEVICE_TTL_SECONDS,
            path=_COOKIE_PATH,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="strict",
        )
    return TokenOut(
        access_token=session.access_token,
        expires_in=settings.access_token_ttl_seconds,
        user_id=session.user_id,
    )


@router.post("/login")
async def login(body: LoginIn, caller: Caller, response: Response) -> TokenOut:
    return _start_session(response, await auth_service.login(body.email, body.password, caller, body.language))


@router.post("/refresh")
async def refresh(caller: Caller, response: Response, refresh_token: RefreshCookie = None) -> TokenOut:
    if not refresh_token:
        raise Unauthorized(say("Please sign in."), code="session_ended")
    return _start_session(response, await auth_service.refresh(refresh_token, caller))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(caller: Caller, response: Response, refresh_token: RefreshCookie = None) -> None:
    if refresh_token:
        await auth_service.logout(refresh_token, caller)
    response.delete_cookie(REFRESH_COOKIE, path=_COOKIE_PATH)
    response.delete_cookie(SESSION_HINT_COOKIE, path="/")


async def _me(user: User, actor: Actor) -> MeOut:
    async with user_session(actor) as db:
        teams = user.teams
        if actor.all_teams:
            teams = list(await db.scalars(select(Team).order_by(Team.name)))
        company = await settings_service.get_settings_row(db)
    return MeOut(
        user=UserOut.model_validate(user),
        preferences=Preferences.model_validate(user.preferences),
        teams=[TeamRef.model_validate(team) for team in teams],
        company_name=company.company_name,
    )


@router.get("/me")
async def me(user: CurrentUser, actor: CurrentActor) -> MeOut:
    return await _me(user, actor)


@router.patch("/me")
async def update_me(body: ProfileUpdate, actor: CurrentActor, db: Db) -> MeOut:
    return await _me(await people_service.update_profile(db, actor, body), actor)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(body: PasswordChange, actor: CurrentActor, refresh_token: RefreshCookie = None) -> None:
    await auth_service.change_password(actor, body.current_password, body.new_password, refresh_token=refresh_token)


@router.get("/password-resets/{token}")
async def preview_password_reset(token: str) -> PasswordResetPreview:
    async with system_session("password reset preview") as db:
        user = await auth_service.find_password_reset(db, token)
        return PasswordResetPreview(email=user.email)


@router.post("/password-resets/{token}", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(token: str, body: PasswordReset, caller: Caller) -> None:
    await auth_service.reset_password(token, body.password, caller)


@router.get("/invitations/{token}")
async def preview_invitation(token: str) -> InvitationPreview:
    async with system_session("invitation preview") as db:
        invitation = await auth_service.find_invitation(db, token)
        company = await settings_service.get_settings_row(db)
        return InvitationPreview(
            company_name=company.company_name,
            email=invitation.email,
            role=invitation.role,
            expires_at=invitation.expires_at,
        )


@router.post("/invitations/{token}/accept", status_code=status.HTTP_201_CREATED)
async def accept_invitation(token: str, body: InvitationAccept, caller: Caller, response: Response) -> TokenOut:
    return _start_session(response, await auth_service.accept_invitation(token, body, caller))
