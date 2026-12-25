"""What the models cost, who is told to stop, and what administrators learn about it."""

import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx2 as httpx
import pytest
from sqlalchemy import select

from app.core.actor import Via
from app.core.db import system_session
from app.core.errors import RateLimited
from app.models import (
    Conversation,
    Message,
    MessageRole,
    ToolCall,
    ToolCallStatus,
    UsageEvent,
    UsageKind,
)
from app.models.activity import ActivityLog, LogKind
from app.services import usage_service
from app.services.llm import base
from app.services.llm.base import (
    Completed,
    ModelError,
    ModelEvent,
    ModelRequest,
    Restarted,
    Started,
    TextDelta,
    Usage,
    UserTurn,
)
from app.services.speech.base import SpeechError, SpeechTokens
from app.services.usage_service import Account
from tests.conftest import Make, Person
from tests.helpers import ScriptedModel, last, read_events, refusal, says, until

REQUEST = ModelRequest(
    model="claude-opus-5-6", system="Be brief.", turns=[UserTurn(("Hello " * 300,))], max_output_tokens=1_000
)
WAIT = object()


class Steps:
    """A model that does exactly what a test tells it. Its prices are those of Claude."""

    name = "anthropic"
    default_model = "claude-opus-5-6"

    def __init__(self, *steps: Any) -> None:
        self.steps = steps
        self.waiting = asyncio.Event()

    def offers(self, _: str) -> bool:
        return True

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        for step in self.steps:
            if step is WAIT:
                self.waiting.set()
                await asyncio.Event().wait()
            elif isinstance(step, Exception):
                raise step
            else:
                yield step


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[float], None]:
    now = [100.0]
    monkeypatch.setattr(usage_service, "monotonic", lambda: now[0])

    def forward(seconds: float) -> None:
        now[0] += seconds

    return forward


@pytest.fixture
def account(dana: Person) -> Account:
    return Account(dana.actor, "chat", None, 3)


async def spent() -> list[UsageEvent]:
    async with system_session("test") as db:
        return list(await db.scalars(select(UsageEvent).order_by(UsageEvent.created_at)))


async def break_off(model: Steps, account: Account, before: Callable[[], None] = lambda: None) -> UsageEvent:
    """Let the model work until it waits, then hang up."""

    async def read() -> None:
        async for _ in usage_service.stream(model, REQUEST, account):
            pass

    task = asyncio.create_task(read())
    await model.waiting.wait()
    before()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    return (await spent())[-1]


def finished(**usage: int) -> Completed:
    response = says("Hi", **usage)
    return Completed(base.ModelResponse(**{**_fields(response), "model": "claude-opus-5-6"}))


def _fields(response: base.ModelResponse) -> dict[str, Any]:
    return {name: getattr(response, name) for name in response.__slots__}


async def take_all(model: Steps, account: Account) -> None:
    async for _ in usage_service.stream(model, REQUEST, account):
        pass


# --- Language models ---------------------------------------------------------


async def test_a_finished_answer_costs_what_the_provider_says(account: Account, dana: Person) -> None:
    usage = {"input": 100, "cache_read": 1_000, "cache_write": 10, "output": 20}
    model = Steps(Started(Usage(input=100)), TextDelta("Hi"), finished(**usage))
    events = [event async for event in usage_service.stream(model, REQUEST, account)]
    assert events == list(model.steps), "nothing is lost on the way"
    [event] = await spent()
    assert (event.kind, event.provider, event.model, event.purpose) == (
        UsageKind.LLM,
        "anthropic",
        "claude-opus-5-6",
        "chat",
    )
    assert (event.user_id, event.config_version, event.error, event.priced) == (dana.id, 3, None, True)
    # 100 x $4 + 1,000 x $0.20 + 10 x $5 + 20 x $20, per million
    assert event.cost_micros == 400 + 200 + 50 + 400
    assert event.latency_ms is not None and event.first_result_ms is not None


