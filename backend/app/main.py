import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import __version__
from app.api import voice
from app.api.router import api_router
from app.core.config import get_settings
from app.core.db import dispose_engine, init_engine, rls_is_enforced
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware, RequestLimitsMiddleware
from app.core.monitoring import init_sentry
from app.core.redis import close_redis, init_redis
from app.core.sse import stop_streams

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    init_engine()
    await init_redis()
    if not await rls_is_enforced():
        message = (
            "DATABASE_URL connects as a role that bypasses row-level security. "
            "Use the application role (ops_app), not the database owner."
        )
        if settings.is_production:
            raise RuntimeError(message)
        logger.warning(message)
    logger.info("API started", extra={"environment": settings.environment})
    yield
    await stop_streams()
    await close_redis()
    await dispose_engine()


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    init_sentry("api")
    app = FastAPI(
        webhooks=voice.messages,
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
        # The interactive docs describe every endpoint; keep them off the public site.
        docs_url=None if settings.is_production else "/api/docs",
        openapi_url=None if settings.is_production else "/api/openapi.json",
        redoc_url=None,
    )
    # The last one added runs first.
    app.add_middleware(RequestLimitsMiddleware)
    app.add_middleware(RequestContextMiddleware)
    install_error_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
