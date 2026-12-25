"""Database access with the reader's rights built in.

Who may see what is enforced twice:

1. Services filter explicitly, with the conditions in app/services/access.py. That
   is what makes the queries fast and readable.
2. Postgres row-level security checks every row again. Each transaction is told for
   whom it works, and the policies in the first migration hide or reject everything
   else. A forgotten filter returns nothing instead of another team's clients.

The second layer matters here because a language model decides which lookups happen.
A session without a scope refuses to start a transaction, so the safe path is also
the only path.

Whoever changes a row locks it first (`with_for_update`). Otherwise somebody else
could delete it halfway, or two changes would overwrite each other. People, teams and
clients get the weaker lock (`key_share`): nearly every new row refers to them, and a
full lock would hold up those inserts, or end in a deadlock with them.
"""

import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from sqlalchemy import event, text
from sqlalchemy.engine import Connection, ExceptionContext
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, SessionTransaction

from app.core.actor import SYSTEM, Actor, Via
from app.core.config import get_settings

logger = logging.getLogger(__name__)

Effect = Callable[[], Awaitable[object]]


class UnscopedSessionError(RuntimeError):
    pass


_engine: AsyncEngine | None = None
_factory: async_sessionmaker[AsyncSession] | None = None


def init_engine(url: str | None = None) -> AsyncEngine:
    global _engine, _factory
    settings = get_settings()
    _engine = create_async_engine(
        url or settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        # Errors end up in the log and perhaps at Sentry. Without this, everything people wrote would be in them.
        hide_parameters=True,
    )
    event.listen(_engine.sync_engine, "handle_error", _forget_the_values)
    _factory = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


# Postgres repeats the row or the value that it does not like.
_VALUES = re.compile(r"\s*\nDETAIL:.*|(?<=invalid input for query argument).*", re.DOTALL)


def _forget_the_values(context: ExceptionContext) -> None:
    error: BaseException | None = context.sqlalchemy_exception or context.original_exception
    while error is not None:
        error.args = tuple(_VALUES.sub("", part) if isinstance(part, str) else part for part in error.args)
        if isinstance(vars(error).get("detail"), str):  # asyncpg puts it behind the message
            vars(error)["detail"] = None
        error = error.__cause__ or getattr(error, "orig", None)


async def dispose_engine() -> None:
    global _engine, _factory
    if _engine is not None:
        await _engine.dispose()
    _engine = _factory = None


def get_engine() -> AsyncEngine:
    if _engine is None:
        raise RuntimeError("Database engine is not initialised")
    return _engine


# `true` makes the settings local to this transaction, so nothing leaks to the next
# user of the pooled connection.
_SET_SCOPE = text(
    "SELECT set_config('app.system', :system, true), set_config('app.user_id', :user_id, true),"
    " set_config('app.role_rank', :rank, true), set_config('app.all_teams', :all_teams, true),"
    " set_config('app.team_ids', :team_ids, true)"
)


@event.listens_for(Session, "after_begin")
def _apply_scope(session: Session, _transaction: SessionTransaction, connection: Connection) -> None:
    actor: Actor | None = session.info.get("actor")
    if actor is None:
        raise UnscopedSessionError("Open sessions with user_session() or system_session()")
    connection.execute(
        _SET_SCOPE,
        {
            "system": "on" if actor.via is Via.SYSTEM else "off",
            "user_id": str(actor.user_id or ""),
            "rank": str(actor.role.rank),
            "all_teams": "on" if actor.all_teams else "off",
            "team_ids": "{" + ",".join(str(team_id) for team_id in actor.team_ids) + "}",
        },
    )


def _open(actor: Actor) -> AsyncSession:
    if _factory is None:
        raise RuntimeError("Database engine is not initialised")
    return _factory(info={"actor": actor})


@asynccontextmanager
async def user_session(actor: Actor) -> AsyncIterator[AsyncSession]:
    """A session that sees and writes only what this person may see and write."""
    async with _open(actor) as session:
        yield session


@asynccontextmanager
async def system_session(reason: str) -> AsyncIterator[AsyncSession]:
    """A session that sees everything.

    Only for work that has no person yet (signing in) or that belongs to nobody (the
    worker's housekeeping). `reason` keeps each use explicit and easy to search for.
    """
    logger.debug("system session opened", extra={"reason": reason})
    async with _open(SYSTEM) as session:
        yield session


_LIFT = text("SELECT set_config('app.system', :system, true)")


@asynccontextmanager
async def policies_lifted(db: AsyncSession, reason: str) -> AsyncIterator[None]:
    """Row-level security steps aside for a few statements in the middle of somebody's transaction.

    For changes that end the access of whoever makes them, such as handing a task over to another team:
    Postgres refuses to write a row that its writer could not see afterwards. Everything has to be
    checked before this begins, and nothing that depends on the person may be read inside.
    """
    logger.debug("policies lifted", extra={"reason": reason})
    await db.execute(_LIFT, {"system": "on"})
    try:
        yield
    except BaseException:
        # Also ends the setting, which belongs to the transaction.
        await db.rollback()
        raise
    await db.execute(_LIFT, {"system": "off"})


def after_commit(db: AsyncSession, effect: Effect) -> None:
    """Run `effect` once the current transaction is safely committed."""
    db.info.setdefault("after_commit", []).append(effect)


async def commit(db: AsyncSession) -> None:
    """Commit, then run the queued side effects (live updates, new jobs).

    A failing side effect is logged, not raised: the data is already saved, and
    the worker's sweep picks up any job that could not be queued.
    """
    await db.commit()
    effects: list[Effect] = db.info.pop("after_commit", [])
    for effect in effects:
        try:
            await effect()
        except Exception:
            logger.exception("after-commit effect failed")


async def rls_is_enforced() -> bool:
    """False when connected as a role that row-level security does not apply to."""
    async with get_engine().connect() as connection:
        exempt = await connection.scalar(
            text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")
        )
    return not exempt
