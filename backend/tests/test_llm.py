"""The two model adapters, against recorded shapes of the providers' event streams."""

import asyncio
import json
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any

import anthropic
import httpx2 as httpx
import openai
import pytest
from pydantic import SecretStr

from app.core.config import ModelPrice, Settings, get_settings
from app.services import pricing
from app.services.embeddings import OpenAIEmbedder
from app.services.llm import base, factory
from app.services.llm.anthropic_provider import AnthropicProvider
from app.services.llm.base import (
    AssistantTurn,
    Completed,
    ModelError,
    ModelEvent,
    ModelRequest,
    ModelResponse,
    Note,
    Provider,
    Restarted,
    Started,
    Stop,
    TextDelta,
    ToolCall,
    ToolCallStarted,
    ToolResult,
    ToolResultsTurn,
    ToolSpec,
    Usage,
    UserTurn,
)
from app.services.llm.openai_provider import OpenAIProvider

TOOL = ToolSpec("search_tasks", "Lists tasks.", {"type": "object", "properties": {"q": {"type": "string"}}})


class Api:
    """Plays one prepared answer per request and keeps the requests."""

    def __init__(self) -> None:
        self.answers: list[httpx.Response | Callable[[], httpx.Response]] = []
        self.requests: list[dict[str, Any]] = []
        self.headers: list[httpx.Headers] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        self.headers.append(request.headers)
        answer = self.answers.pop(0)
        return answer if isinstance(answer, httpx.Response) else answer()

    def stream(self, events: Iterable[dict[str, Any]]) -> None:
        headers = {"content-type": "text/event-stream"}
        self.answers.append(httpx.Response(200, text=as_stream(events), headers=headers))


def as_stream(events: Iterable[dict[str, Any]]) -> str:
    return "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events)


def request(*turns: base.Turn, **changes: Any) -> ModelRequest:
    values: dict[str, Any] = {
        "model": "claude-opus-5-6",
        "system": "Be brief.",
        "tools": [TOOL],
        "max_output_tokens": 1000,
    }
    return ModelRequest(turns=turns or [UserTurn(("Hi",))], **(values | changes))


async def run(provider: Provider, asked: ModelRequest) -> tuple[list[ModelEvent], ModelResponse]:
    first, *events, last = [event async for event in provider.stream(asked)]
    assert isinstance(first, Started), "without it, an answer that is broken off would be free"
    assert first.usage.input > 0
    assert isinstance(last, Completed)
    return events, last.response


def turn_of(provider: Provider, asked: ModelRequest, response: ModelResponse) -> AssistantTurn:
    fingerprint = base.fingerprint(provider.name, asked)
    return AssistantTurn(provider.name, fingerprint, response.content, response.text, response.tool_calls)


# --- Claude ------------------------------------------------------------------


@pytest.fixture
def claude(monkeypatch: pytest.MonkeyPatch) -> tuple[AnthropicProvider, Api]:
    settings = get_settings()
    monkeypatch.setattr(settings, "anthropic_api_key", SecretStr("test-key"))
    monkeypatch.setattr(settings, "anthropic_base_url", None)
    provider, api = AnthropicProvider(settings), Api()
    client = anthropic.DefaultAsyncHttpxClient(transport=httpx.MockTransport(api.handle))
    provider._client = provider._client.copy(http_client=client, max_retries=0)
    return provider, api


def claude_events(
    blocks: list[dict[str, Any]], stop: str = "end_turn", model: str = "claude-opus-5-6"
) -> list[dict[str, Any]]:
    """The event stream for a finished message, cut into small pieces like the real one."""
    usage = {
        "input_tokens": 10,
        "cache_read_input_tokens": 600,
        "cache_creation_input_tokens": 50,
        "output_tokens": 1,
    }
    message = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": usage,
    }
    events: list[dict[str, Any]] = [{"type": "message_start", "message": message}]
    for index, block in enumerate(blocks):
        start, deltas = dict(block), []
        if block["type"] == "text":
            start["text"] = ""
            deltas = [{"type": "text_delta", "text": word} for word in block["text"].split("~")]
        elif block["type"] == "thinking":
            start |= {"thinking": "", "signature": ""}
            deltas = [
                {"type": "thinking_delta", "thinking": block["thinking"]},
                {"type": "signature_delta", "signature": block["signature"]},
            ]
        elif block["type"] == "tool_use":
            raw = block["input"] if isinstance(block["input"], str) else json.dumps(block["input"])
            start["input"] = {}
            deltas = [{"type": "input_json_delta", "partial_json": raw[at : at + 7]} for at in range(0, len(raw), 7)]
        events.append({"type": "content_block_start", "index": index, "content_block": start})
        events += [{"type": "content_block_delta", "index": index, "delta": delta} for delta in deltas]
        events.append({"type": "content_block_stop", "index": index})
    delta = {"stop_reason": stop, "stop_sequence": None}
    events.append({"type": "message_delta", "delta": delta, "usage": {**usage, "output_tokens": 42}})
    events.append({"type": "message_stop"})
    return events


