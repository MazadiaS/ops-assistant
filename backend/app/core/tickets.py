"""One-time tickets for WebSockets.

Browsers cannot send an Authorization header with a WebSocket, and an access token in the
address would end up in the logs of every proxy on the way.
"""

import json
import secrets
from typing import Literal, NamedTuple
from uuid import UUID

from app.core.deps import Claims, load_user
from app.core.errors import Unauthorized
from app.core.language import Language, reader, say
from app.core.redis import check_rate_limit, get_redis
from app.models import User

Purpose = Literal["live", "voice"]
_SECONDS = 30


class Visitor(NamedTuple):
    user: User
    # For checking again later whether they are still signed in.
    claims: Claims
    # A WebSocket of a browser has no header for it.
    language: Language


async def issue(purpose: Purpose, claims: Claims) -> str:
    await check_rate_limit(
        f"ticket:{claims.user_id}",
        limit=120,
        window_seconds=60,
        message=say("Too many connections. Please wait a minute."),
    )
    ticket = secrets.token_urlsafe(24)
    stored = {"user_id": str(claims.user_id), "session_id": str(claims.session_id), "language": reader.get()}
    await get_redis().set(f"ticket:{purpose}:{ticket}", json.dumps(stored), ex=_SECONDS)
    return ticket


async def redeem(purpose: Purpose, ticket: str) -> Visitor | None:
    """The person, if the ticket is good and they are still signed in. It works once."""
    value = await get_redis().getdel(f"ticket:{purpose}:{ticket}")
    if not value:
        return None
    stored = json.loads(value)
    claims = Claims(UUID(stored["user_id"]), UUID(stored["session_id"]))
    try:
        return Visitor(await load_user(*claims), claims, stored["language"])
    except Unauthorized:
        return None
