"""What the tests need around the application: a language model that says what the test wants, another system
that gets webhooks, and a reader for event streams."""

import asyncio
import json
import ssl
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any, Self

import httpx2 as httpx
from pydantic import BaseModel

from app.schemas.voice import VoiceEvents
from app.services.llm.base import (
    Completed,
    ModelEvent,
    ModelRequest,
    ModelResponse,
    Started,
    Stop,
    TextDelta,
    ToolCall,
    ToolCallStarted,
    Usage,
)

Events = list[tuple[str, dict[str, Any]]]


def refusal(response: httpx.Response) -> tuple[int, str]:
    """The status and the code of an answer that is an error."""
    return response.status_code, response.json()["error"]["code"]


# --- Event streams -----------------------------------------------------------

# The API description promises these to the frontend.
_PROMISED: dict[str, type[BaseModel]] = {
    field.alias or name: field.annotation  # type: ignore[misc]
    for name, field in VoiceEvents.model_fields.items()
}


def check_event(name: str, data: dict[str, Any]) -> None:
    """Every event in every test has to be one that the frontend knows, with exactly the fields it knows."""
    known = _PROMISED[name].model_validate(data).model_dump(mode="json", by_alias=True)
    assert data.keys() <= known.keys(), f"{name} has fields that nobody described: {data.keys() - known.keys()}"


def read_events(response: httpx.Response) -> Events:
    assert response.headers.get("content-type", "").startswith("text/event-stream"), response.text
    return parse_events(response.text)


def parse_events(text: str) -> Events:
    frames = [frame for frame in text.split("\n\n") if frame and not frame.startswith(":")]
    events = [(frame.split("\n")[0][7:], json.loads(frame.split("\n")[1][6:])) for frame in frames]
    for name, data in events:
        check_event(name, data)
    return events


def names(events: Events) -> list[str]:
    return [name for name, _ in events]


def last(events: Events, wanted: str) -> dict[str, Any]:
    return [data for name, data in events if name == wanted][-1]


# --- A scripted language model -----------------------------------------------


def says(text: str, stop: Stop = Stop.END, **usage: int) -> ModelResponse:
    return ModelResponse(
        content=[{"type": "text", "text": text}] if text else [],
        text=text,
        tool_calls=(),
        stop=stop,
        usage=Usage(**({"input": 100, "output": 20} | usage)),
        model="scripted-1",
    )


def uses(*calls: tuple[str, Any], text: str = "", stop: Stop = Stop.TOOL_USE) -> ModelResponse:
    """The model wants to call tools: uses(("list_tasks", {"due": "overdue"}))."""
    made = [ToolCall(f"call_{index}", name, value) for index, (name, value) in enumerate(calls)]
    blocks: list[dict[str, Any]] = [{"type": "text", "text": text}] if text else []
    blocks += [{"type": "tool_use", "id": call.id, "name": call.name, "input": call.input} for call in made]
    return ModelResponse(
        content=blocks,
        text=text,
        tool_calls=tuple(made),
        stop=stop,
        usage=Usage(input=100, output=20),
        model="scripted-1",
    )


Answer = str | ModelResponse | Exception | Callable[[], Awaitable[Any]]


class ScriptedModel:
    """Gives prepared answers and remembers what it was asked."""

    name = "scripted"
    default_model = "scripted-1"

    def __init__(self) -> None:
        self.answers: list[Answer] = []
        self.requests: list[ModelRequest] = []
        # How long it takes for every word.
        self.pause = 0.0

    def will(self, *answers: Answer) -> None:
        self.answers = list(answers)

    def offers(self, model: str) -> bool:
        return model.startswith("scripted")

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        self.requests.append(request)
        assert self.answers, "The model was asked more often than the test expected"
        answer: Any = self.answers.pop(0)
        if callable(answer):
            answer = await answer()
        if isinstance(answer, Exception):
            raise answer
        response = says(answer) if isinstance(answer, str) else answer
        yield Started(Usage(input=response.usage.input))
        for word in response.text.split(" ") if response.text else []:
            yield TextDelta(word + " ")
            await asyncio.sleep(self.pause)
        for call in response.tool_calls:
            yield ToolCallStarted(call.name)
        yield Completed(response)


# --- Another system ----------------------------------------------------------


class Receiver:
    """A small HTTP server that remembers what it was sent. Use it with `async with`."""

    def __init__(self, tls: ssl.SSLContext | None = None) -> None:
        self.requests: list[tuple[dict[str, str], bytes]] = []
        self.status = 200
        self.extra_headers = ""
        # Cleared, it keeps everybody waiting until it is set again.
        self.may_answer = asyncio.Event()
        self.may_answer.set()
        self.port = 0
        self._tls = tls

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/hook"

    async def _answer(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = (await reader.readuntil(b"\r\n\r\n")).decode().split("\r\n")
        headers = {name.lower(): value for name, _, value in (line.partition(": ") for line in head[1:] if line)}
        body = await reader.readexactly(int(headers.get("content-length", 0)))
        self.requests.append((headers, body))
        await self.may_answer.wait()
        writer.write(f"HTTP/1.1 {self.status} X\r\n{self.extra_headers}Content-Length: 0\r\n\r\n".encode())
        await writer.drain()
        writer.close()

    async def __aenter__(self) -> Self:
        self._server = await asyncio.start_server(self._answer, "127.0.0.1", 0, ssl=self._tls)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_: object) -> None:
        self.may_answer.set()
        self._server.close()


async def until(condition: Callable[[], Awaitable[Any]], seconds: float = 5) -> Any:
    """Wait for something that happens in the background."""
    deadline = asyncio.get_running_loop().time() + seconds
    while not (found := await condition()):
        assert asyncio.get_running_loop().time() < deadline, "it never happened"
        await asyncio.sleep(0.02)
    return found
