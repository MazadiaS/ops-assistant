"""Live updates over a WebSocket.

Messages only say what changed ("task.changed", id); the browser then reloads it
through the normal API, where every permission check applies.
"""

import asyncio
import json
from collections import Counter
from contextlib import suppress
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from app.core import tickets
from app.core.deps import CurrentClaims, CurrentUser, actor_for
from app.core.language import reader, told_throughout, unpack
from app.core.redis import ANY_TEAM, EVERYONE, SESSIONS_ENDED, get_redis, team_channel, user_channel
from app.models import User

router = APIRouter(prefix="/live", tags=["Live updates"])

# The browser reconnects with a new ticket, so someone who lost access is cut
# off after this long at the latest.
_MAX_CONNECTION_SECONDS = 15 * 60
# Every open tab has one. More than this is a program that has gone wrong, and would take them from everybody else.
_MAX_PER_PERSON = 30
_open: Counter[UUID] = Counter()


class Ticket(BaseModel):
    ticket: str


@router.post("/ticket")
async def create_ticket(claims: CurrentClaims, _: CurrentUser) -> Ticket:
    return Ticket(ticket=await tickets.issue("live", claims))


@router.websocket("")
async def live(websocket: WebSocket, ticket: str = "") -> None:
    visitor = await tickets.redeem("live", ticket)
    if visitor is None:
        await websocket.close(code=4401)
        return
    reader.set(visitor.language)
    user = visitor.user
    if _open[user.id] >= _MAX_PER_PERSON:
        await websocket.close(code=4429)
        return
    _open[user.id] += 1
    try:
        await _keep_informed(websocket, user)
    finally:
        _open[user.id] -= 1
        if not _open[user.id]:
            del _open[user.id]


async def _keep_informed(websocket: WebSocket, user: User) -> None:
    actor = actor_for(user)
    await websocket.accept()
    async with get_redis().pubsub(ignore_subscribe_messages=True) as pubsub:
        await pubsub.subscribe(EVERYONE, user_channel(user.id))
        if actor.all_teams:
            await pubsub.psubscribe(ANY_TEAM)
        elif actor.team_ids:
            await pubsub.subscribe(*(team_channel(team_id) for team_id in actor.team_ids))

        async def forward() -> None:
            await websocket.send_json({"type": "ready"})
            async for message in pubsub.listen():
                event = unpack(json.loads(message["data"]))
                if event["type"] == SESSIONS_ENDED:
                    return  # The browser comes back with a new ticket, if it still gets one.
                await websocket.send_json(told_throughout(event))

        async def wait_for_close() -> None:
            while True:
                await websocket.receive_text()

        tasks = [asyncio.create_task(forward()), asyncio.create_task(wait_for_close())]
        try:
            await asyncio.wait(tasks, timeout=_MAX_CONNECTION_SECONDS, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            # Closing the tab ends one of them with WebSocketDisconnect. That can happen at any moment.
            await asyncio.gather(*tasks, return_exceptions=True)
    with suppress(RuntimeError, WebSocketDisconnect):
        await websocket.close()
