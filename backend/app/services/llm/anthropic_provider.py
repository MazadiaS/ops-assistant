"""Claude, through the Messages API."""

import json
import logging
from collections.abc import AsyncIterator, Sequence
from typing import Any

import anthropic
import httpx2 as httpx

from app.core.config import Settings
from app.services.llm import base
from app.services.llm.base import (
    AssistantTurn,
    Completed,
    ModelError,
    ModelEvent,
    ModelRequest,
    ModelResponse,
    Note,
    Restarted,
    Started,
    Stop,
    TextDelta,
    ToolCall,
    ToolCallStarted,
    ToolResultsTurn,
    Turn,
    Usage,
    UserTurn,
)

logger = logging.getLogger(__name__)

# A request declined by a safety classifier is answered by another Claude model. Haiku has no such substitute.
_FALLBACKS_BETA = "server-side-fallback-2026-07-01"
_WITH_FALLBACKS = (
    "claude-opus-5",
    "claude-sonnet-5-5",
    "claude-sonnet-5-6",
    "claude-fable-5",
    "claude-mythos-5",
)
# Remarks between tool calls arrive as readable text; the reasoning stays hidden.
_UPDATES_BETA = "thinking-display-updates-2026-08-18"
_WITH_UPDATES = (
    "claude-opus-5-5",
    "claude-opus-5-6",
    "claude-sonnet-5-5",
    "claude-sonnet-5-6",
    "claude-fable-5",
    "claude-mythos-5",
)
_STOPS = {
    "end_turn": Stop.END,
    "stop_sequence": Stop.END,
    "tool_use": Stop.TOOL_USE,
    "max_tokens": Stop.MAX_TOKENS,
    "model_context_window_exceeded": Stop.MAX_TOKENS,
    "refusal": Stop.REFUSAL,
    "pause_turn": Stop.PAUSED,
}
_REASONING = ("thinking", "redacted_thinking")
_INTERRUPTED_NOTE = "This part of the response was interrupted before it finished."
_MAX_RESTARTS = 2


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, settings: Settings) -> None:
        assert settings.anthropic_api_key is not None
        self.default_model = settings.anthropic_model
        self._client = anthropic.AsyncAnthropic(
            api_key=settings.anthropic_api_key.get_secret_value(),
            base_url=settings.anthropic_base_url,
            # Time without any sign of life; the API sends pings while it thinks.
            timeout=httpx.Timeout(settings.llm_timeout_seconds, connect=10),
            max_retries=2,
        )

    def offers(self, model: str) -> bool:
        return model.startswith("claude-")

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        params = self._params(request)
        for restart in range(_MAX_RESTARTS + 1):
            try:
                async for event in self._attempt(params):
                    yield event
                return
            except ValueError as exc:
                # The SDK found a tool input that is not JSON at all. There is no
                # finished call to answer, so the request is made again.
                logger.warning("unparseable tool input from the model", extra={"restart": restart})
                if restart == _MAX_RESTARTS:
                    raise ModelError(base.FAILED, code="bad_tool_input", retryable=True) from exc
                yield Restarted()

    async def _attempt(self, params: dict[str, Any]) -> AsyncIterator[ModelEvent]:
        try:
            async with self._client.beta.messages.stream(**params) as stream:
                async for event in stream:
                    if event.type == "message_start":
                        yield Started(_usage(event.message.usage))
                    elif event.type == "text":
                        yield TextDelta(event.text)
                    elif event.type == "content_block_start" and event.content_block.type == "tool_use":
                        yield ToolCallStarted(event.content_block.name)
                    elif event.type == "content_block_stop" and event.content_block.type == "thinking":
                        note = event.content_block.thinking.strip()
                        if note and note != _INTERRUPTED_NOTE:
                            yield Note(note)
                message = await stream.get_final_message()
        except anthropic.AnthropicError as exc:
            raise _translate(exc) from exc
        yield Completed(_to_response(message))

    def _params(self, request: ModelRequest) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_output_tokens,
            "system": [{"type": "text", "text": request.system}],
            "messages": self._messages(request),
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": request.effort},
            "betas": [],
        }
        if request.model.startswith(_WITH_FALLBACKS):
            params["fallbacks"] = "default"
            params["betas"].append(_FALLBACKS_BETA)
        if request.model.startswith(_WITH_UPDATES):
            params["thinking"]["display"] = "updates"
            params["betas"].append(_UPDATES_BETA)
        if request.tools:
            params["tools"] = [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.parameters,
                    "eager_input_streaming": True,
                }
                for tool in request.tools
            ]
            params["tool_choice"] = {"type": "auto" if request.allow_tools else "none"}
        if request.cache_history:
            # One marker behind tools and instructions, shared by all conversations,
            # and one that moves along with the end of this conversation.
            params["system"][0]["cache_control"] = {"type": "ephemeral"}
            params["cache_control"] = {"type": "ephemeral"}
        return params

    def _messages(self, request: ModelRequest) -> list[dict[str, Any]]:
        current = base.fingerprint(self.name, request)
        return [self._message(turn, current) for turn in request.turns]

    def _message(self, turn: Turn, current: str) -> dict[str, Any]:
        match turn:
            case UserTurn(blocks):
                return {"role": "user", "content": [{"type": "text", "text": text} for text in blocks]}
            case ToolResultsTurn(results):
                return {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": result.call_id,
                            "content": result.output,
                            **({"is_error": True} if result.is_error else {}),
                        }
                        for result in results
                    ],
                }
            case AssistantTurn():
                return {"role": "assistant", "content": self._assistant_content(turn, current)}

    def _assistant_content(self, turn: AssistantTurn, current: str) -> list[dict[str, Any]]:
        if turn.provider == self.name and turn.fingerprint == current:
            content = turn.content
        elif turn.provider == self.name:
            content = [block for block in turn.content if block["type"] not in _REASONING]
        else:
            content = [{"type": "text", "text": turn.text}] if turn.text else []
            content += [
                {"type": "tool_use", "id": call.id, "name": call.name, "input": call.input} for call in turn.tool_calls
            ]
        # The API does not accept an assistant turn without any content.
        return content or [{"type": "text", "text": "(no answer)"}]


