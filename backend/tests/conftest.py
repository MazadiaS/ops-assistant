"""Test setup: a real Postgres and Redis, a database per test process, and an empty company before every test.

Nothing here talks to a paid API. Tests marked `live` do, and are skipped unless
asked for.
"""

import os
import re

# Must be set before anything imports the settings.
_WORKER = os.environ.get("PYTEST_XDIST_WORKER", "main")
_REDIS_DB = 1 + int(re.sub(r"\D", "", _WORKER) or 0)
os.environ.update(
    ENVIRONMENT="test",
    LOG_FORMAT="console",
    LOG_LEVEL="WARNING",
    LLM_PROVIDER="demo",
    VOICE_STT="browser",
    VOICE_TTS="browser",
    EMBEDDING_PROVIDER="local",
    STORAGE_BACKEND="local",
    PUBLIC_URL="http://ops.example",
    COOKIE_SECURE="false",
    TRUSTED_PROXY_HOPS="0",
    MESSAGES_PER_MINUTE="20",
)

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import asyncpg
import httpx2 as httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import make_url, select

from app.api.auth import REFRESH_COOKIE
from app.core import security
from app.core.actor import Actor, Role
from app.core.config import get_settings
from app.core.db import dispose_engine, init_engine, system_session
from app.core.deps import actor_for
from app.core.redis import close_redis, get_redis, init_redis
from app.core.sse import stop_streams
from app.models import Base, Client, Team, User
from app.services import auth_service
from tests.helpers import ScriptedModel

PASSWORD = "correct horse battery"


def pytest_xdist_auto_num_workers() -> int:
    """`-n auto`: every process has a database of its own, and Redis only has 16."""
    return min(os.cpu_count() or 1, 12)


# The log refuses to be emptied, and the foreign keys would want an order. Both are triggers, and the
# owner of the database can switch them off for one connection.
_EMPTY = "; ".join(
    [
        "SET session_replication_role = replica",
        *(f"DELETE FROM {table.name}" for table in Base.metadata.sorted_tables),
        "INSERT INTO company_settings (id, company_name, company_about) VALUES (1, 'Fernhollow IT', '')",
    ]
)


