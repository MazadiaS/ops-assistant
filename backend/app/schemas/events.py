"""What the assistant sends while it works, by event name.

`AgentEvents` is never sent as one object. It puts the events into the OpenAPI
description, from which the types of the frontend are generated, and the tests check
every single event against it. In writing they arrive as server-sent events, and by voice
as messages of the WebSocket, see app/schemas/voice.py.
"""

from pydantic import ConfigDict, Field

from app.models.conversation import ConversationStatus
from app.schemas.chat import ConversationOut, MessageOut, ToolCallOut
from app.schemas.common import Schema


class EventData(Schema):
    model_config = ConfigDict(extra="forbid")


class RunStarted(EventData):
    conversation: ConversationOut


class RunFinished(EventData):
    status: ConversationStatus


class TextEvent(EventData):
    text: str


class NoData(EventData):
    pass


class ToolPreparing(EventData):
    """The model is writing down what it wants to do."""

    title: str


class MessageCompleted(EventData):
    """A message as it was stored: first that of the person, then those of the assistant. One of the assistant
    replaces everything streamed since the last one."""

    message: MessageOut


class ToolEvent(EventData):
    call: ToolCallOut


class ErrorEvent(EventData):
    """The last event of a stream that failed."""

    code: str
    message: str
    retryable: bool


class AgentEvents(EventData):
    run_started: RunStarted = Field(alias="run.started")
    text_delta: TextEvent = Field(alias="text.delta")
    # Forget the text since the last completed message: the model starts over.
    text_reset: NoData = Field(alias="text.reset")
    note: TextEvent
    tool_preparing: ToolPreparing = Field(alias="tool.preparing")
    message_completed: MessageCompleted = Field(alias="message.completed")
    tool_started: ToolEvent = Field(alias="tool.started")
    tool_finished: ToolEvent = Field(alias="tool.finished")
    run_finished: RunFinished = Field(alias="run.finished")
    error: ErrorEvent
