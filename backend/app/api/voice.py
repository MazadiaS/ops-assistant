"""Speaking with the assistant, over a WebSocket. The messages are described in app/schemas/voice.py."""

import asyncio
import logging
from contextlib import suppress

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.api.live import Ticket
from app.core import tickets
from app.core.deps import CurrentClaims, CurrentUser
from app.core.errors import AppError, Conflict, unexpected
from app.core.language import reader, say, told
from app.core.redis import exclusive
from app.schemas.voice import CLIENT_MESSAGE, Start, VoiceProtocol
from app.services.voice_service import VoiceSession

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/voice", tags=["Voice"])
# OpenAPI has no words for WebSockets. Listed as a webhook, the messages are at least part of the description,
# and the types of the frontend are generated from it.
messages = APIRouter()


@messages.post("voice-messages", response_model=VoiceProtocol)
def voice_messages() -> None:
    """The messages of `GET /api/v1/voice/ws`, in both directions."""


_SECONDS_TO_SAY_HELLO = 10
_NOT_SIGNED_IN, _NO_HELLO, _BUSY, _GOODBYE = 4401, 4400, 4409, 1000


@router.post("/ticket")
async def create_ticket(claims: CurrentClaims, _: CurrentUser) -> Ticket:
    """A ticket for `GET /voice/ws?ticket=…`. It works once, and only for some seconds."""
    return Ticket(ticket=await tickets.issue("voice", claims))


@router.websocket("/ws")
async def talk(websocket: WebSocket, ticket: str = "") -> None:
    visitor = await tickets.redeem("voice", ticket)
    if visitor is None:
        await websocket.close(code=_NOT_SIGNED_IN)
        return
    reader.set(visitor.language)
    await websocket.accept()
    code = _GOODBYE
    try:
        code = await _talk(websocket, visitor)
    except WebSocketDisconnect:
        return
    except AppError as exc:
        code = _BUSY if isinstance(exc, Conflict) else _GOODBYE
        await _say(websocket, code=exc.code, message=told(exc.message), retryable=exc.retryable)
    except Exception:
        logger.exception("voice session failed")
        await _say(websocket, code="internal_error", message=told(unexpected()), retryable=True)
    with suppress(RuntimeError, WebSocketDisconnect):
        await websocket.close(code=code)


async def _talk(websocket: WebSocket, visitor: tickets.Visitor) -> int:
    try:
        async with asyncio.timeout(_SECONDS_TO_SAY_HELLO):
            start = CLIENT_MESSAGE.validate_json(await websocket.receive_text())
    except (TimeoutError, ValidationError, KeyError):
        return _NO_HELLO
    if not isinstance(start, Start):
        return _NO_HELLO
    # Two at once would talk over each other. After a reload, the old one needs a moment to notice.
    line = exclusive(
        f"voice:{visitor.user.id}",
        busy_message=say("You are already speaking with the assistant in another tab."),
        patience_seconds=3,
        stoppable=True,
        owner=start.line or "",
    )
    try:
        async with line:
            session = VoiceSession(websocket, visitor.claims, visitor.user, start)
            await session.run()
            await session.flush()
    except asyncio.CancelledError:
        # The same tab has taken over with a new connection, or this server is shutting down.
        logger.info("voice connection given up")
        if task := asyncio.current_task():
            task.uncancel()
    return _GOODBYE


async def _say(websocket: WebSocket, **error: object) -> None:
    with suppress(RuntimeError, WebSocketDisconnect):
        await websocket.send_json({"type": "error", **error})