@dataclass(frozen=True)
class Database:
    # For the application, which is not the owner.
    url: str
    owner_url: str

    @property
    def owner_dsn(self) -> str:
        return make_url(self.owner_url).set(drivername="postgresql").render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def database() -> Iterator[Database]:
    """Create an empty database, run the real migrations, drop it afterwards."""
    settings = get_settings()
    name = f"ops_test_{_WORKER}"
    owner = make_url(settings.migration_database_url or "")
    server = Database("", owner.render_as_string(hide_password=False)).owner_dsn

    async def run(*statements: str) -> None:
        connection = await asyncpg.connect(server)
        for statement in statements:
            await connection.execute(statement)
        await connection.close()

    asyncio.run(run(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)', f'CREATE DATABASE "{name}"'))
    created = Database(
        url=make_url(settings.database_url).set(database=name).render_as_string(hide_password=False),
        owner_url=owner.set(database=name).render_as_string(hide_password=False),
    )
    config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    config.attributes["url"] = created.owner_url
    command.upgrade(config, "head")
    yield created
    asyncio.run(run(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


@pytest.fixture(scope="session")
async def owner(database: Database) -> AsyncIterator[asyncpg.Connection]:
    """A connection that row-level security does not apply to. For cleaning up, and for looking behind the scenes."""
    connection = await asyncpg.connect(database.owner_dsn)
    yield connection
    await connection.close()


@pytest.fixture(scope="session", autouse=True)
async def services(database: Database, tmp_path_factory: pytest.TempPathFactory) -> AsyncIterator[None]:
    settings = get_settings()
    redis_url = urlsplit(settings.redis_url)._replace(path=f"/{_REDIS_DB}").geturl()
    object.__setattr__(settings, "redis_url", redis_url)
    object.__setattr__(settings, "database_url", database.url)
    object.__setattr__(settings, "storage_local_path", tmp_path_factory.mktemp("uploads"))
    init_engine(database.url)
    await init_redis()
    yield
    await get_redis().flushdb()
    await close_redis()
    await dispose_engine()


@pytest.fixture(autouse=True)
async def empty_company(services: None, owner: asyncpg.Connection) -> AsyncIterator[None]:
    await get_redis().flushdb()
    await owner.execute(_EMPTY)
    yield
    # Answers go on without a listener, and must not reach into the next test.
    await stop_streams()


@pytest.fixture(scope="session")
async def app(services: None) -> Any:
    from app.main import create_app

    return create_app()


# --- People ------------------------------------------------------------------


@dataclass
class Person:
    """An HTTP client that is signed in as somebody."""

    http: httpx.AsyncClient
    user: User
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def id(self) -> UUID:
        return self.user.id

    @property
    def actor(self) -> Actor:
        return actor_for(self.user)

    async def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        headers = {**self.headers, **kwargs.pop("headers", {})}
        return await self.http.request(method, f"/api/v1{path}", headers=headers, **kwargs)

    async def get(self, path: str, **kwargs: Any) -> httpx.Response:
        return await self.request("GET", path, **kwargs)

    async def post(self, path: str, **kwargs: Any) -> httpx.Response:
        return await self.request("POST", path, **kwargs)

    async def patch(self, path: str, **kwargs: Any) -> httpx.Response:
        return await self.request("PATCH", path, **kwargs)

    async def put(self, path: str, **kwargs: Any) -> httpx.Response:
        return await self.request("PUT", path, **kwargs)

    async def delete(self, path: str, **kwargs: Any) -> httpx.Response:
        return await self.request("DELETE", path, **kwargs)


def http_client(app: Any) -> httpx.AsyncClient:
    # raise_app_exceptions=False: see the 500 response a real client would see.
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://ops.example")


@pytest.fixture
async def anonymous(app: Any) -> AsyncIterator[httpx.AsyncClient]:
    async with http_client(app) as client:
        yield client


@pytest.fixture(scope="session")
async def password_hash() -> str:
    return await security.hash_password(PASSWORD)


Make = Callable[..., Awaitable[Any]]


@pytest.fixture
def make_team() -> Make:
    async def make(name: str = "") -> Team:
        async with system_session("test data") as db:
            team = Team(id=uuid4(), name=name or f"Team {uuid4().hex[:6]}")
            db.add(team)
            await db.commit()
        return team

    return make


@pytest.fixture
def make_client() -> Make:
    """A company we work for."""

    async def make(team: Team, name: str = "", **values: Any) -> Client:
        async with system_session("test data") as db:
            client = Client(id=uuid4(), team_id=team.id, name=name or f"Client {uuid4().hex[:6]}", **values)
            db.add(client)
            await db.commit()
        return client

    return make


@pytest.fixture
async def make_person(app: Any, password_hash: str) -> AsyncIterator[Make]:
    opened: list[httpx.AsyncClient] = []

    async def make(name: str, role: Role = Role.SUPPORT, *teams: Team, **values: Any) -> Person:
        async with system_session("test data") as db:
            members = list(await db.scalars(select(Team).where(Team.id.in_([team.id for team in teams]))))
            user = User(
                **{
                    "id": uuid4(),
                    "email": f"{name.split()[0].lower()}@fernhollow.example",
                    "full_name": name,
                    "password_hash": password_hash,
                    "role": role,
                    "teams": members,
                    **values,
                }
            )
            db.add(user)
            await db.flush()
            session = auth_service._issue(db, user)
            await db.commit()
        http = http_client(app)
        http.cookies.set(REFRESH_COOKIE, session.refresh_token, domain="ops.example", path="/api/v1/auth")
        opened.append(http)
        return Person(http, user, {"Authorization": f"Bearer {session.access_token}"})

    yield make
    for http in opened:
        await http.aclose()


# A small company, invented like everything else here. Every test gets a new one.


@pytest.fixture
async def desk(make_team: Make) -> Team:
    return await make_team("Service Desk")


@pytest.fixture
async def field_team(make_team: Make) -> Team:
    return await make_team("Field Services")


@pytest.fixture
async def dana(make_person: Make, desk: Team) -> Person:
    """Works in support, at the service desk."""
    return await make_person("Dana Whitfield", Role.SUPPORT, desk)


@pytest.fixture
async def renee(make_person: Make, field_team: Team) -> Person:
    """Works in support, too, but in another team."""
    return await make_person("Renee Castillo", Role.SUPPORT, field_team)


@pytest.fixture
async def priya(make_person: Make, desk: Team) -> Person:
    """Manages the service desk."""
    return await make_person("Priya Raman", Role.MANAGER, desk)


@pytest.fixture
async def morgan(make_person: Make) -> Person:
    """The administrator."""
    return await make_person("Morgan Ellery", Role.ADMIN)


@pytest.fixture
async def harbor(make_client: Make, desk: Team) -> Client:
    """A client of the service desk."""
    return await make_client(desk, "Harbor Dental Group", aliases=["Harbor"], plan="Managed", response_hours=4)


@pytest.fixture
async def bluepeak(make_client: Make, field_team: Team) -> Client:
    """A client of the other team."""
    return await make_client(field_team, "Bluepeak Logistics")


# --- Models, jobs and real connections ---------------------------------------


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Iterator[ScriptedModel]:
    """Takes the place of the language model everywhere. What it says is up to the test."""
    from app.services.llm.factory import find_provider

    scripted = ScriptedModel()
    monkeypatch.setattr("app.services.llm.demo_provider.DemoProvider", lambda: scripted)
    find_provider.cache_clear()
    yield scripted
    find_provider.cache_clear()


@pytest.fixture(scope="session")
async def server_url(app: Any) -> AsyncIterator[str]:
    """The app on a real socket, for what an in-process client cannot show: streaming and WebSockets."""
    import uvicorn

    # The same limit as in the Dockerfile.
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_config=None, lifespan="off", ws_max_size=65536)
    server = uvicorn.Server(config)
    running = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    await running


@pytest.fixture
def run_jobs() -> Callable[[], Awaitable[int]]:
    """Run everything that is waiting in the queue, with the real worker."""
    from arq.worker import Worker

    from app.core import redis as queue
    from app.worker import WorkerSettings

    async def run() -> int:
        worker = Worker(
            functions=WorkerSettings.functions,
            redis_pool=queue._queue,
            job_serializer=queue.write_job,
            job_deserializer=queue.read_job,
            burst=True,
            poll_delay=0.01,
            handle_signals=False,
            keep_result=0,
        )
        await worker.async_run()
        assert worker.jobs_failed == 0
        return worker.jobs_complete

    return run
