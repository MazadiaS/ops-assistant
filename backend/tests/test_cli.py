"""The commands for whoever runs the assistant, and the invented company."""

import argparse
import re
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
from sqlalchemy import func, select

from app import cli
from app.core.config import get_settings
from app.core.db import system_session
from app.core.errors import Conflict, InvalidInput, ServiceUnavailable
from app.demo import data
from app.demo import seed as demo
from app.models import (
    ActivityLog,
    Client,
    Conversation,
    DocumentStatus,
    KnowledgeDocument,
    Message,
    Task,
    Team,
    ToolCall,
    User,
    WorkflowRun,
)
from app.models.workflow import RunStatus
from app.services import knowledge_service, rag_service
from app.services.storage import get_storage
from tests.conftest import Person, http_client
from tests.test_documents import WordEmbedder

PASSWORD = "a demo password"


@pytest.fixture(autouse=True)
def keep_connections(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The commands open and close their own connections; here they share those of the tests."""

    @asynccontextmanager
    async def already_open() -> AsyncIterator[None]:
        yield

    monkeypatch.setattr(cli, "_services", already_open)
    embedder = WordEmbedder()
    for module in (cli, demo, knowledge_service, rag_service):
        monkeypatch.setattr(module, "get_embedder", lambda: embedder)
    get_storage.cache_clear()
    yield
    get_storage.cache_clear()


async def sign_in(app: Any, email: str, password: str = PASSWORD) -> tuple[int, httpx.Response]:
    async with http_client(app) as browser:
        response = await browser.post("/api/v1/auth/login", json={"email": email, "password": password})
    return response.status_code, response


async def count(model: Any, *conditions: Any) -> int:
    async with system_session("test") as db:
        return await db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0


def options(**values: Any) -> argparse.Namespace:
    return argparse.Namespace(**{"no_history": False, "even_in_production": False, **values})


# --- The invented company ----------------------------------------------------


@pytest.fixture
def given_password(monkeypatch: pytest.MonkeyPatch) -> None:
    from pydantic import SecretStr

    monkeypatch.setattr(get_settings(), "demo_password", SecretStr(PASSWORD))


async def test_the_demo_company(app: Any, given_password: None, capsys: pytest.CaptureFixture[str]) -> None:
    await cli.seed_demo(options())
    shown = capsys.readouterr().out
    assert "Everything in it is invented" in shown
    assert "DEMO_PASSWORD from .env" in shown and PASSWORD not in shown
    for person in data.PEOPLE:
        assert (await sign_in(app, person.email))[0] == 200
        assert person.email.endswith(".example"), "an address that can belong to nobody"

    assert await count(KnowledgeDocument, KnowledgeDocument.status != DocumentStatus.READY) == 0
    assert await count(KnowledgeDocument) == len(data.DOCUMENTS)
    assert await count(WorkflowRun, WorkflowRun.status != RunStatus.SUCCEEDED) == 0
    for table in (Task, ActivityLog, Conversation, Message, ToolCall):
        assert await count(table) > 0
        assert await count(table, table.created_at > func.now()) == 0, "nothing comes from the future"
    # The overview and the audit log tell the same story.
    for status in ("succeeded", "failed", "declined"):
        logged = await count(ActivityLog, ActivityLog.action == f"tool.{status}")
        assert logged == await count(ToolCall, ToolCall.status == status), status
    # The next ticket gets a number that nobody has yet.
    async with system_session("test") as db:
        highest = await db.scalar(select(func.max(Task.number)))
        dana = await db.scalar(select(User).where(User.full_name == "Dana Whitfield"))
    assert dana is not None and highest is not None
    async with http_client(app) as browser:
        token = (await sign_in(app, "dana@fernhollow.example"))[1].json()["access_token"]
        browser.headers["Authorization"] = f"Bearer {token}"
        created = (await browser.post("/api/v1/tasks", json={"title": "Printer is offline"})).json()
        assert created["number"] > highest
        every = [(await browser.get(f"/api/v1{path}")).status_code for path in ("/tasks", "/clients", "/knowledge")]
        assert every == [200] * 3

    with pytest.raises(Conflict):
        await cli.seed_demo(options())


async def test_the_demo_company_without_a_past(given_password: None) -> None:
    await cli.seed_demo(options(no_history=True))
    assert await count(Task) > 0
    assert [await count(table) for table in (Conversation, WorkflowRun)] == [0, 0]


async def test_a_password_is_made_up_when_there_is_none(
    app: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(get_settings(), "demo_password", None)
    await cli.seed_demo(options(no_history=True))
    password = capsys.readouterr().out.rsplit(": ", 1)[1].strip()
    assert len(password) >= 12
    assert (await sign_in(app, "dana@fernhollow.example", password))[0] == 200


async def test_the_demo_company_is_not_for_production(given_password: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "environment", "production")
    with pytest.raises(InvalidInput, match="--even-in-production"):
        await cli.seed_demo(options())
    assert await count(User) == 0


async def test_nothing_is_written_when_the_model_cannot_be_loaded(
    given_password: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Offline(WordEmbedder):
        async def embed_query(self, text: str) -> list[float]:
            raise ConnectionError("huggingface.co cannot be reached")

    monkeypatch.setattr(demo, "get_embedder", Offline)
    with pytest.raises(ServiceUnavailable, match="nothing was created"):
        await cli.seed_demo(options())
    assert [await count(table) for table in (Team, User, Client)] == [0, 0, 0]


# --- The others --------------------------------------------------------------


async def test_the_first_administrator(app: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", "a good password")
    boss = argparse.Namespace(
        email="Boss@Company.example", name="The Boss", timezone="Europe/Berlin", job_title="", company="Our company"
    )
    await cli.create_admin(boss)
    code, response = await sign_in(app, "boss@company.example", "a good password")
    assert code == 200
    async with http_client(app) as browser:
        browser.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
        assert (await browser.get("/api/v1/auth/me")).json()["user"]["role"] == "admin"
    with pytest.raises(Conflict):
        await cli.create_admin(boss)
    wrong = argparse.Namespace(**{**vars(boss), "email": "second@company.example", "timezone": "Mars/Olympus"})
    with pytest.raises(InvalidInput):
        await cli.create_admin(wrong)
    assert await count(User) == 1


@pytest.mark.parametrize(
    ("typed", "problem"), [(["one password", "another password"], "different"), (EOFError(), "ADMIN_PASSWORD")]
)
def test_asking_for_a_password(typed: Any, problem: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)

    def answer(_: str) -> str:
        if isinstance(typed, Exception):
            raise typed
        return str(typed.pop(0))

    monkeypatch.setattr(cli.getpass, "getpass", answer)
    with pytest.raises(InvalidInput, match=problem):
        cli._ask_for_password()


def test_mistakes_are_explained_in_one_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ADMIN_PASSWORD", "short")
    monkeypatch.setattr(sys, "argv", ["cli", "create-admin", "--email", "boss@company.example", "--name", "The Boss"])
    monkeypatch.setattr(cli, "configure_logging", lambda *_: None)
    with pytest.raises(SystemExit) as end:
        cli.main()
    assert re.match(r"Error: .*at least 10 characters", str(end.value))
    assert "short" not in str(end.value), "a password does not belong on the screen"


async def test_reindex_queues_only_what_is_outdated(
    priya: Person, run_jobs: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    uploaded = await priya.post("/knowledge", files={"file": ("a.txt", b"The gate code changes every Monday.")})
    await run_jobs()
    url = f"/knowledge/{uploaded.json()['id']}"

    async def status() -> str:
        return str((await priya.get(url)).json()["status"])

    await cli.reindex(argparse.Namespace(all=False))
    assert await status() == "ready"
    assert "up to date" in capsys.readouterr().out
    await cli.reindex(argparse.Namespace(all=True))
    assert await status() == "queued"
    await run_jobs()
    assert await status() == "ready"


async def test_the_api_description_is_the_one_the_frontend_was_made_for(tmp_path: Path) -> None:
    await cli.openapi(argparse.Namespace(output=tmp_path / "openapi.json"))
    described = (tmp_path / "openapi.json").read_text()
    assert "/api/v1/chat" in described
    committed = Path(__file__).parents[2] / "frontend" / "types" / "openapi.json"
    if committed.exists():
        assert described == committed.read_text(), "run: npm run api:types"