def _to_response(message: Any) -> ModelResponse:
    stop = _STOPS.get(message.stop_reason, Stop.FAILED)
    content = _echoable([block.to_dict() for block in message.content])
    if stop is not Stop.TOOL_USE:
        # A call that was cut off is never run, so it must not stay in the history
        # either: the API insists on a result for every call it finds there.
        content = [block for block in content if block["type"] != "tool_use"]
    if stop in (Stop.REFUSAL, Stop.FAILED):
        content = []
    while content and stop is not Stop.PAUSED and content[-1]["type"] in _REASONING:
        content.pop()  # cut off while thinking; the API does not accept that as the end of a turn
    return ModelResponse(
        content=content,
        text="\n\n".join(block["text"] for block in content if block["type"] == "text" and block["text"].strip()),
        tool_calls=tuple(
            ToolCall(block["id"], block["name"], block["input"]) for block in content if block["type"] == "tool_use"
        ),
        stop=stop,
        usage=_usage(message.usage),
        model=message.model,
    )


def _usage(usage: Any) -> Usage:
    return Usage(
        input=usage.input_tokens or 0,
        cache_read=usage.cache_read_input_tokens or 0,
        cache_write=usage.cache_creation_input_tokens or 0,
        output=usage.output_tokens or 0,
    )


def _echoable(content: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """What may be sent back after another model took over in the middle of an answer:
    from the part before the switch only the text."""
    switches = [index for index, block in enumerate(content) if block["type"] == "fallback"]
    if not switches:
        return list(content)
    return [
        block for index, block in enumerate(content) if index >= switches[-1] or block["type"] in ("text", "fallback")
    ]


def _translate(exc: anthropic.AnthropicError) -> ModelError:
    kind = getattr(exc, "type", None)
    logger.warning(
        "Claude request failed",
        extra={
            "error": type(exc).__name__,
            "kind": kind,
            "anthropic_request_id": getattr(exc, "request_id", None),
            "detail": _detail(exc),
        },
    )
    if isinstance(exc, anthropic.RateLimitError | anthropic.OverloadedError) or kind == "overloaded_error":
        return ModelError(base.BUSY, code="model_busy", retryable=True)
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return ModelError(base.MISCONFIGURED, code="model_access")
    if isinstance(exc, anthropic.APIConnectionError | anthropic.InternalServerError) or kind == "api_error":
        return ModelError(base.UNREACHABLE, code="model_unreachable", retryable=True)
    if "credit balance" in str(exc):
        return ModelError(base.NO_CREDIT, code="no_credit")
    return ModelError(base.FAILED, code="model_error")


def _detail(exc: anthropic.AnthropicError) -> str | None:
    """The API's own explanation. It names fields and limits, not conversation content."""
    body = getattr(exc, "body", None)
    if not isinstance(body, dict):
        return None
    error = body.get("error")
    return str(error.get("message"))[:300] if isinstance(error, dict) else json.dumps(body)[:300]