async def test_an_answer_that_is_broken_off_has_its_price(clock: Callable[[float], None], account: Account) -> None:
    model = Steps(Started(Usage(input=5_000, cache_read=10_000)), TextDelta("Well"), WAIT)
    event = await break_off(model, account, before=lambda: clock(5))
    # What it has thought cannot be seen, only how long it took.
    assert event.output_tokens == 5 * usage_service._WRITTEN_PER_SECOND
    assert (event.error, event.input_tokens, event.cache_read_tokens) == ("interrupted", 5_000, 10_000)
    event = await break_off(Steps(Started(Usage(input=10)), WAIT), account, before=lambda: clock(500))
    assert event.output_tokens == REQUEST.max_output_tokens, "it cannot write more"


async def test_hanging_up_before_the_model_begins_is_not_free(account: Account) -> None:
    event = await break_off(Steps(WAIT), account)
    assert event.input_tokens == base.estimate(REQUEST) > 500


async def test_a_request_that_was_turned_down_costs_nothing(account: Account) -> None:
    with pytest.raises(ModelError):
        await take_all(Steps(ModelError("x", code="model_busy")), account)
    [event] = await spent()
    assert (event.cost_micros, event.input_tokens, event.error) == (0, 0, "model_busy")


async def test_an_error_in_the_middle_and_attempts_thrown_away(
    clock: Callable[[float], None], account: Account
) -> None:
    started = Started(Usage(input=100))
    with pytest.raises(ModelError):
        await take_all(Steps(started, ModelError("x", code="model_unreachable")), account)
    await take_all(Steps(started, Restarted(), started, finished(input=100, output=20)), account)
    broken, repeated = await spent()
    assert (broken.input_tokens, broken.error) == (100, "model_unreachable")
    assert (repeated.input_tokens, repeated.output_tokens, repeated.error) == (200, 20, None)


async def test_an_answer_does_not_fail_because_of_the_bookkeeping(
    dana: Person, model: ScriptedModel, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def broken(*_: Any) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(usage_service, "commit", broken)
    model.will("Here it is.")
    events = read_events(await dana.post("/chat", json={"message": "Hello"}))
    assert last(events, "run.finished") == {"status": "idle"}
    assert "usage not recorded" in caplog.text


# --- Speech ------------------------------------------------------------------


class Mouth:
    name = "openai"
    model = "gpt-realtime-2.1-mini"

    def __init__(self, *steps: Any) -> None:
        self.steps = steps

    async def speak(self, _: str) -> AsyncIterator[bytes | SpeechTokens]:
        for step in self.steps:
            if isinstance(step, Exception):
                raise step
            yield step

    async def close(self) -> None: ...


class Ears:
    name = "openai"
    model = "gpt-transcribe"

    async def transcribe(self, pcm: bytes, _: Any) -> str:
        if not pcm:
            raise SpeechError("nothing")
        return "Hello"

    async def close(self) -> None: ...


async def test_what_speech_costs(account: Account) -> None:
    one_minute = bytes(16_000 * 2 * 60)
    assert await usage_service.transcribe(Ears(), one_minute, [], account) == "Hello"
    with pytest.raises(SpeechError):
        await usage_service.transcribe(Ears(), b"", [], account)
    mouth = Mouth(b"ab", b"cd", SpeechTokens(90, 50, 10))
    assert [piece async for piece in usage_service.speak(mouth, "Hi.", account)] == [b"ab", b"cd"]
    with pytest.raises(SpeechError):
        _ = [piece async for piece in usage_service.speak(Mouth(SpeechError("no")), "Hi.", account)]
    begun = usage_service.speak(Mouth(b"ab", b"cd"), "A long text.", account)
    await anext(begun)
    await begun.aclose()  # type: ignore[attr-defined]
    heard, deaf, spoken, mute, broken_off = await spent()
    assert (heard.audio_ms, heard.cost_micros) == (60_000, 4_500)
    assert (deaf.cost_micros, deaf.error) == (0, "speech_failed")
    assert (spoken.characters, spoken.cost_micros) == (3, round(90 * 0.6 + 50 * 20 + 10 * 2.4))
    assert (mute.cost_micros, mute.error, mute.first_result_ms) == (0, "speech_failed", None)
    assert broken_off.error == "interrupted"


# --- Budgets -----------------------------------------------------------------


async def add(person: Person, micros: int, when: datetime | None = None, **values: Any) -> None:
    async with system_session("test") as db:
        fields = {"kind": UsageKind.LLM, "provider": "anthropic", "model": "claude-opus-5-6", "purpose": "chat"}
        event = UsageEvent(**{**fields, "user_id": person.id, "cost_micros": micros, "priced": True, **values})
        event.created_at = when or datetime.now(UTC)
        db.add(event)
        await db.commit()


async def is_refused(person: Person) -> bool:
    try:
        await usage_service.require_budget(person.actor)
    except RateLimited as exc:
        assert exc.code == "budget_used_up"
        return True
    return False


async def test_the_budget_of_the_month_is_for_everybody(dana: Person, renee: Person, morgan: Person) -> None:
    now = datetime.now(UTC)
    last_month = now.replace(day=1) - timedelta(days=1)
    await add(dana, 9_000_000)
    await add(dana, 500_000_000, last_month)
    assert not await is_refused(dana), "without a budget there is no limit"
    await morgan.patch("/admin/settings", json={"monthly_budget": 10})
    assert not await is_refused(dana)
    await add(renee, 1_000_000)
    assert await is_refused(dana) and await is_refused(renee)
    stats = (await morgan.get("/admin/stats", params={"days": 7})).json()
    assert stats["budget"] == {"monthly_budget": 10.0, "spent_this_month_micros": 10_000_000}


async def test_the_budget_of_a_person_counts_the_last_24_hours(dana: Person, renee: Person, morgan: Person) -> None:
    await morgan.patch("/admin/settings", json={"daily_budget_per_person": 1})
    now = datetime.now(UTC)
    await add(dana, 2_000_000, now - timedelta(hours=25))
    assert not await is_refused(dana)
    await add(dana, 2_000_000, now - timedelta(hours=23))
    assert await is_refused(dana)
    assert not await is_refused(renee), "what others spend does not count here"
    # Nobody gets a second budget by moving to where it is tomorrow already.
    for zone in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):
        assert (await dana.patch("/auth/me", json={"timezone": zone})).status_code == 200
        dana.user.timezone = zone
        assert await is_refused(dana), zone