THINKING = {"type": "thinking", "thinking": "", "signature": "sig-1"}
NOTE = {"type": "thinking", "thinking": "Two tasks match.", "signature": "sig-2"}
CALL = {"type": "tool_use", "id": "toolu_1", "name": "search_tasks", "input": {"z": 1, "q": "vpn", "a": [1, {"b": 2}]}}


async def test_claude_streams_text_notes_and_tool_calls(claude: tuple[AnthropicProvider, Api]) -> None:
    provider, api = claude
    api.stream(claude_events([THINKING, {"type": "text", "text": "Let me ~look."}, NOTE, CALL], "tool_use"))
    events, response = await run(provider, request())
    assert events == [
        TextDelta("Let me "),
        TextDelta("look."),
        Note("Two tasks match."),
        ToolCallStarted("search_tasks"),
    ]
    assert response.tool_calls == (ToolCall("toolu_1", "search_tasks", CALL["input"]),)
    assert response.stop is Stop.TOOL_USE
    assert response.usage == Usage(input=10, cache_read=600, cache_write=50, output=42)
    assert response.usage.context == 702

    sent = api.requests[0]
    assert sent["model"] == "claude-opus-5-6"
    assert sent["thinking"] == {"type": "adaptive", "display": "updates"}
    assert sent["output_config"] == {"effort": "medium"}
    assert sent["fallbacks"] == "default"
    assert sent["tools"][0]["eager_input_streaming"] is True
    assert "cache_control" not in json.dumps(sent)
    assert {"temperature", "top_p", "top_k"}.isdisjoint(sent)
    assert "server-side-fallback" in api.headers[0]["anthropic-beta"]


async def test_older_models_are_not_sent_what_they_do_not_know(claude: tuple[AnthropicProvider, Api]) -> None:
    provider, api = claude
    for model in ("claude-haiku-5-5", "claude-opus-5", "claude-sonnet-5-6"):
        api.stream(claude_events([{"type": "text", "text": "Ok"}], model=model))
        await run(provider, request(model=model, effort="high", allow_tools=False))
    haiku, opus, sonnet = api.requests
    assert "fallbacks" not in haiku and haiku["thinking"] == {"type": "adaptive"}
    assert (opus["fallbacks"], opus["thinking"]) == ("default", {"type": "adaptive"})
    assert (sonnet["fallbacks"], sonnet["thinking"]["display"]) == ("default", "updates")
    assert sonnet["output_config"] == {"effort": "high"}
    # The tools are still described, because the history is full of them. They just cannot be called.
    assert sonnet["tools"] and sonnet["tool_choice"] == {"type": "none"}


async def test_claude_gets_its_own_turns_back_unchanged(claude: tuple[AnthropicProvider, Api]) -> None:
    provider, api = claude
    first = request(cache_history=True)
    api.stream(claude_events([THINKING, NOTE, CALL], "tool_use"))
    _, response = await run(provider, first)

    results = ToolResultsTurn((ToolResult("toolu_1", "None found"), ToolResult("toolu_2", "Broken", is_error=True)))
    # Through JSON and back, as the database does it.
    turn = turn_of(provider, first, response)
    turn = AssistantTurn(turn.provider, turn.fingerprint, json.loads(json.dumps(turn.content)), turn.text)
    api.stream(claude_events([{"type": "text", "text": "None."}]))
    await run(provider, request(*first.turns, turn, results, cache_history=True))

    before, after = api.requests
    sent_back = after["messages"][1]["content"]
    assert sent_back == [THINKING, NOTE, CALL]
    # Reasoning is tied to the exact input, including the order of its keys.
    assert json.dumps(sent_back[2]["input"]) == json.dumps(CALL["input"])
    assert after["messages"][2]["content"] == [
        {"type": "tool_result", "tool_use_id": "toolu_1", "content": "None found"},
        {"type": "tool_result", "tool_use_id": "toolu_2", "content": "Broken", "is_error": True},
    ]
    # Everything sent before is sent again byte for byte; otherwise nothing is cached.
    for part in ("system", "tools"):
        assert json.dumps(before[part]) == json.dumps(after[part])
    assert json.dumps(before["messages"]) == json.dumps(after["messages"][:1])
    assert after["cache_control"] == {"type": "ephemeral"}


