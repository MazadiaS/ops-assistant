"""OpenAI models, through the Responses API. Also works with others that offer it, such as DeepSeek or Ollama."""

import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlsplit

import httpx2 as httpx
import openai

from app.core.config import OPENAI_URL, Settings
from app.core.network import sounds_private
from app.services.llm import base
from app.services.llm.base import (
    AssistantTurn,
    Completed,
    ModelError,
    ModelEvent,
    ModelRequest,
    ModelResponse,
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

# DeepSeek wants to know what the model thought before each call, and refuses the request otherwise.
_NOT_MY_CALL = "Another model made this call. I go on from here."


class OpenAIProvider:
    def __init__(self, settings: Settings) -> None:
        self.default_model = settings.openai_model
        # Not left out: the library would look at the environment, where an empty variable breaks it.
        address = settings.openai_base_url or OPENAI_URL
        self._is_openai = settings.asks_openai
        self.name = "openai" if self._is_openai else _name_of(urlsplit(address).hostname or "")
        # Learned from the first answer: not every server knows what effort is.
        self._takes_effort = True
        key = settings.openai_api_key
        # A server of our own may have to load the model first, and would begin again with every new attempt.
        is_ours = self.name == "self-hosted"
        patience = settings.answer_timeout_seconds if is_ours else settings.llm_timeout_seconds
        self._client = openai.AsyncOpenAI(
            # Local servers want some value but do not check it.
            api_key=key.get_secret_value() if key else "unused",
            base_url=address,
            timeout=httpx.Timeout(patience, connect=10),
            max_retries=2,
        )

    def offers(self, model: str) -> bool:
        if self.name == "deepseek":
            return model.startswith("deepseek-")
        # Any other server may well have a model with such a name.
        return not (self._is_openai and model.startswith(("claude-", "deepseek-")))

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        final: Any = None
        try:
            async with await self._open(request) as stream:
                async for event in stream:
                    if event.type == "response.created":
                        # The real number only comes at the end.
                        yield Started(Usage(input=base.estimate(request)))
                    elif event.type == "response.output_text.delta":
                        yield TextDelta(event.delta)
                    elif event.type == "response.output_item.added" and event.item.type == "function_call":
                        yield ToolCallStarted(event.item.name)
                    elif event.type in ("response.completed", "response.incomplete"):
                        final = event.response
                    elif event.type == "response.failed":
                        raise _failed(event.response.error)
                    elif event.type == "error":
                        raise _failed(event)
        except openai.OpenAIError as exc:
            raise self._translate(exc) from exc
        if final is None:
            raise ModelError(base.UNREACHABLE, code="model_unreachable", retryable=True)
        yield Completed(_to_response(final))

    async def _open(self, request: ModelRequest) -> Any:
        try:
            return await self._client.responses.create(**self._params(request))
        except (openai.BadRequestError, openai.UnprocessableEntityError) as exc:
            if self._is_openai or not self._takes_effort or not re.search("reasoning|effort|think", str(exc), re.I):
                raise
            stream = await self._client.responses.create(**self._params(request, with_effort=False))
            # Only now it is clear that the effort was the problem, and not something else about the reasoning.
            logger.info("this server does not know reasoning effort", extra={"model": request.model})
            self._takes_effort = False
            return stream

    def _params(self, request: ModelRequest, *, with_effort: bool = True) -> dict[str, Any]:
        params: dict[str, Any] = {
            "model": request.model,
            "instructions": request.system,
            "input": self._input(request),
            "max_output_tokens": request.max_output_tokens,
            "stream": True,
        }
        if self._is_openai:
            # Nothing is stored at OpenAI, so the encrypted reasoning travels with us.
            params |= {"store": False, "include": ["reasoning.encrypted_content"]}
        if with_effort and self._takes_effort:
            params["reasoning"] = {"effort": request.effort}
        if request.tools:
            params["tools"] = [
                {
                    "type": "function",
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                    # Strict mode wants every field to be required; ours have optional ones.
                    "strict": False,
                }
                for tool in request.tools
            ]
            params["tool_choice"] = "auto" if request.allow_tools else "none"
        return params

    def _input(self, request: ModelRequest) -> list[dict[str, Any]]:
        current = base.fingerprint(self.name, request)
        return [item for turn in request.turns for item in self._items(turn, current)]

    def _items(self, turn: Turn, current: str) -> list[dict[str, Any]]:
        match turn:
            case UserTurn(blocks):
                return [{"role": "user", "content": [{"type": "input_text", "text": text} for text in blocks]}]
            case ToolResultsTurn(results):
                return [
                    {
                        "type": "function_call_output",
                        "call_id": result.call_id,
                        "output": f"ERROR: {result.output}" if result.is_error else result.output,
                    }
                    for result in results
                ]
            case AssistantTurn():
                is_deepseek = self.name == "deepseek"
                # DeepSeek's reasoning is plain text, and still good after the instructions have changed.
                if turn.provider == self.name and turn.content and (turn.fingerprint == current or is_deepseek):
                    return turn.content
                thought = [_thought(_NOT_MY_CALL)] if is_deepseek and turn.tool_calls else []
                message = [{"role": "assistant", "content": turn.text}] if turn.text else []
                return [
                    *thought,
                    *message,
                    *(
                        {
                            "type": "function_call",
                            "call_id": call.id,
                            "name": call.name,
                            "arguments": json.dumps(call.input, ensure_ascii=False),
                        }
                        for call in turn.tool_calls
                    ),
                ]

    def _translate(self, exc: openai.OpenAIError) -> ModelError:
        code, status = getattr(exc, "code", None), getattr(exc, "status_code", None)
        logger.warning(
            "request to the model failed",
            extra={
                "provider": self.name,
                "error": type(exc).__name__,
                "provider_request_id": getattr(exc, "request_id", None),
                "detail": _detail(exc),
            },
        )
        if code == "insufficient_quota" or status == 402:
            return ModelError(base.NO_CREDIT, code="no_credit")
        if isinstance(exc, openai.RateLimitError):
            return ModelError(base.BUSY, code="model_busy", retryable=True)
        if isinstance(exc, openai.AuthenticationError | openai.PermissionDeniedError):
            return ModelError(base.MISCONFIGURED, code="model_access")
        if isinstance(exc, openai.APIConnectionError | openai.InternalServerError):
            return ModelError(base.UNREACHABLE, code="model_unreachable", retryable=True)
        return ModelError(base.FAILED, code="model_error")


def _name_of(host: str) -> str:
    """Answers and costs are recorded under this name. Only a server of our own is free."""
    if host == "api.deepseek.com":
        return "deepseek"
    return "self-hosted" if sounds_private(host) else host[:32]


def _thought(text: str) -> dict[str, Any]:
    return {"type": "reasoning", "summary": [], "content": [{"type": "reasoning_text", "text": text}]}


def _to_response(response: Any) -> ModelResponse:
    items = [item.to_dict() for item in response.output]
    refused = any(
        part.get("type") == "refusal" for item in items if item["type"] == "message" for part in item["content"]
    )
    reason = getattr(response.incomplete_details, "reason", None)
    if refused or reason == "content_filter":
        stop = Stop.REFUSAL
    elif response.status == "incomplete":
        stop = Stop.MAX_TOKENS
    elif any(item["type"] == "function_call" for item in items):
        stop = Stop.TOOL_USE
    else:
        stop = Stop.END

    if stop is Stop.REFUSAL:
        items = []
    elif stop is not Stop.TOOL_USE:
        items = [item for item in items if item["type"] != "function_call"]
        # Thoughts without the answer they led to are refused when they are sent back.
        while items and items[-1]["type"] == "reasoning":
            items.pop()
    text = "\n\n".join(
        part["text"]
        for item in items
        if item["type"] == "message"
        for part in item["content"]
        if part.get("type") == "output_text" and part["text"].strip()
    )
    usage = response.usage
    cached = getattr(getattr(usage, "input_tokens_details", None), "cached_tokens", 0) or 0
    return ModelResponse(
        content=items,
        text=text,
        tool_calls=tuple(
            ToolCall(item["call_id"], item["name"], _arguments(item["arguments"]))
            for item in items
            if item["type"] == "function_call"
        ),
        stop=stop,
        usage=Usage(
            input=max((usage.input_tokens if usage else 0) - cached, 0),
            cache_read=cached,
            output=usage.output_tokens if usage else 0,
        ),
        model=response.model,
    )


def _arguments(raw: str) -> Any:
    try:
        return json.loads(raw or "{}")
    except json.JSONDecodeError:
        # Fails validation later and goes back to the model as an error.
        return raw


def _failed(error: Any) -> ModelError:
    code = getattr(error, "code", None)
    logger.warning("the model broke off its answer", extra={"code": code})
    if code in ("rate_limit_exceeded", "server_error"):
        return ModelError(base.BUSY, code="model_busy", retryable=True)
    return ModelError(base.FAILED, code="model_error")


def _detail(exc: openai.OpenAIError) -> str | None:
    """The service's own explanation, for example which models it has. It names fields, not what people wrote.
    When a key is refused, part of the key can be in it, so that one is left out."""
    body = getattr(exc, "body", None)
    if not isinstance(body, dict) or isinstance(exc, openai.AuthenticationError):
        return None
    return str(body.get("message") or body)[:300]
