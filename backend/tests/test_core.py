"""What everything else stands on: errors, headers, logs, locks and settings."""

import asyncio
import json
import logging
import sys
import tomllib
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx2 as httpx
import pytest
import sentry_sdk

from app import __version__, healthcheck
from app.core import db, redis
from app.core.config import Settings, get_settings
from app.core.errors import Conflict
from app.core.logging import JsonFormatter, configure_logging, log_context
from app.core.monitoring import init_sentry
from tests.conftest import Person
from tests.helpers import refusal


def test_error_reports_contain_nothing_that_people_wrote() -> None:
    sent: list[str] = []

    class Capture(sentry_sdk.transport.Transport):
        def capture_envelope(self, envelope: Any) -> None:
            sent.append(json.dumps([item.payload.json for item in envelope.items], default=str))

    init_sentry("test", dsn="https://public@sentry.example/1", transport=Capture)
    try:
        # Put together at run time, because reports do include our source code.
        something_private = "-".join(["salary", "list"])
        logging.getLogger("app.test").warning("read %s", something_private)
        try:
            raise ValueError("boom")
        except ValueError:
            sentry_sdk.capture_exception()
    finally:
        sentry_sdk.get_client().close()
        sentry_sdk.init(dsn=None)
    report = "".join(sent)
    assert "boom" in report
    assert f"ops-assistant@{__version__}" in report, "or nobody knows which version has the problem"
    assert "salary-list" not in report
    assert '"vars"' not in report


def test_the_version_is_the_same_everywhere() -> None:
    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]
    assert project["version"] == __version__


async def test_a_lock_lasts_as_long_as_the_work_and_not_much_longer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(redis, "_LOCK_SECONDS", 1)
    key = uuid4().hex
    async with redis.exclusive(key, busy_message="Busy"):
        await asyncio.sleep(1.6)
        assert await redis.is_held(key)
        with pytest.raises(Conflict, match="Busy"):
            async with redis.exclusive(key, busy_message="Busy"):
                pass
    async with redis.exclusive(key, busy_message="Busy"):
        pass

    # A process that dies cannot give its lock back.
    monkeypatch.setattr(redis, "_keep", lambda *_: asyncio.sleep(60))
    async with redis.exclusive(key, busy_message="Busy"):
        await asyncio.sleep(1.2)
        async with redis.exclusive(key, busy_message="Busy"):
            pass


async def test_a_late_request_to_stop_does_not_hit_the_next_one() -> None:
    key = uuid4().hex
    reached: list[str] = []

    async def work(name: str, seconds: float) -> None:
        async with redis.exclusive(key, busy_message="Busy", stoppable=True):
            await asyncio.sleep(seconds)
            reached.append(name)

    first = asyncio.create_task(work("first", 5))
    while not await redis.is_held(key):
        await asyncio.sleep(0.01)
    await redis.request_stop(key)
    await redis.request_stop(key)
    with pytest.raises(asyncio.CancelledError):
        await first
    await redis.request_stop(key)  # nobody is there anymore
    await work("second", 0.3)
    assert reached == ["second"]


async def test_whoever_comes_back_takes_over(monkeypatch: pytest.MonkeyPatch) -> None:
    key = uuid4().hex

    async def hold(owner: str) -> None:
        async with redis.exclusive(key, busy_message="Busy", stoppable=True, owner=owner):
            await asyncio.sleep(5)

    left_behind = asyncio.create_task(hold("tab-1"))
    while not await redis.is_held(key):
        await asyncio.sleep(0.01)
    with pytest.raises(Conflict):
        async with redis.exclusive(key, busy_message="Busy", owner="tab-2", patience_seconds=0.3):
            pass
    assert not left_behind.done()
    async with redis.exclusive(key, busy_message="Busy", owner="tab-1", patience_seconds=3):
        assert left_behind.done()


async def test_responses_carry_a_request_id_and_safe_headers(anonymous: httpx.AsyncClient) -> None:
    response = await anonymous.get("/api/v1/nowhere", headers={"X-Request-ID": "abc12345"})
    assert response.status_code == 404
    assert response.headers["x-request-id"] == response.json()["error"]["request_id"] == "abc12345"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["cache-control"] == "no-store"
    forged = await anonymous.get("/api/v1/nowhere", headers={"X-Request-ID": "bad id\twith junk"})
    assert len(forged.headers["x-request-id"]) == 32