async def test_reasoning_is_dropped_when_the_setup_has_changed(claude: tuple[AnthropicProvider, Api]) -> None:
    provider, api = claude
    old = AssistantTurn("anthropic", "other", [THINKING, CALL], "", (ToolCall("toolu_1", "search_tasks", {}),))
    only_thoughts = AssistantTurn("anthropic", "other", [THINKING], "")
    foreign_call = ToolCall("call_9", "search_tasks", {"q": "x"})
    foreign = AssistantTurn("openai", "x", [{"type": "message"}], "Looking.", (foreign_call,))
    api.stream(claude_events([{"type": "text", "text": "Ok"}]))
    await run(provider, request(UserTurn(("Hi",)), old, only_thoughts, foreign, UserTurn(("Go on",))))
    contents = [message["content"] for message in api.requests[0]["messages"]]
    assert contents[1] == [CALL]
    assert contents[2] == [{"type": "text", "text": "(no answer)"}]
    assert contents[3] == [
        {"type": "text", "text": "Looking."},
        {"type": "tool_use", "id": "call_9", "name": "search_tasks", "input": {"q": "x"}},
    ]


async def test_when_another_model_takes_over_only_its_part_keeps_reasoning_and_calls(
    claude: tuple[AnthropicProvider, Api],
) -> None:
    provider, api = claude
    switch = {"type": "fallback", "from": {"model": "claude-opus-5-6"}, "to": {"model": "claude-opus-4-8"}}
    cut_off = {"type": "tool_use", "id": "toolu_0", "name": "search_tasks", "input": {}}
    second_thought = {**THINKING, "signature": "sig-3"}
    text = {"type": "text", "text": "First part."}
    api.stream(claude_events([THINKING, text, cut_off, switch, second_thought, CALL], "tool_use"))
    _, response = await run(provider, request())
    assert [block["type"] for block in response.content] == ["text", "fallback", "thinking", "tool_use"]
    assert response.content[2]["signature"] == "sig-3"
    assert [call.id for call in response.tool_calls] == ["toolu_1"]


@pytest.mark.parametrize(
    ("reason", "stop"),
    [
        ("refusal", Stop.REFUSAL),
        ("schema_enforcement_failed", Stop.FAILED),
        ("something_new", Stop.FAILED),
        ("max_tokens", Stop.MAX_TOKENS),
        ("pause_turn", Stop.PAUSED),
    ],
)
async def test_calls_run_only_when_claude_stopped_for_them(
    claude: tuple[AnthropicProvider, Api], reason: str, stop: Stop
) -> None:
    provider, api = claude
    api.stream(claude_events([{"type": "text", "text": "Partly"}, CALL], reason))
    _, response = await run(provider, request())
    assert response.stop is stop
    assert response.tool_calls == ()
    assert "tool_use" not in [block["type"] for block in response.content]
    assert response.text == ("" if stop in (Stop.REFUSAL, Stop.FAILED) else "Partly")


async def test_claude_is_asked_again_when_a_tool_input_is_not_json(claude: tuple[AnthropicProvider, Api]) -> None:
    provider, api = claude
    api.stream(claude_events([{**CALL, "input": '{"q": nonsense}'}], "tool_use"))
    api.stream(claude_events([CALL], "tool_use"))
    events, response = await run(provider, request())
    assert Restarted() in events
    assert len(response.tool_calls) == 1
    for _ in range(3):
        api.stream(claude_events([{**CALL, "input": '{"q": nonsense}'}], "tool_use"))
    with pytest.raises(ModelError) as failure:
        await run(provider, request())
    assert failure.value.code == "bad_tool_input"


