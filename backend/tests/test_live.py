"""Live updates: open pages learn that something has changed, and only what concerns them."""

import asyncio
import json
from typing import Any

import pytest
import websockets

from app.api import live
from tests.conftest import Person
from tests.helpers import refusal


async def connect(server_url: str, person: Person) -> websockets.ClientConnection:
    ticket = (await person.post("/live/ticket")).json()["ticket"]
    socket = await websockets.connect(server_url.replace("http", "ws") + f"/api/v1/live?ticket={ticket}")
    assert json.loads(await socket.recv()) == {"type": "ready"}
    return socket


async def hears(socket: websockets.ClientConnection, kind: str, **values: Any) -> dict[str, Any]:
    """Wait for this event. All databases of a Redis server share its channels, so there can be others in between."""
    async with asyncio.timeout(3):
        while True:
            event: dict[str, Any] = json.loads(await socket.recv())
            if event["type"] == kind and values.items() <= event.items():
                return event


async def test_changes_reach_the_own_team_and_administrators(
    server_url: str, dana: Person, priya: Person, renee: Person, morgan: Person
) -> None:
    async with (
        await connect(server_url, priya) as colleague,
        await connect(server_url, renee) as other_team,
        await connect(server_url, morgan) as boss,
    ):
        task = (await dana.post("/tasks", json={"title": "Live"})).json()
        for socket in (colleague, boss):
            event = await hears(socket, "task.changed", id=task["id"])
            assert event == {"type": "task.changed", "id": task["id"], "number": task["number"]}, "no title, no names"
        # Not even that there was something.
        with pytest.raises(TimeoutError):
            await hears_within(other_team, 0.4, task["id"])


async def test_a_draft_of_the_assistant_is_seen_by_other_administrators(server_url: str, morgan: Person) -> None:
    """They may be about to change it, too."""
    prompt = "You are the assistant of a small company. Answer in one sentence."
    async with await connect(server_url, morgan) as other:
        basis = (await morgan.get("/admin/assistant/0")).json()["basis"]
        body = {"system_prompt": prompt, "basis": basis}
        draft = (await morgan.put("/admin/assistant/draft", json=body)).json()
        assert await hears(other, "draft.changed") == {"type": "draft.changed"}
        await morgan.delete("/admin/assistant/draft", params={"basis": draft["basis"]})
        await hears(other, "draft.changed")


async def hears_within(socket: websockets.ClientConnection, seconds: float, wanted: str) -> None:
    async with asyncio.timeout(seconds):
        while wanted not in str(await socket.recv()):
            pass


async def test_somebody_who_leaves_at_once_is_no_error(app: Any, dana: Person) -> None:
    ticket = (await dana.post("/live/ticket")).json()["ticket"]
    events = [{"type": "websocket.connect"}, {"type": "websocket.disconnect", "code": 1006}]
    sent: list[str] = []

    async def receive() -> dict[str, Any]:
        return events.pop(0)

    async def send(message: dict[str, Any]) -> None:
        sent.append(message["type"])
        if message["type"] == "websocket.send":
            raise ConnectionResetError

    scope = {"type": "websocket", "path": "/api/v1/live", "query_string": f"ticket={ticket}".encode(), "headers": []}
    await app(scope, receive, send)
    assert sent[:2] == ["websocket.accept", "websocket.send"]


async def test_a_ticket_works_once_and_for_one_purpose(server_url: str, dana: Person) -> None:
    url = server_url.replace("http", "ws") + "/api/v1"
    ticket = (await dana.post("/live/ticket")).json()["ticket"]
    async with websockets.connect(f"{url}/live?ticket={ticket}"):
        pass
    for_talking = (await dana.post("/voice/ticket")).json()["ticket"]
    for query in (f"?ticket={ticket}", "?ticket=made-up", "", f"?ticket={for_talking}"):
        with pytest.raises(websockets.InvalidStatus):
            await websockets.connect(f"{url}/live{query}")


async def test_nobody_takes_all_connections(
    server_url: str, dana: Person, priya: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "_MAX_PER_PERSON", 2)
    async with await connect(server_url, dana), await connect(server_url, priya):
        async with await connect(server_url, dana):
            with pytest.raises(websockets.InvalidStatus):
                await connect(server_url, dana)
        async with asyncio.timeout(3):
            while live._open[dana.id] > 1:
                await asyncio.sleep(0.01)
        async with await connect(server_url, dana):
            pass
    async with asyncio.timeout(3):
        while live._open:
            await asyncio.sleep(0.01)
    for _ in range(120):
        last = await dana.post("/live/ticket")
    assert refusal(last) == (429, "rate_limited")


async def test_live_updates_end_with_the_session(server_url: str, morgan: Person, dana: Person) -> None:
    async with await connect(server_url, dana) as hers:
        assert (await morgan.patch(f"/admin/people/{dana.id}", json={"is_active": False})).status_code == 200
        with pytest.raises(websockets.ConnectionClosed):
            async with asyncio.timeout(3):
                while True:
                    assert "sessions.ended" not in str(await hers.recv())
    assert (await dana.post("/live/ticket")).status_code == 401


async def test_signing_out_closes_the_connection(server_url: str, dana: Person) -> None:
    async with await connect(server_url, dana) as socket:
        assert (await dana.post("/auth/logout")).status_code == 204
        await asyncio.wait_for(socket.wait_closed(), 3)
    assert (await dana.post("/live/ticket")).status_code == 401


async def test_a_new_team_counts_after_the_next_connection_at_the_latest(
    server_url: str, dana: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(live, "_MAX_CONNECTION_SECONDS", 0.2)
    async with await connect(server_url, dana) as hers:
        with pytest.raises(websockets.ConnectionClosed) as closed:
            async with asyncio.timeout(3):
                while True:
                    await hers.recv()
    assert closed.value.rcvd is not None and closed.value.rcvd.code == 1000
