"""Server-sent events: answers that arrive while they are being written."""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator, Callable, Coroutine
from typing import Any, Protocol

from starlette.responses import StreamingResponse

from app.core.errors import AppError, unexpected
from app.core.language import told

logger = logging.getLogger(__name__)

# Proxies close connections that stay silent, and the model can think for a while.
PING_SECONDS = 10.0
# Docker gives a container 30 seconds, and most of them went into waiting for the answers to finish.
_SAVE_SECONDS = 8.0

# The event loop only keeps weak references to tasks.
_running: set[asyncio.Task[None]] = set()


class EventStreamResponse(StreamingResponse):
    media_type = "text/event-stream"


class Emit(Protocol):
    def __call__(self, event: str, /, **data: Any) -> None: ...


async def event_stream(
    work: Callable[[Emit], Coroutine[Any, Any, None]], *, goes_on_alone: bool = False
) -> EventStreamResponse:
    """Do `work` in the background and send the browser what it emits, as it happens.

    An error before the first event is raised here and becomes a normal HTTP error.

    When the browser disconnects, `work` is cancelled once, in the usual asyncio
    way, so it can still save what it has. (Without a task of its own it would
    be cut off at every further await.) With `goes_on_alone`, it is finished
    anyway: somebody who reloads the page or loses the connection for a moment
    still wants the result.
    """
    queue: asyncio.Queue[bytes | None] = asyncio.Queue()
    begun: asyncio.Future[None] = asyncio.get_running_loop().create_future()

    nobody_listens = asyncio.Event()

    def emit(event: str, /, **data: Any) -> None:
        if nobody_listens.is_set():
            return
        payload = json.dumps(data, ensure_ascii=False, default=str)
        queue.put_nowait(f"event: {event}\ndata: {payload}\n\n".encode())
        if not begun.done():
            begun.set_result(None)

    async def run() -> None:
        try:
            await work(emit)
        except Exception as exc:
            if not begun.done():
                begun.set_exception(exc)
            elif isinstance(exc, AppError):
                emit("error", code=exc.code, message=told(exc.message), retryable=exc.retryable)
            else:
                logger.exception("event stream failed")
                emit("error", code="internal_error", message=told(unexpected()), retryable=True)
        finally:
            if not begun.done():
                begun.set_result(None)
            queue.put_nowait(None)

    task = asyncio.create_task(run())
    _running.add(task)
    task.add_done_callback(_running.discard)

    def leave() -> None:
        nobody_listens.set()
        if not goes_on_alone:
            _stop(task)

    try:
        await begun
    except asyncio.CancelledError:
        leave()
        raise
    return EventStreamResponse(
        _read(queue, leave),
        # no-transform and X-Accel-Buffering: nobody in between may collect or compress it.
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


async def _read(queue: asyncio.Queue[bytes | None], leave: Callable[[], None]) -> AsyncGenerator[bytes]:
    try:
        while True:
            try:
                chunk = await asyncio.wait_for(queue.get(), timeout=PING_SECONDS)
            except TimeoutError:
                chunk = b": ping\n\n"
            if chunk is None:
                return
            yield chunk
    finally:
        leave()


def _stop(task: asyncio.Task[None]) -> None:
    # Once only: a second time would interrupt it while it saves what it has.
    if not task.cancelling():
        task.cancel()


async def stop_streams() -> None:
    """The server is going down. Everything that is still being written gets the chance to be saved."""
    if running := set(_running):
        logger.info("stopping answers", extra={"answers": len(running)})
        for task in running:
            _stop(task)
        await asyncio.wait(running, timeout=_SAVE_SECONDS)


async def finish_anyway[Result](work: Coroutine[Any, Any, Result]) -> Result:
    """Finish `work` even if we are cancelled halfway, and only then stop.

    For steps that must not be left half done, such as an action together with
    the record that it happened.
    """
    task = asyncio.create_task(work)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.wait([task])
        raise