def claude_error(status: int, kind: str, message: str = "Details") -> httpx.Response:
    return httpx.Response(status, json={"type": "error", "error": {"type": kind, "message": message}})


@pytest.mark.parametrize(
    ("answer", "code", "retryable"),
    [
        (claude_error(429, "rate_limit_error"), "model_busy", True),
        (claude_error(529, "overloaded_error"), "model_busy", True),
        (claude_error(500, "api_error"), "model_unreachable", True),
        (claude_error(401, "authentication_error"), "model_access", False),
        (claude_error(400, "invalid_request_error", "Your credit balance is too low"), "no_credit", False),
        (claude_error(400, "invalid_request_error"), "model_error", False),
    ],
)
async def test_claude_errors_are_explained_without_details(
    claude: tuple[AnthropicProvider, Api], answer: httpx.Response, code: str, retryable: bool
) -> None:
    provider, api = claude
    api.answers.append(answer)
    with pytest.raises(ModelError) as failure:
        await run(provider, request())
    assert (failure.value.code, failure.value.retryable) == (code, retryable)
    assert "Details" not in failure.value.message


async def test_an_error_in_the_middle_of_the_stream(claude: tuple[AnthropicProvider, Api]) -> None:
    provider, api = claude
    events = claude_events([{"type": "text", "text": "Half an ans"}])[:3]
    api.stream([*events, {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}])
    with pytest.raises(ModelError) as failure:
        await run(provider, request())
    assert failure.value.code == "model_busy"


async def test_claude_unreachable(claude: tuple[AnthropicProvider, Api]) -> None:
    provider, api = claude

    def offline() -> httpx.Response:
        raise httpx.ConnectError("no route")

    api.answers.append(offline)
    with pytest.raises(ModelError) as failure:
        await run(provider, request())
    assert failure.value.code == "model_unreachable"


# --- OpenAI ------------------------------------------------------------------


@pytest.fixture
def gpt(monkeypatch: pytest.MonkeyPatch) -> tuple[OpenAIProvider, Api]:
    settings = get_settings()
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("test-key"))
    monkeypatch.setattr(settings, "openai_base_url", None)
    provider, api = OpenAIProvider(settings), Api()
    client = openai.DefaultAsyncHttpxClient(transport=httpx.MockTransport(api.handle))
    provider._client = provider._client.copy(http_client=client, max_retries=0)
    return provider, api


REASONING = {"id": "rs_1", "type": "reasoning", "summary": [], "encrypted_content": "gAAA"}
MESSAGE = {
    "id": "msg_1",
    "type": "message",
    "role": "assistant",
    "status": "completed",
    "content": [{"type": "output_text", "text": "Let me look.", "annotations": []}],
}
FUNCTION_CALL = {
    "id": "fc_1",
    "type": "function_call",
    "status": "completed",
    "call_id": "call_1",
    "name": "search_tasks",
    "arguments": '{"q":"vpn"}',
}


def gpt_events(items: list[dict[str, Any]], status: str = "completed", **extra: Any) -> list[dict[str, Any]]:
    response = {
        "id": "resp_1",
        "object": "response",
        "created_at": 1,
        "model": "gpt-6.3-astra",
        "status": status,
        "output": items,
        "error": None,
        "incomplete_details": None,
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": 700,
            "input_tokens_details": {"cached_tokens": 600},
            "output_tokens": 30,
            "output_tokens_details": {"reasoning_tokens": 10},
            "total_tokens": 730,
        },
        **extra,
    }
    events: list[dict[str, Any]] = [{"type": "response.created", "response": {**response, "output": []}}]
    for index, item in enumerate(items):
        events.append({"type": "response.output_item.added", "output_index": index, "item": item})
        if item["type"] == "message":
            place = {"item_id": item["id"], "output_index": index, "content_index": 0, "logprobs": []}
            events += [
                {"type": "response.output_text.delta", **place, "delta": part.get("text", "")}
                for part in item["content"]
            ]
    events.append({"type": f"response.{status}", "response": response})
    return [{**event, "sequence_number": number} for number, event in enumerate(events)]


