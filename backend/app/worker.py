"""Background worker:  arq app.worker.WorkerSettings"""

import asyncio
import logging
from datetime import timedelta
from typing import Any
from uuid import UUID

from arq import Retry, cron, func

from app.core.config import get_settings
from app.core.db import dispose_engine, init_engine
from app.core.logging import configure_logging, log_context
from app.core.monitoring import init_sentry
from app.core.redis import close_redis, get_redis, init_redis, read_job, redis_settings, write_job
from app.healthcheck import WORKER_HEARTBEAT_KEY
from app.services import housekeeping, knowledge_service, workflow_engine
from app.services.storage import get_storage

logger = logging.getLogger(__name__)


async def run_workflow(_: dict[str, Any], run_id: str) -> None:
    await workflow_engine.run(UUID(run_id))


async def process_document(_: dict[str, Any], document_id: str) -> None:
    pause = await knowledge_service.process(UUID(document_id))
    if pause is not None:
        raise Retry(defer=pause)


async def delete_file(ctx: dict[str, Any], key: str) -> None:
    """For when the storage could not be reached at the moment of the deletion."""
    try:
        await get_storage().delete(key)
    except Exception as exc:
        logger.warning("file not deleted yet", extra={"storage_key": key, "attempt": ctx["job_try"]})
        raise Retry(defer=timedelta(minutes=5 * ctx["job_try"])) from exc


async def sweep(_: dict[str, Any]) -> None:
    """Pick up work whose job got lost."""
    await workflow_engine.queue_lost_runs()
    await knowledge_service.queue_lost_documents()


async def tidy_up(_: dict[str, Any]) -> None:
    await housekeeping.run()


async def _beat() -> None:
    while True:
        try:
            await get_redis().set(WORKER_HEARTBEAT_KEY, "1", ex=30)
        except Exception:
            logger.exception("heartbeat failed")
        await asyncio.sleep(10)


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    init_sentry("worker")
    init_engine()
    await init_redis()
    ctx["heartbeat"] = asyncio.create_task(_beat())
    logger.info("worker started")


async def shutdown(ctx: dict[str, Any]) -> None:
    ctx["heartbeat"].cancel()
    await get_redis().delete(WORKER_HEARTBEAT_KEY)
    await close_redis()
    await dispose_engine()


async def before_job(ctx: dict[str, Any]) -> None:
    log_context.set({"job_id": str(ctx["job_id"])})


class WorkerSettings:
    functions = [
        func(run_workflow, timeout=30 * 60),  # type: ignore[arg-type]
        # The service watches the time itself, so that it can tell people when it was too long.
        func(process_document, timeout=knowledge_service.TIME_LIMIT_SECONDS + 600),  # type: ignore[arg-type]
        # About a day in all.
        func(delete_file, max_tries=24),
    ]
    cron_jobs = [
        cron(sweep, second={20, 50}, run_at_startup=True),  # type: ignore[arg-type]
        cron(tidy_up, minute=17, run_at_startup=True),  # type: ignore[arg-type]
    ]
    on_startup = startup
    on_shutdown = shutdown
    on_job_start = before_job
    redis_settings = redis_settings()
    job_serializer = staticmethod(write_job)
    job_deserializer = staticmethod(read_job)
    max_jobs = 8
    # When the worker is stopped, short jobs may finish. Docker waits for 30 seconds.
    job_completion_wait = 15
    keep_result = 0
