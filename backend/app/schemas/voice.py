"""The messages of the voice WebSocket, in both directions.

The browser sends what the microphone hears as binary messages: raw 16-bit little-endian
mono audio with 16,000 samples per second. The server sends its voice the same way, with
24,000 samples per second, after four bytes that say where it belongs: the number of the
turn and the number of the sentence, both as unsigned 16-bit little-endian numbers.
Everything else is JSON, with the name of the message in "type".
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, TypeAdapter

from app.schemas.accounts import VoiceMode
from app.schemas.common import Input
from app.schemas.events import AgentEvents, EventData

# --- From the browser --------------------------------------------------------


class Start(Input):
    """Always the first message."""

    type: Literal["start"]
    mode: VoiceMode
    # Left out: a new conversation, which begins with the first thing somebody says.
    conversation_id: UUID | None = None
    # Any random text, and the same one when the connection was lost and the same tab comes back.
    # Then it takes over at once, even if the server has not noticed yet that the old connection is dead.
    line: Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z-]{8,64}$")] | None = None


class ChangeMode(Input):
    type: Literal["mode"]
    mode: VoiceMode


class Talk(Input):
    """The push-to-talk button goes down or up."""

    type: Literal["talk"]
    action: Literal["start", "stop", "cancel"]


class Mute(Input):
    """The microphone of the continuous mode is switched off or on."""

    type: Literal["mute"]
    muted: bool


class SaidText(Input):
    """Something typed, or recognized by the browser."""

    type: Literal["text"]
    text: Annotated[str, StringConstraints(min_length=1, max_length=4_000)]
    # How long ago the first word was spoken. It decides whether a "yes" can be the answer to a question.
    # Left out: the text was typed.
    spoken_ms: Annotated[int, Field(ge=0, le=600_000)] | None = None


class Interrupt(Input):
    """Be quiet, and stop working."""

    type: Literal["interrupt"]


class Decision(Input):
    """A button on an approval card was pressed."""

    type: Literal["decision"]
    call_id: UUID
    approved: bool


class Playback(Input):
    """How far the browser is with reading out: a sentence began, or everything of a turn has been heard."""

    type: Literal["playback"]
    turn: Annotated[int, Field(ge=0, le=0xFFFF)]
    sentence: Annotated[int, Field(ge=0, le=0xFFFF)] = 0
    state: Literal["started", "done"]


ClientMessage = Annotated[
    Start | ChangeMode | Talk | Mute | SaidText | Interrupt | Decision | Playback, Field(discriminator="type")
]
CLIENT_MESSAGE: TypeAdapter[ClientMessage] = TypeAdapter(ClientMessage)

# --- From the server ---------------------------------------------------------

VoiceState = Literal[
    # Push-to-talk: waiting for the button. Continuous: the microphone is open.
    "idle",
    "listening",
    # Somebody is speaking.
    "hearing",
    "transcribing",
    "thinking",
    # A tool is running.
    "working",
    "speaking",
    "awaiting_approval",
]


class Ready(EventData):
    conversation_id: UUID | None
    # "browser" means: the browser has to recognize or read out the text itself.
    stt: Literal["server", "browser"]
    tts: Literal["server", "browser"]


class StateChanged(EventData):
    state: VoiceState


class Transcript(EventData):
    """What was understood."""

    text: str


class Say(EventData):
    """The next sentence of an answer."""

    turn: int
    sentence: int
    text: str
    # False: no audio will come for it, so the browser should read it out.
    has_audio: bool


class TurnRef(EventData):
    turn: int


class VoiceControl(EventData):
    """Somebody has started to speak, so be quiet for a moment, or go on because it was nothing."""

    action: Literal["pause", "resume"]


class NothingHeard(EventData):
    pass


class Goodbye(EventData):
    """The server ends the session: nobody has said anything for a long time, or the person was signed out."""

    reason: Literal["idle", "signed_out"]


class VoiceEvents(AgentEvents):
    ready: Ready
    state: StateChanged
    transcript: Transcript
    # Nobody spoke, or it could not be understood.
    nothing_heard: NothingHeard
    say: Say
    # All sentences of this turn have been sent.
    say_end: TurnRef = Field(alias="say.end")
    # Throw away everything of this turn that has not been heard yet.
    interrupted: TurnRef
    voice: VoiceControl
    goodbye: Goodbye


class VoiceProtocol(EventData):
    """Never sent like this. It brings the messages into the description of the API."""

    from_browser: ClientMessage
    from_server: VoiceEvents