async def test_gpt_round_trip(gpt: tuple[OpenAIProvider, Api]) -> None:
    provider, api = gpt
    first = request()
    api.stream(gpt_events([REASONING, MESSAGE, FUNCTION_CALL]))
    events, response = await run(provider, first)
    assert events == [TextDelta("Let me look."), ToolCallStarted("search_tasks")]
    assert response.tool_calls == (ToolCall("call_1", "search_tasks", {"q": "vpn"}),)
    assert response.stop is Stop.TOOL_USE
    assert response.usage == Usage(input=100, cache_read=600, output=30)

    api.stream(gpt_events([MESSAGE]))
    results = ToolResultsTurn((ToolResult("call_1", "None found", is_error=True),))
    await run(provider, request(*first.turns, turn_of(provider, first, response), results))
    sent = api.requests[1]
    assert sent["input"][1:4] == [REASONING, MESSAGE, FUNCTION_CALL]
    assert sent["input"][4] == {"type": "function_call_output", "call_id": "call_1", "output": "ERROR: None found"}
    assert (sent["store"], sent["include"]) == (False, ["reasoning.encrypted_content"])
    assert sent["tools"][0]["name"] == "search_tasks"


async def test_gpt_continues_a_conversation_started_by_claude(gpt: tuple[OpenAIProvider, Api]) -> None:
    provider, api = gpt
    api.stream(gpt_events([MESSAGE]))
    call = ToolCall("toolu_1", "search_tasks", {"q": "Договор"})
    await run(provider, request(UserTurn(("Hi",)), AssistantTurn("anthropic", "x", [THINKING], "Looking.", (call,))))
    assert api.requests[0]["input"][1:] == [
        {"role": "assistant", "content": "Looking."},
        {"type": "function_call", "call_id": "toolu_1", "name": "search_tasks", "arguments": '{"q": "Договор"}'},
    ]


async def test_gpt_stops(gpt: tuple[OpenAIProvider, Api]) -> None:
    provider, api = gpt
    refusal = {**MESSAGE, "content": [{"type": "refusal", "refusal": "No."}]}
    api.stream(gpt_events([refusal]))
    assert (await run(provider, request()))[1].stop is Stop.REFUSAL
    api.stream(gpt_events([MESSAGE, FUNCTION_CALL], "incomplete", incomplete_details={"reason": "max_output_tokens"}))
    _, response = await run(provider, request())
    assert (response.stop, response.tool_calls, response.text) == (Stop.MAX_TOKENS, (), "Let me look.")
    api.stream(gpt_events([{**FUNCTION_CALL, "arguments": "{broken"}]))
    assert (await run(provider, request()))[1].tool_calls[0].input == "{broken", "the validation will reject it"


async def test_gpt_errors(gpt: tuple[OpenAIProvider, Api]) -> None:
    provider, api = gpt
    failed = {"error": {"code": "server_error", "message": "Internals"}}
    api.stream(gpt_events([], "failed", **failed))
    api.answers.append(httpx.Response(429, json={"error": {"code": "insufficient_quota", "message": "x"}}))
    api.answers.append(httpx.Response(401, json={"error": {"code": "invalid_api_key", "message": "x"}}))
    api.stream([])
    codes = []
    for _ in range(4):
        with pytest.raises(ModelError) as failure:
            await run(provider, request())
        assert "Internals" not in failure.value.message
        codes.append(failure.value.code)
    assert codes == ["model_busy", "no_credit", "model_access", "model_unreachable"]


async def test_gpt_thoughts_without_an_answer_are_not_sent_back(gpt: tuple[OpenAIProvider, Api]) -> None:
    provider, api = gpt
    first = request()
    cut_off = {"incomplete_details": {"reason": "max_output_tokens"}}
    for items, kept in (([REASONING], []), ([REASONING, MESSAGE, REASONING], [REASONING, MESSAGE])):
        api.stream(gpt_events(items, "incomplete", **cut_off))
        _, response = await run(provider, first)
        assert (response.stop, response.content) == (Stop.MAX_TOKENS, kept)


async def test_an_empty_address_in_the_environment_means_openai(monkeypatch: pytest.MonkeyPatch) -> None:
    """Docker Compose passes OPENAI_BASE_URL on as an empty text if nobody has set it."""
    monkeypatch.setenv("OPENAI_BASE_URL", "")
    settings = get_settings()
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("test-key"))
    monkeypatch.setattr(settings, "openai_base_url", Settings(openai_base_url="").openai_base_url)
    assert str(OpenAIProvider(settings)._client.base_url) == "https://api.openai.com/v1/"
    assert str(OpenAIEmbedder()._client.base_url) == "https://api.openai.com/v1/"
    # Written out, perhaps with another ending, it is still OpenAI.
    monkeypatch.setattr(settings, "openai_base_url", "https://api.openai.com/v1/")
    assert OpenAIProvider(settings)._params(request())["store"] is False