async def test_a_question_is_refused_before_anything_happens(
    dana: Person, morgan: Person, model: ScriptedModel
) -> None:
    await morgan.patch("/admin/settings", json={"daily_budget_per_person": 0})
    response = await dana.post("/chat", json={"message": "Hello"})
    assert refusal(response) == (429, "budget_used_up")
    assert int(response.headers["retry-after"]) > 0
    assert model.requests == []
    assert (await dana.get("/chat/conversations")).json()["total"] == 0


async def test_nobody_gets_answers_for_free_by_hanging_up(
    dana: Person, morgan: Person, server_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The answer goes on without them. When the server stops it, it has its price."""
    from app.services.llm.factory import find_provider

    model = Steps(Started(Usage(input=600_000)), TextDelta("The first half "), WAIT)
    monkeypatch.setattr("app.services.llm.demo_provider.DemoProvider", lambda: model)
    find_provider.cache_clear()
    try:
        async with (
            httpx.AsyncClient(base_url=server_url, headers=dana.headers) as browser,
            browser.stream("POST", "/api/v1/chat", json={"message": "Tell me"}) as response,
        ):
            async for chunk in response.aiter_text():
                if "first half" in chunk:
                    break
        [conversation] = (await dana.get("/chat/conversations")).json()["items"]
        assert await spent() == []
        assert (await dana.post(f"/chat/conversations/{conversation['id']}/stop")).status_code == 204
        [event] = await until(spent)
        assert (event.input_tokens, event.error) == (600_000, "interrupted")
        assert event.cost_micros >= 600_000 * 4
    finally:
        find_provider.cache_clear()


# --- Numbers for administrators ----------------------------------------------


async def talk(person: Person, when: datetime, *, rating: int | None = None, version: int = 1, **values: Any) -> None:
    """A question and its answer, as they are stored."""
    async with system_session("test") as db:
        conversation = Conversation(id=uuid4(), user_id=person.id, title="x", channel=Via.CHAT)
        db.add(conversation)
        await db.flush()
        question = Message(
            conversation_id=conversation.id, seq=1, role=MessageRole.USER, via=Via.CHAT, text="?", content=[]
        )
        answer = Message(
            conversation_id=conversation.id,
            seq=2,
            role=MessageRole.ASSISTANT,
            via=Via.CHAT,
            text="!",
            content=[],
            stop_reason="end",
            rating=rating,
            config_version=version,
            **values,
        )
        db.add_all([question, answer])
        await db.flush()
        for number, status in enumerate((ToolCallStatus.SUCCEEDED, ToolCallStatus.FAILED, ToolCallStatus.DECLINED)):
            db.add(
                ToolCall(
                    conversation_id=conversation.id,
                    message_id=answer.id,
                    position=number,
                    provider_call_id=f"c{number}",
                    tool_name="search_tasks",
                    input={},
                    label="x",
                    status=status,
                    permission="auto",
                    duration_ms=10 * (number + 1),
                    created_at=when,
                    decided_at=when if status is ToolCallStatus.DECLINED else None,
                )
            )
        for row in (conversation, question, answer):
            row.created_at = when
        conversation.last_message_at = when
        await db.commit()


async def test_statistics(morgan: Person, dana: Person, renee: Person) -> None:
    now = datetime.now(UTC)
    yesterday, long_ago = now - timedelta(days=1), now - timedelta(days=9)
    timings = {"first_text_ms": 400, "run_ms": 2_000, "first_audio_ms": 900}
    await talk(dana, now, rating=1, timings=timings, cost_micros=70)
    await talk(dana, yesterday, rating=-1, timings={"first_text_ms": 600, "run_ms": 4_000}, version=2, cost_micros=30)
    await talk(renee, long_ago, rating=1)
    await add(dana, 300, now, input_tokens=10, output_tokens=5)
    await add(dana, 200, yesterday, purpose="voice", kind=UsageKind.STT, provider="openai", model="gpt-transcribe")
    await add(dana, 0, yesterday, error="model_busy")
    await add(renee, 50, yesterday, purpose="sandbox", model="unheard-of", priced=False)
    await add(renee, 1_000, long_ago)

    stats = (await morgan.get("/admin/stats", params={"days": 7})).json()
    assert (date.fromisoformat(stats["until"]) - date.fromisoformat(stats["since"])).days == 6
    totals = stats["totals"]
    assert (totals["cost_micros"], totals["questions"], totals["conversations"], totals["people"]) == (550, 2, 2, 2)
    assert (totals["tool_calls"], totals["failed_tool_calls"]) == (6, 2)
    assert (totals["model_calls"], totals["failed_model_calls"], totals["has_unknown_prices"]) == (4, 1, True)
    assert (totals["good_ratings"], totals["bad_ratings"]) == (1, 1)
    before = stats["before"]
    assert (before["cost_micros"], before["questions"], before["good_ratings"]) == (1_000, 1, 1)
    assert stats["latency"]["first_text_median"] == 500
    assert (stats["latency"]["answer_median"], stats["latency"]["voice_median"]) == (3_000, 900)

    assert len(stats["days"]) == 7, "days without anything are there, too"
    assert sum(day["chat_cost_micros"] for day in stats["days"]) == 300
    assert sum(day["voice_cost_micros"] for day in stats["days"]) == 200
    assert sum(day["other_cost_micros"] for day in stats["days"]) == 50
    assert [(row["user"]["full_name"], row["questions"], row["cost_micros"]) for row in stats["people"]] == [
        ("Dana Whitfield", 2, 500),
        ("Renee Castillo", 0, 50),
    ]
    assert {(row["model"], row["calls"], row["failed"], row["priced"]) for row in stats["models"]} == {
        ("claude-opus-5-6", 2, 1, True),
        ("gpt-transcribe", 1, 0, True),
        ("unheard-of", 1, 0, False),
    }
    [tool] = stats["tools"]
    assert (tool["calls"], tool["succeeded"], tool["failed"], tool["declined"], tool["approved"]) == (6, 2, 2, 2, 0)
    versions = {(row["version"], row["answers"], row["good_ratings"], row["bad_ratings"]) for row in stats["versions"]}
    assert versions == {(1, 1, 1, 0), (2, 1, 0, 1)}

    async def found(**filters: Any) -> int:
        return (await morgan.get("/admin/conversations", params=filters)).json()["total"]

    # The lists that the numbers lead to are about the same days.
    assert [await found(days=7), await found(days=1), await found()] == [2, 1, 3]
    assert [await found(days=7, badly_rated=True), await found(days=1, badly_rated=True)] == [1, 0]
    tool = stats["tools"][0]["name"]
    assert [await found(days=7, tool=tool), await found(days=1, tool=tool), await found(tool=tool)] == [2, 1, 3]


async def test_the_audit_log_counts_the_same_days(morgan: Person) -> None:
    now = datetime.now(UTC)
    async with system_session("test") as db:
        for age, summary in ((0, "Today"), (6, "Six days ago"), (7, "Seven days ago")):
            db.add(
                ActivityLog(
                    kind=LogKind.AUDIT,
                    via=Via.SYSTEM,
                    actor_name="Test",
                    action="settings.updated",
                    summary=summary,
                    created_at=now - timedelta(days=age),
                )
            )
        await db.commit()

    async def found(**filters: Any) -> list[str]:
        listed = (await morgan.get("/admin/audit", params={"action": "settings", **filters})).json()
        return [row["summary"] for row in listed["items"]]

    assert await found(days=1) == ["Today"]
    assert await found(days=7) == ["Today", "Six days ago"]
    assert await found() == ["Today", "Six days ago", "Seven days ago"]
    assert refusal(await morgan.get("/admin/audit", params={"days": 0})) == (422, "invalid_input")


async def test_statistics_of_an_empty_installation(morgan: Person) -> None:
    stats = (await morgan.get("/admin/stats", params={"days": 365})).json()
    assert len(stats["days"]) == 365
    assert stats["totals"]["questions"] == 0
    assert stats["latency"]["answer_median"] is None
    assert refusal(await morgan.get("/admin/stats", params={"days": 0})) == (422, "invalid_input")


async def test_every_day_is_counted_once_also_when_the_clocks_change(
    make_person: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In New York the 1st of November 2026 has 25 hours."""
    from app.core.actor import Role
    from app.services import stats_service

    admin = await make_person("Nora Lindgren", Role.ADMIN, timezone="America/New_York")
    moments = [datetime(2026, 11, day, hour, 30, tzinfo=UTC) for day in (1, 2) for hour in (3, 4, 5, 6, 23)]
    for moment in moments:
        await add(admin, 1, moment)

    class Then(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return datetime(2026, 11, 3, 12, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(stats_service, "datetime", Then)
    days = (await admin.get("/admin/stats", params={"days": 4})).json()["days"]
    counted = {day["day"]: day["chat_cost_micros"] for day in days}
    # 03:30 UTC on November 1 is still October 31 in New York, and 04:30 on November 2 is November 1.
    assert counted == {"2026-10-31": 1, "2026-11-01": 6, "2026-11-02": 3, "2026-11-03": 0}


# --- Clearing out ------------------------------------------------------------


async def test_old_things_are_cleared_out(
    dana: Person, renee: Person, morgan: Person, model: ScriptedModel, owner: Any
) -> None:
    from app.services import housekeeping

    model.will("One", "Two", "Three")
    ids = []
    for question in ("Old", "Old but pinned", "New"):
        events = read_events(await dana.post("/chat", json={"message": question}))
        ids.append(events[0][1]["conversation"]["id"])
    await dana.patch(f"/chat/conversations/{ids[1]}", json={"pinned": True})
    old = "UPDATE conversations SET last_message_at = now() - interval '40 days' WHERE title LIKE 'Old%'"
    await owner.execute(old)
    await owner.execute("UPDATE refresh_tokens SET expires_at = now() - interval '2 days' WHERE user_id = $1", renee.id)

    async def titles() -> set[str]:
        return {row["title"] for row in (await dana.get("/chat/conversations")).json()["items"]}

    await housekeeping.run()
    assert await titles() == {"Old", "Old but pinned", "New"}, "nothing is deleted unless somebody has asked for it"
    assert await owner.fetchval("SELECT count(*) FROM refresh_tokens WHERE user_id = $1", renee.id) == 0
    await morgan.patch("/admin/settings", json={"keep_conversations_days": 30})
    await housekeeping.run()
    assert await titles() == {"Old but pinned", "New"}
    assert len(await spent()) == 3, "what it has cost stays"
