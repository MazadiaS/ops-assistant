"""Names of time zones.

Browsers offer some places under names that were replaced long ago (Asia/Calcutta,
Europe/Kiev). Postgres on Debian does not know those, so the current ones are stored.
"""

from functools import lru_cache
from importlib.resources import files
from zoneinfo import available_timezones

from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import InvalidInput
from app.core.language import say


@lru_cache
def _current() -> frozenset[str]:
    lines = (files("tzdata.zoneinfo") / "zone.tab").read_text().splitlines()
    places = {line.split("\t")[2] for line in lines if line and not line.startswith("#")}
    return frozenset(places | {"UTC"} | {name for name in available_timezones() if name.startswith("Etc/")})


@lru_cache
def _replaced() -> dict[str, str]:
    lines = (files("tzdata.zoneinfo") / "tzdata.zi").read_text().splitlines()
    links = (line.split() for line in lines if line.startswith("L "))
    return {old: new for _, new, old in links}


def current_timezone(name: str) -> str | None:
    """The name to store, or None if there is no such time zone."""
    if name not in _current():
        name = _replaced().get(name, name)
    return name if name in _current() else None


async def require_known_timezone(db: AsyncSession, name: str) -> None:
    """Postgres has a list of its own, and it can be older than ours. What it does not know breaks every
    question about "today" later on."""
    try:
        async with db.begin_nested():
            await db.execute(select(func.timezone(name, func.now())))
    except DBAPIError as exc:
        raise InvalidInput(
            say("The database does not know the time zone {name}. Choose another one nearby.", name=name)
        ) from exc
