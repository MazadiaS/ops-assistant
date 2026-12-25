"""Redis: job queue, live updates, short-lived tickets, locks and rate limits."""

import asyncio
import json
import logging
import secrets
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from arq import create_pool
from arq.connections import ArqRedis, RedisSettings
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.errors import Conflict, RateLimited

logger = logging.getLogger(__name__)

_redis: Redis | None = None
_queue: ArqRedis | None = None


def redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(get_settings().redis_url)


def write_job(job: dict[str, Any]) -> bytes:
    """Arq would use pickle. Whoever could write to Redis could then run any code in the worker."""
    return json.dumps(job, default=str).encode()


def read_job(data: bytes) -> dict[str, Any]:
    job: dict[str, Any] = json.loads(data)
    return job


async def init_redis() -> None:
    global _redis, _queue
    _redis = Redis.from_url(get_settings().redis_url, decode_responses=True)
    _queue = await create_pool(redis_settings(), job_serializer=write_job, job_deserializer=read_job)


async def close_redis() -> None:
    global _redis, _queue
    if _redis is not None:
        await _redis.aclose()
    if _queue is not None:
        await _queue.aclose()
    _redis = _queue = None


def get_redis() -> Redis:
    if _redis is None:
        raise RuntimeError("Redis is not initialised")
    return _redis


# --- Background jobs ---------------------------------------------------------


async def enqueue(job: str, *args: Any, job_id: str | None = None, defer_seconds: float | None = None) -> None:
    """Queue a job. With `job_id`, a job that is already waiting is not queued twice."""
    if _queue is None:
        raise RuntimeError("Redis is not initialised")
    await _queue.enqueue_job(job, *args, _job_id=job_id, _defer_by=defer_seconds)


def lost_job_id(subject: UUID, attempts: int) -> str:
    """For work that seems to have lost its job.

    Perhaps the job is only waiting for its turn. With this id it is not queued again every minute. It
    changes with every attempt and every quarter of an hour, because a worker that dies leaves the id
    of its job blocked for hours.
    """
    return f"lost:{subject}:{attempts}:{int(time.time()) // 900}"


# --- Live updates ------------------------------------------------------------


# Tells our own servers to close the live connections of a user.
SESSIONS_ENDED = "sessions.ended"


# Something changed that concerns everybody: the tools, the assistant's configuration, a workflow.
EVERYONE = "live:everyone"
# People who see every team listen to this pattern.
ANY_TEAM = "live:team:*"


def team_channel(team_id: UUID | str) -> str:
    return f"live:team:{team_id}"


def user_channel(user_id: UUID | str) -> str:
    return f"live:user:{user_id}"


async def publish(channel: str, event_type: str, **data: Any) -> None:
    await get_redis().publish(channel, json.dumps({"type": event_type, **data}, default=str))


# --- Rate limits and budgets -------------------------------------------------


async def check_rate_limit(key: str, *, limit: int, window_seconds: int, message: str) -> None:
    """Fixed-window counter. Raises RateLimited when the window is used up."""
    redis = get_redis()
    full_key = f"rate:{key}"
    async with redis.pipeline(transaction=True) as pipe:
        pipe.incr(full_key)
        # NX: only the first hit starts the clock.
        pipe.expire(full_key, window_seconds, nx=True)
        pipe.ttl(full_key)
        count, _, ttl = await pipe.execute()
    if count > limit:
        raise RateLimited(message, retry_after=max(int(ttl), 1))


async def clear_rate_limit(key: str) -> None:
    await get_redis().delete(f"rate:{key}")


# Only while the window lasts: a new key would have no expiry.
_GIVE_BACK = "if redis.call('exists', KEYS[1]) == 1 then return redis.call('decr', KEYS[1]) end return 0"


async def give_back_rate_limit(key: str) -> None:
    """Take back one hit that turned out to be harmless."""
    await get_redis().register_script(_GIVE_BACK)(keys=[f"rate:{key}"])


# --- Locks -------------------------------------------------------------------

# If a process dies while it holds a lock, the others wait at most this long.
_LOCK_SECONDS = 30
# Compare first: after an expiry the lock may belong to someone else.
_IF_MINE = "if redis.call('get', KEYS[1]) == ARGV[1] then return {} end return 0"
_RENEW = _IF_MINE.format("redis.call('expire', KEYS[1], ARGV[2])")
_RELEASE = _IF_MINE.format("redis.call('del', KEYS[1])")


@asynccontextmanager
async def exclusive(
    key: str, *, busy_message: str, patience_seconds: float = 0, stoppable: bool = False, owner: str = ""
) -> AsyncIterator[None]:
    """Hold a lock for the duration of the block, however long that is, or raise Conflict if it is taken.

    With `stoppable`, request_stop() cancels the block, also from another process. So does the same
    `owner` who comes back: they take over, and do not have to wait for what they have left behind.
    """
    redis = get_redis()
    name, token = f"lock:{key}", f"{owner}:{secrets.token_hex(8)}"
    deadline = time.monotonic() + patience_seconds
    is_asked = False
    while not await redis.set(name, token, nx=True, ex=_LOCK_SECONDS):
        if owner and not is_asked and (holder := await redis.get(name) or "").startswith(f"{owner}:"):
            await _ask_to_stop(holder)
            is_asked = True
        if time.monotonic() >= deadline:
            raise Conflict(busy_message, code="busy")
        await asyncio.sleep(0.2)
    helpers = [asyncio.create_task(_keep(name, token))]
    task = asyncio.current_task()
    if stoppable and task:
        helpers.append(asyncio.create_task(_wait_for_stop(token, task)))
    try:
        yield
    finally:
        for helper in helpers:
            helper.cancel()
        await redis.register_script(_RELEASE)(keys=[name], args=[token])


async def _keep(name: str, token: str) -> None:
    renew = get_redis().register_script(_RENEW)
    while True:
        await asyncio.sleep(_LOCK_SECONDS / 3)
        try:
            await renew(keys=[name], args=[token, _LOCK_SECONDS])
        except RedisError as exc:
            logger.warning("lock not renewed", extra={"lock": name, "reason": type(exc).__name__})


async def is_held(key: str) -> bool:
    return bool(await get_redis().exists(f"lock:{key}"))


async def request_stop(key: str) -> None:
    """Ask whoever holds the lock, in whatever process, to stop. If nobody does, nothing happens."""
    if token := await get_redis().get(f"lock:{key}"):
        await _ask_to_stop(token)


async def _ask_to_stop(token: str) -> None:
    async with get_redis().pipeline(transaction=True) as pipe:
        pipe.rpush(_stop_name(token), 1)
        pipe.expire(_stop_name(token), _LOCK_SECONDS)
        await pipe.execute()


def _stop_name(token: str) -> str:
    # Not by the key of the lock: a late request must not stop the next one who holds it.
    return f"stop:{token}"


async def _wait_for_stop(token: str, task: asyncio.Task[Any]) -> None:
    while True:
        try:
            if await get_redis().blpop([_stop_name(token)], timeout=_LOCK_SECONDS):  # type: ignore[misc]
                break
        except RedisError as exc:
            logger.warning("cannot be stopped at the moment", extra={"reason": type(exc).__name__})
            await asyncio.sleep(1)
    # Once only: a second time would interrupt it while it saves what it has.
    if not task.cancelling():
        task.cancel()
