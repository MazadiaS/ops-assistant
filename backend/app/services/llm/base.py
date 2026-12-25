"""What the rest of the application knows about language models.

Each provider translates between these types and its own API. An assistant turn
keeps the provider's original content next to the neutral view of it, because
Claude and GPT both expect their earlier turns back exactly as they wrote them.
"""

import hashlib
import json
from collections.abc import AsyncIterator, Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any, Literal, Protocol

from app.core.errors import ServiceUnavailable
from app.core.language import say


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    # Exactly what the model wrote. Nothing has checked it yet.
    input: Any


# --- Conversation history ----------------------------------------------------


@dataclass(frozen=True, slots=True)
class UserTurn:
    blocks: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AssistantTurn:
    provider: str
    fingerprint: str
    content: list[dict[str, Any]]
    text: str
    tool_calls: tuple[ToolCall, ...] = ()


@dataclass(frozen=True, slots=True)
class ToolResult:
    call_id: str
    output: str
    is_error: bool = False


@dataclass(frozen=True, slots=True)
class ToolResultsTurn:
    results: tuple[ToolResult, ...]


Turn = UserTurn | AssistantTurn | ToolResultsTurn


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelRequest:
    model: str
    system: str
    turns: Sequence[Turn]
    tools: Sequence[ToolSpec] = ()
    # False: answer with what is known, without calling more tools.
    allow_tools: bool = True
    effort: str = "medium"
    max_output_tokens: int
    # Worth it when the same beginning is sent again, as in a conversation.
    cache_history: bool = False


# --- What comes back ---------------------------------------------------------


class Stop(StrEnum):
    END = "end"
    TOOL_USE = "tool_use"
    MAX_TOKENS = "max_tokens"
    REFUSAL = "refusal"
    PAUSED = "paused"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class Usage:
    input: int = 0
    cache_read: int = 0
    cache_write: int = 0
    output: int = 0

    @property
    def context(self) -> int:
        """Tokens the model had to read, cached or not, plus what it wrote."""
        return self.input + self.cache_read + self.cache_write + self.output

    @property
    def prompt(self) -> int:
        """Tokens the model had to read, cached or not."""
        return self.input + self.cache_read + self.cache_write

    def as_dict(self) -> dict[str, int]:
        return {**asdict(self), "context": self.context}


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelResponse:
    content: list[dict[str, Any]]
    text: str
    tool_calls: tuple[ToolCall, ...]
    stop: Stop
    usage: Usage
    model: str


@dataclass(frozen=True, slots=True)
class Started:
    """The model has read the request and begins to write. Comes again after Restarted."""

    usage: Usage


@dataclass(frozen=True, slots=True)
class TextDelta:
    text: str


@dataclass(frozen=True, slots=True)
class Note:
    """A short remark between tool calls, such as "Two tasks match, checking their dates"."""

    text: str


@dataclass(frozen=True, slots=True)
class ToolCallStarted:
    """The model has begun to write a tool call. It must not run before Completed."""

    name: str


@dataclass(frozen=True, slots=True)
class Restarted:
    """The attempt was thrown away and starts over. Forget the text received so far."""


@dataclass(frozen=True, slots=True)
class Completed:
    response: ModelResponse


ModelEvent = Started | TextDelta | Note | ToolCallStarted | Restarted | Completed


class ModelError(ServiceUnavailable):
    """The model could not answer. `message` is written for the person waiting."""

    def __init__(self, message: str, *, code: str, retryable: bool = False) -> None:
        super().__init__(message, code=code)
        self.retryable = retryable


BUSY = say("The AI service is busy right now. Please try again in a moment.")
UNREACHABLE = say("The AI service could not be reached. Please try again in a moment.")
MISCONFIGURED = say("The AI service rejected our access. An administrator needs to check the API key.")
NO_CREDIT = say("The AI account has no credit left. An administrator needs to add some.")
FAILED = say("The AI service could not process this request.")


class Provider(Protocol):
    name: str
    # Used unless the assistant's configuration names another one.
    default_model: str

    def offers(self, model: str) -> bool:
        """Whether this provider can be asked for a model of this name."""

    def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        """Ends with exactly one Completed, or raises ModelError."""


def fingerprint(provider: str, request: ModelRequest) -> str:
    """Identifies the setup that produced an assistant turn.

    Hidden reasoning may only be sent back under the very same setup. After a change
    of the prompt, the model or a tool, older turns are replayed without it.
    """
    setup = [provider, request.model, request.system, [asdict(tool) for tool in request.tools]]
    return hashlib.sha256(json.dumps(setup, sort_keys=True).encode()).hexdigest()[:16]


def estimate(request: ModelRequest) -> int:
    """About how many tokens the model has to read. Rather too many than too few."""
    parts = [asdict(part) for part in (*request.turns, *request.tools)]
    for part in parts:
        part.pop("content", None)  # the provider's own form of what is in `text` and `tool_calls`
    return len(json.dumps([request.system, parts], ensure_ascii=False).encode()) // 3


def describe(content: Sequence[dict[str, Any]]) -> list[tuple[Literal["text", "note", "tool"], str]]:
    """What people get to see of an assistant turn, in order. For "tool" the value is the call id."""
    parts: list[tuple[Literal["text", "note", "tool"], str]] = []
    for block in content:
        match block["type"]:
            case "text":
                parts.append(("text", block["text"]))
            case "thinking":
                parts.append(("note", block["thinking"]))
            case "tool_use":
                parts.append(("tool", block["id"]))
            case "message":  # OpenAI
                parts += [("text", part["text"]) for part in block["content"] if part.get("type") == "output_text"]
            case "function_call":
                parts.append(("tool", block["call_id"]))
    return [(kind, value) for kind, value in parts if value.strip()]