async def test_a_server_of_ones_own(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ollama, vLLM or another server with the same interface. Not every one of them knows what effort is."""
    settings = get_settings()
    monkeypatch.setattr(settings, "openai_api_key", None)
    monkeypatch.setattr(settings, "openai_base_url", "http://localhost:11434/v1")
    provider, api = OpenAIProvider(settings), Api()
    client = openai.DefaultAsyncHttpxClient(transport=httpx.MockTransport(api.handle))
    provider._client = provider._client.copy(http_client=client, max_retries=0)
    assert provider.name == "self-hosted"
    assert provider.offers("claude-like-model")
    refused = {"error": {"message": "this model does not support thinking", "type": "invalid_request_error"}}
    api.answers.append(httpx.Response(400, json=refused))
    api.stream(gpt_events([MESSAGE]))
    api.stream(gpt_events([MESSAGE]))
    for _ in range(2):
        await run(provider, request(model="qwen3.5:9b"))
    assert ["reasoning" in sent for sent in api.requests] == [True, False, False], "it is asked only once"
    assert {"store", "include"}.isdisjoint(api.requests[0])


async def test_a_server_of_ones_own_may_load_the_model_first(monkeypatch: pytest.MonkeyPatch) -> None:
    """With 20 GB on a slow disk that takes minutes. If we gave up and asked again, it would begin again."""
    asked = 0

    async def loads_slowly(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal asked
        asked += 1
        await asyncio.sleep(0.4)
        writer.write(b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\nconnection: close\r\n\r\n")
        writer.write(as_stream(gpt_events([MESSAGE])).encode())
        writer.close()

    async with await asyncio.start_server(loads_slowly, "127.0.0.1", 0) as server:
        settings = get_settings()
        monkeypatch.setattr(settings, "llm_timeout_seconds", 0.1)
        monkeypatch.setattr(settings, "openai_base_url", f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1")
        _, response = await run(OpenAIProvider(settings), request(model="qwen3.5:35b"))
    assert (response.stop, asked) == (Stop.END, 1)


async def test_only_the_effort_itself_proves_that_a_server_does_not_know_it(monkeypatch: pytest.MonkeyPatch) -> None:
    """Otherwise a single unrelated error would switch it off for everybody, until the next restart."""
    monkeypatch.setattr(get_settings(), "openai_base_url", "http://localhost:11434/v1")
    provider, api = OpenAIProvider(get_settings()), Api()
    client = openai.DefaultAsyncHttpxClient(transport=httpx.MockTransport(api.handle))
    provider._client = provider._client.copy(http_client=client, max_retries=0)
    api.answers += [httpx.Response(400, json={"error": {"message": "reasoning must be passed back"}}) for _ in "12"]
    with pytest.raises(ModelError):
        await run(provider, request())
    api.stream(gpt_events([MESSAGE]))
    await run(provider, request())
    assert ["reasoning" in sent for sent in api.requests] == [True, False, True]


# --- DeepSeek ----------------------------------------------------------------


@pytest.fixture
def deepseek(monkeypatch: pytest.MonkeyPatch) -> tuple[OpenAIProvider, Api]:
    settings = get_settings()
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("test-key"))
    monkeypatch.setattr(settings, "openai_base_url", "https://api.deepseek.com")
    provider, api = OpenAIProvider(settings), Api()
    client = openai.DefaultAsyncHttpxClient(transport=httpx.MockTransport(api.handle))
    provider._client = provider._client.copy(http_client=client, max_retries=0)
    return provider, api


THOUGHT = {
    "id": "rs_2",
    "type": "reasoning",
    "summary": [],
    "content": [{"type": "reasoning_text", "text": "I look for the task first."}],
}


async def test_deepseek_gets_its_thoughts_back(deepseek: tuple[OpenAIProvider, Api]) -> None:
    """It refuses a call without them, also when an administrator has changed the instructions meanwhile."""
    provider, api = deepseek
    first = request(model="deepseek-flash")
    api.stream(gpt_events([THOUGHT, FUNCTION_CALL]))
    _, response = await run(provider, first)
    api.stream(gpt_events([MESSAGE]))
    turns = (*first.turns, turn_of(provider, first, response), ToolResultsTurn((ToolResult("call_1", "None"),)))
    await run(provider, request(*turns, model="deepseek-flash", system="Be kind."))
    assert api.requests[1]["input"][1:3] == [THOUGHT, FUNCTION_CALL]
    assert api.requests[1]["reasoning"] == {"effort": "medium"}
    assert {"store", "include"}.isdisjoint(api.requests[1]), "these belong to OpenAI"


async def test_deepseek_goes_on_after_the_call_of_another_model(deepseek: tuple[OpenAIProvider, Api]) -> None:
    """Somebody approves an action that has been waiting since before DeepSeek was connected."""
    provider, api = deepseek
    api.stream(gpt_events([MESSAGE]))
    call = ToolCall("toolu_1", "create_task", {"title": "VPN"})
    foreign = AssistantTurn("anthropic", "x", [THINKING], "Shall I?", (call,))
    only_text = AssistantTurn("anthropic", "x", [THINKING], "Hello!")
    await run(provider, request(UserTurn(("Hi",)), only_text, UserTurn(("Do it",)), foreign, model="deepseek-flash"))
    sent = api.requests[0]["input"]
    assert [item.get("type", item.get("role")) for item in sent] == [
        "user",
        "assistant",
        "user",
        "reasoning",
        "assistant",
        "function_call",
    ]
    assert sent[3]["content"][0]["text"], "an empty thought is refused as well"


async def test_deepseek_errors(deepseek: tuple[OpenAIProvider, Api], caplog: pytest.LogCaptureFixture) -> None:
    provider, api = deepseek
    unknown = "The supported API model names are deepseek-flash, deepseek-v4-pro, but you passed gpt-9."
    for status, message in ((402, "Insufficient Balance"), (400, unknown), (401, "Your api key: ****0000 is invalid")):
        api.answers.append(
            httpx.Response(status, json={"error": {"message": message, "code": "invalid_request_error"}})
        )
    codes = []
    for _ in range(3):
        with pytest.raises(ModelError) as failure:
            await run(provider, request())
        codes.append(failure.value.code)
    assert codes == ["no_credit", "model_error", "model_access"]
    logged = [vars(record).get("detail") for record in caplog.records]
    assert logged == ["Insufficient Balance", unknown, None], "administrators need the reason, but no part of a key"


# --- Which one is used -------------------------------------------------------


@pytest.mark.parametrize(
    ("settings", "name"),
    [
        ({}, "demo"),
        ({"environment": "production"}, None),
        ({"environment": "production", "llm_provider": "demo"}, "demo"),
        ({"anthropic_api_key": SecretStr("k")}, "anthropic"),
        ({"openai_api_key": SecretStr("k")}, "openai"),
        ({"openai_base_url": "http://localhost:11434/v1"}, "self-hosted"),
        ({"openai_base_url": "http://host.docker.internal:11434/v1"}, "self-hosted"),
        ({"openai_base_url": "http://ollama:11434/v1"}, "self-hosted"),
        ({"openai_base_url": "http://192.168.1.20:8000/v1"}, "self-hosted"),
        ({"openai_base_url": "http://[::1]:8000/v1"}, "self-hosted"),
        ({"openai_base_url": "https://eu.api.openai.com/v1", "openai_api_key": SecretStr("k")}, "openai"),
        ({"openai_base_url": "https://api.deepseek.com", "openai_api_key": SecretStr("k")}, "deepseek"),
        # Not ours, so not free. The name has to fit into the database.
        ({"openai_base_url": "https://api.openai.com.example/v1"}, "api.openai.com.example"),
        ({"openai_base_url": "https://[2606:4700::1111]/v1"}, "2606:4700::1111"),
        ({"openai_base_url": f"https://{'a' * 40}.example/v1"}, "a" * 32),
        ({"anthropic_api_key": SecretStr("k"), "openai_api_key": SecretStr("k")}, "anthropic"),
        (
            {"anthropic_api_key": SecretStr("k"), "openai_api_key": SecretStr("k"), "llm_provider": "openai"},
            "openai",
        ),
        ({"llm_provider": "anthropic"}, None),
    ],
)
def test_which_provider_is_used(settings: dict[str, Any], name: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    nothing = {"llm_provider": "auto", "anthropic_api_key": None, "openai_api_key": None, "openai_base_url": None}
    for key, value in (nothing | settings).items():
        monkeypatch.setattr(get_settings(), key, value)
    factory.find_provider.cache_clear()
    try:
        provider = factory.find_provider()
    finally:
        factory.find_provider.cache_clear()
    assert (provider and provider.name) == name


async def test_a_model_of_another_provider_is_not_asked_for(claude: tuple[AnthropicProvider, Api]) -> None:
    """The administrators chose it when another provider was connected."""
    provider, _ = claude
    assert factory.choose_model(provider, "claude-haiku-5-5") == "claude-haiku-5-5"
    for wanted in ("gpt-6.3-astra", "deepseek-flash", None, ""):
        assert factory.choose_model(provider, wanted) == get_settings().anthropic_model


def test_a_model_that_deepseek_or_openai_does_not_have(monkeypatch: pytest.MonkeyPatch) -> None:
    models = ("gpt-6.3-astra", "claude-opus-5-6", "deepseek-v4-pro")
    for address, offered in (("https://api.deepseek.com", models[2:]), (None, models[:1])):
        monkeypatch.setattr(get_settings(), "openai_base_url", address)
        provider = OpenAIProvider(get_settings().model_copy(update={"openai_api_key": SecretStr("k")}))
        assert tuple(filter(provider.offers, models)) == offered


# --- Prices ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("provider", "model", "usage", "cost"),
    [
        ("anthropic", "claude-opus-5-6", Usage(input=1_000, cache_read=10_000, cache_write=2_000, output=500), 26_000),
        ("anthropic", "claude-haiku-5-5", Usage(input=100_000, output=1_000), 10_500),
        # Longer prompts cost more, and all of the prompt counts.
        ("anthropic", "claude-haiku-5-5", Usage(input=1_000, cache_read=100_000, output=1_000), 8_000),
        ("openai", "gpt-6.2-sol-2026-11-05", Usage(input=1_000, output=100), 3_000),
        ("self-hosted", "qwen3.5:9b", Usage(input=1_000, output=100), 0),
    ],
)
def test_what_a_call_costs(provider: str, model: str, usage: Usage, cost: int) -> None:
    assert pricing.of_tokens(provider, model, usage) == pricing.Cost(cost)


@pytest.mark.parametrize(
    ("at", "cost"),
    [
        (datetime(2026, 12, 24, 1, 0, tzinfo=UTC), 1_560),  # a Thursday
        (datetime(2026, 12, 24, 3, 59, tzinfo=UTC), 1_560),
        (datetime(2026, 12, 24, 4, 0, tzinfo=UTC), 780),
        (datetime(2026, 12, 24, 6, 0, tzinfo=UTC), 1_560),
        (datetime(2026, 12, 24, 10, 0, tzinfo=UTC), 780),
        (datetime(2026, 12, 24, 20, 0, tzinfo=UTC), 780),
        (datetime(2026, 12, 26, 2, 0, tzinfo=UTC), 780),  # a Saturday
    ],
)
def test_deepseek_costs_half_when_it_is_quiet(at: datetime, cost: int, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = Usage(input=1_000, cache_read=10_000, output=1_000)
    assert pricing.of_tokens("deepseek", "deepseek-flash", usage, at) == pricing.Cost(cost)
    monkeypatch.setitem(get_settings().model_prices, "deepseek-flash", ModelPrice(input=1, output=2, cache_read=0))
    assert pricing.of_tokens("deepseek", "deepseek-flash", usage, at) == pricing.Cost(3_000), "a price of our own"


def test_an_unknown_price_is_not_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    usage = Usage(input=1_000, cache_read=1_000, output=100)
    assert pricing.of_tokens("anthropic", "claude-next", usage) == pricing.Cost(0, known=False)
    assert pricing.of_tokens("api.groq.com", "llama", usage) == pricing.Cost(0, known=False)
    assert pricing.of_transcription("openai", "gpt-next", 1_000).known is False
    monkeypatch.setitem(get_settings().model_prices, "claude-next", ModelPrice(input=3, output=15))
    assert pricing.of_tokens("anthropic", "claude-next", usage) == pricing.Cost(7_500)