async def test_unexpected_errors_reveal_nothing_but_a_reference(
    dana: Person, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def explode(*_: Any, **__: Any) -> None:
        raise RuntimeError("password=hunter2")

    monkeypatch.setattr("app.services.client_service.list_clients", explode)
    formatter = JsonFormatter()
    logged: list[dict[str, Any]] = []
    monkeypatch.setattr(caplog.handler, "emit", lambda record: logged.append(json.loads(formatter.format(record))))

    response = await dana.get("/clients", headers={"X-Request-ID": "3f2a9c1e55aa66bb"})
    error = response.json()["error"]
    assert (response.status_code, error["code"]) == (500, "internal_error")
    assert "hunter2" not in response.text
    # With this, whoever looks after the assistant finds the entry in the log.
    assert error["message"] == "Something went wrong on our side. Please try again. Reference: 3f2a9c1e"
    assert error["request_id"] == response.headers["x-request-id"] == "3f2a9c1e55aa66bb"
    assert [entry["request_id"] for entry in logged if entry["message"] == "Unhandled error"] == ["3f2a9c1e55aa66bb"]
    assert (response.headers["cache-control"], response.headers["x-content-type-options"]) == ("no-store", "nosniff")


async def test_requests_that_are_too_large(
    dana: Person, anonymous: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    long = {"message": "x" * 1_100_000}
    assert refusal(await dana.post("/chat", json=long)) == (413, "too_large")

    async def endless() -> Any:
        for _ in range(3_000):
            yield b"x" * 1_024

    # Without an announced size the limit applies as well, while it is arriving.
    response = await anonymous.post(
        "/api/v1/auth/login", content=endless(), headers={"content-type": "application/json"}
    )
    assert refusal(response) == (413, "too_large")
    assert response.headers["connection"] == "close"
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    response = await dana.post("/knowledge", files={"file": ("a.txt", b"x" * 2_000_000)})
    assert refusal(response) == (413, "too_large")
    assert response.json()["error"]["message"] == "Files can be at most 1 MB."


def test_json_logs_carry_the_context() -> None:
    token = log_context.set({"request_id": "r1"})
    record = logging.LogRecord("app", logging.INFO, "f", 1, "hello %s", ("you",), None)
    record.status = 200
    entry = json.loads(JsonFormatter().format(record))
    log_context.reset(token)
    assert (entry["message"], entry["request_id"], entry["status"]) == ("hello you", "r1", 200)


def test_tickets_do_not_get_into_the_log(capsys: pytest.CaptureFixture[str]) -> None:
    """Uvicorn writes down the address of every WebSocket."""
    root = logging.getLogger()
    before = (root.handlers[:], root.level)
    configure_logging("INFO", "json")
    try:
        for name in ("uvicorn.error", "uvicorn"):
            logging.getLogger("uvicorn.error").info(
                '%s - "WebSocket %s" [accepted]', name, "/api/v1/live?ticket=SECRET"
            )
    finally:
        root.handlers, root.level = before[0], before[1]
    written = capsys.readouterr().out
    assert "/api/v1/live" in written and "[accepted]" in written
    assert "SECRET" not in written


# --- Health ------------------------------------------------------------------


async def test_health(anonymous: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert (await anonymous.get("/api/v1/health/live")).json() == {"status": "ok"}
    # Without a worker, workflows wait. That is no reason to take the assistant away from everybody.
    without = await anonymous.get("/api/v1/health/ready")
    assert (without.status_code, without.json()["checks"]["worker"]) == (200, "not running")
    await redis.get_redis().set(healthcheck.WORKER_HEARTBEAT_KEY, "1")
    assert (await anonymous.get("/api/v1/health/ready")).json()["checks"] == {
        "database": "ok",
        "redis": "ok",
        "worker": "ok",
    }

    def gone() -> Any:
        raise RuntimeError("no database at 10.0.0.7")

    monkeypatch.setattr("app.api.health.get_engine", gone)
    broken = await anonymous.get("/api/v1/health/ready")
    assert (broken.status_code, broken.json()["checks"]["database"]) == (503, "failed")
    assert "10.0.0.7" not in broken.text


def test_the_containers_ask_for_their_health(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def beats() -> bool:
        return True

    monkeypatch.setattr(healthcheck, "_worker", beats)
    monkeypatch.setattr(sys, "argv", ["healthcheck", "worker"])
    assert healthcheck.main() == 0

    def refuses() -> bool:
        raise ConnectionRefusedError("nobody there")

    monkeypatch.setattr(healthcheck, "_api", refuses)
    monkeypatch.setattr(sys, "argv", ["healthcheck", "api"])
    assert healthcheck.main() == 1
    assert "nobody there" in capsys.readouterr().err


async def test_the_application_does_not_own_its_database(monkeypatch: pytest.MonkeyPatch, database: Any) -> None:
    """The owner would be exempt from row-level security."""
    assert await db.rls_is_enforced()
    engine = db._engine
    try:
        db.init_engine(database.owner_url)
        assert not await db.rls_is_enforced()
        await db.get_engine().dispose()
    finally:
        db.init_engine(database.url)
        if engine:
            await engine.dispose()


# --- Settings ----------------------------------------------------------------

SAFE: dict[str, Any] = {
    "environment": "production",
    "secret_key": "x" * 40,
    "database_url": "postgresql+asyncpg://a@b/c",
    "cookie_secure": True,
    "public_url": "https://ops.example",
    "webhook_allow_private_hosts": False,
    "redis_url": "redis://:secret@redis:6379/0",
}


def test_production_accepts_safe_settings() -> None:
    assert Settings(_env_file=None, **SAFE).is_production


@pytest.mark.parametrize(
    "change",
    [
        {"cookie_secure": False},
        {"public_url": "http://ops.example"},
        {"webhook_allow_private_hosts": True},
        {"redis_url": "redis://redis:6379/0"},
        {"secret_key": "short"},
        {"storage_backend": "s3"},
        {"embedding_provider": "openai", "openai_api_key": None},
        {"voice_stt": "openai", "openai_api_key": None},
        {"voice_tts": "elevenlabs", "elevenlabs_api_key": None},
    ],
)
def test_settings_that_cannot_work_are_refused_at_the_start(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=r".+"):
        Settings(_env_file=None, **{**SAFE, **change})


def test_settings_keep_their_secrets_to_themselves() -> None:
    """When the start fails, the reason ends up in the log of the container."""
    secret = {
        "database_url": "postgresql+asyncpg://a:hidden@b/c",
        "migration_database_url": "postgresql+asyncpg://owner:hidden@b/c",
        "redis_url": "redis://:hidden@redis:6379/0",
    }
    assert "hidden" not in repr(Settings(_env_file=None, **{**SAFE, **secret}))
    for wrong in ({"secret_key": "hidden"}, {"cookie_secure": False}):
        with pytest.raises(ValueError, match=r"(?i)secret_key|cookie_secure") as problem:
            Settings(_env_file=None, **{**SAFE, **secret, **wrong})
        assert "hidden" not in str(problem.value)


async def test_what_the_database_could_not_store_or_count_is_refused(dana: Person, morgan: Person) -> None:
    task = (await dana.post("/tasks", json={"title": "Printer"})).json()
    far = {"offset": 10**30}
    refused = [
        await dana.post("/tasks", json={"title": "a\x00b"}),
        await dana.patch(f"/tasks/{task['id']}", json={"description": "a\x00b"}),
        await dana.post(f"/tasks/{task['id']}/comments", json={"body": "a\x00b"}),
        await dana.post("/chat", json={"message": "a\x00b"}),
        await dana.patch("/auth/me", json={"full_name": "a\x00b"}),
        await dana.get("/tasks", params={"q": "a\x00b"}),
        await dana.get("/clients/a%00b"),
        await morgan.get("/admin/audit", params=far),
        *[await dana.get(path, params=far) for path in ("/tasks", "/clients", "/knowledge", "/activity")],
        await dana.get("/chat/conversations", params=far),
    ]
    assert [answer.status_code for answer in refused] == [422] * len(refused)
    error = refused[0].json()["error"]
    assert error["message"] or error["details"]
    assert (await dana.get(f"/tasks/by-number/{10**30}")).status_code in (404, 422)


async def test_nobody_is_told_how_the_models_are_used() -> None:
    # ONNX Runtime reports to Microsoft, and decides about it in the moment in which it is loaded.
    look = "import app, os, sys; print('onnxruntime' in sys.modules, os.environ['ORT_DISABLE_TELEMETRY'])"
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-c", look, stdout=asyncio.subprocess.PIPE, env={"PATH": "/usr/bin:/bin"}
    )
    assert (await process.communicate())[0].split() == [b"False", b"1"]
