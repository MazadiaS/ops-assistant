import asyncio
import logging

from fastapi import APIRouter, Response
from sqlalchemy import text

from app.core.db import get_engine
from app.core.redis import get_redis
from app.healthcheck import WORKER_HEARTBEAT_KEY

router = APIRouter(prefix="/health", tags=["Health"])
logger = logging.getLogger(__name__)


@router.get("/live")
async def live() -> dict[str, str]:
    """The process is up. Restart it when this fails."""
    return {"status": "ok"}


@router.get("/ready")
async def ready(response: Response) -> dict[str, object]:
    """The process can serve traffic. Stop routing to it when this fails.

    A missing worker is reported but does not fail the check: the assistant keeps
    working, only workflows and new documents wait.
    """

    async def database() -> str:
        async with get_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
        return "ok"

    async def redis() -> str:
        await get_redis().ping()
        return "ok"

    async def worker() -> str:
        return "ok" if await get_redis().exists(WORKER_HEARTBEAT_KEY) else "not running"

    async def probe(name: str, check: object) -> tuple[str, str]:
        try:
            return name, await asyncio.wait_for(check(), timeout=3)  # type: ignore[operator]
        except Exception as exc:
            logger.warning("health check failed", extra={"check": name, "error": repr(exc)})
            return name, "failed"

    checks = dict(await asyncio.gather(probe("database", database), probe("redis", redis), probe("worker", worker)))
    healthy = checks["database"] == checks["redis"] == "ok"
    response.status_code = 200 if healthy else 503
    return {"status": "ok" if healthy else "unavailable", "checks": checks}
