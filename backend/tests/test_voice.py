"""Speaking with the assistant: everything between the microphone and the loudspeaker.

The speech services are replaced here, so a test decides what was "understood". What is
real: the WebSocket, the detection of speech, and everything that happens in between.
"""

import asyncio
import json
import struct
import wave
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
import websockets
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import system_session
from app.models import ActivityLog, Client, Message, Task, ToolCall, UsageEvent
from app.services.llm.base import ModelError
from app.services.speech.base import SpeechError
from app.services.speech.listening import Began, Ended, HeldRecording, Listener, Paused, RealTime, WentOn
from app.services.speech.text import Sentences, is_listening_noise, is_order, is_stop, read_decision, speakable
from app.services.voice_service import question_about
from tests.conftest import PASSWORD, Person
from tests.helpers import ScriptedModel, check_event, last, read_events, uses

# Somebody asks “What is open at Harbor Dental?”. Made with the speech server in /speech.
with wave.open(str(Path(__file__).parent / "audio" / "question.wav")) as _file:
    QUESTION = _file.readframes(_file.getnframes())
SECOND = 32_000
SILENCE = bytes(SECOND)
# One short word of it.
WORD = QUESTION[SECOND // 2 : SECOND * 5 // 4]

PRINTER = ("create_task", {"title": "Printer is offline", "client": "Harbor", "priority": "high"})


class Ears:
    """Speech-to-text that understands whatever the test has written down."""

    name, model = "scripted", "ears-1"

    def __init__(self) -> None:
        self.words: list[str | Exception] = []
        self.heard: list[bytes] = []
        self.hints: Sequence[str] = ()

    async def transcribe(self, pcm: bytes, hints: Sequence[str]) -> str:
        self.heard.append(pcm)
        self.hints = hints
        words = self.words.pop(0)
        if isinstance(words, Exception):
            raise words
        return words

    async def close(self) -> None: ...


class Mouth:
    """Text-to-speech: a tenth of a second for every sentence."""

    name, model = "scripted", "mouth-1"

    def __init__(self) -> None:
        self.said: list[str] = []
        self.broken = False
        self.seconds = 0.1

    async def speak(self, text: str) -> AsyncIterator[bytes]:
        self.said.append(text)
        if self.broken:
            raise SpeechError("no voice today")
        for _ in range(2):
            yield bytes(round(self.seconds * 24_000) & ~1)

    async def close(self) -> None: ...


class Line:
    """The browser's end of a spoken conversation."""

    def __init__(self, socket: websockets.ClientConnection) -> None:
        self.socket = socket
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.audio: list[tuple[int, int, int]] = []
        # The loudspeaker. What is said while it waits cannot be heard before it goes on.
        self.waits = False

    async def send(self, kind: str, **data: Any) -> None:
        if (kind, data.get("action")) == ("talk", "start"):
            self.waits = True
        await self.socket.send(json.dumps({"type": kind, **data}))

    async def hold_the_key(self, *pieces: bytes) -> None:
        await self.send("talk", action="start")
        await self.microphone(*pieces)
        await self.send("talk", action="stop")

    async def microphone(self, *pieces: bytes) -> None:
        """In pieces of 40 ms, but much faster than people speak."""
        pcm = b"".join(pieces)
        for start in range(0, len(pcm), 1_280):
            await self.socket.send(pcm[start : start + 1_280])

    async def say(self, pcm: bytes) -> None:
        """It matters when somebody began to speak, so here it takes as long as it takes to say it."""
        await asyncio.sleep((len(pcm) + len(SILENCE)) / SECOND)
        await self.microphone(pcm, SILENCE)

    async def next(self, seconds: float = 5) -> tuple[str, dict[str, Any]]:
        while True:
            message = await asyncio.wait_for(self.socket.recv(), seconds)
            if isinstance(message, bytes):
                self.audio.append((*struct.unpack("<HH", message[:4]), len(message) - 4))
                continue
            data = json.loads(message)
            kind = data.pop("type")
            check_event(kind, data)
            self.events.append((kind, data))
            if kind in ("voice", "interrupted"):
                self.waits = data.get("action") == "pause"
            return kind, data

    async def until(self, wanted: str, **values: Any) -> dict[str, Any]:
        """Read on until this message comes."""
        while True:
            kind, data = await self.next()
            if kind == wanted and all(data.get(name) == value for name, value in values.items()):
                return data

    async def quiet(self, seconds: float = 0.3) -> list[str]:
        """What comes when one waits a little."""
        seen: list[str] = []
        try:
            while True:
                seen.append((await self.next(seconds))[0])
        except TimeoutError:
            return seen

    async def listen(self) -> str:
        """Let the current answer be read out to its end. Returns what was said."""
        said: list[str] = []
        while True:
            kind, data = await self.next()
            if kind == "say":
                assert not self.waits, "nobody can hear this"
                said.append(data["text"])
                await self.send("playback", turn=data["turn"], sentence=data["sentence"], state="started")
            elif kind == "say.end":
                await self.send("playback", turn=data["turn"], state="done")
                return " ".join(said)

    def seen(self, kind: str) -> list[dict[str, Any]]:
        return [data for name, data in self.events if name == kind]


Call = Callable[..., Any]


@pytest.fixture
def ears(monkeypatch: pytest.MonkeyPatch) -> Ears:
    ears = Ears()

    async def make() -> Ears:
        return ears

    monkeypatch.setattr("app.services.speech.factory.make_transcriber", make)
    return ears


@pytest.fixture
def mouth(monkeypatch: pytest.MonkeyPatch) -> Mouth:
    mouth = Mouth()

    async def make() -> Mouth:
        return mouth

    monkeypatch.setattr("app.services.speech.factory.make_synthesizer", make)
    return mouth


@pytest.fixture
def call(server_url: str, model: ScriptedModel) -> Call:
    """async with call(dana) as line: ..."""

    @asynccontextmanager
    async def connect(person: Person, mode: str = "push_to_talk", **start: Any) -> AsyncIterator[Line]:
        ticket = (await person.post("/voice/ticket")).json()["ticket"]
        address = f"{server_url.replace('http', 'ws')}/api/v1/voice/ws?ticket={ticket}"
        async with websockets.connect(address) as socket:
            line = Line(socket)
            await line.send("start", mode=mode, **start)
            await line.until("ready")
            yield line

    return connect


async def stored(person: Person, line: Line) -> list[dict[str, Any]]:
    conversation = line.seen("run.started")[-1]["conversation"]["id"]
    return (await person.get(f"/chat/conversations/{conversation}")).json()["messages"]


def text_of(message: dict[str, Any]) -> str:
    return "".join(part["text"] for part in message["parts"] if part["type"] == "text")


async def tasks() -> int:
    async with system_session("test") as db:
        return len(list(await db.scalars(select(Task))))


# --- The connection ----------------------------------------------------------


async def test_only_with_a_ticket_and_only_once(dana: Person, server_url: str) -> None:
    address = server_url.replace("http", "ws") + "/api/v1/voice/ws"
    ticket = (await dana.post("/voice/ticket")).json()["ticket"]
    other = (await dana.post("/live/ticket")).json()["ticket"]
    async with websockets.connect(f"{address}?ticket={ticket}"):
        pass
    for query in ("", "?ticket=", "?ticket=guessed", f"?ticket={ticket}", f"?ticket={other}"):
        with pytest.raises(websockets.InvalidStatus):
            async with websockets.connect(address + query):
                pass


async def test_somebody_who_does_not_say_hello(dana: Person, server_url: str) -> None:
    for first in ("nonsense", '{"type": "interrupt"}', '{"type": "start", "mode": "shouting"}'):
        ticket = (await dana.post("/voice/ticket")).json()["ticket"]
        address = f"{server_url.replace('http', 'ws')}/api/v1/voice/ws?ticket={ticket}"
        async with websockets.connect(address) as socket:
            await socket.send(first)
            with pytest.raises(websockets.ConnectionClosed) as closed:
                await asyncio.wait_for(socket.recv(), 5)
            assert closed.value.rcvd is not None and closed.value.rcvd.code == 4400


async def test_nonsense_in_between_changes_nothing(dana: Person, call: Call, model: ScriptedModel) -> None:
    model.will("Hello.")
    async with call(dana) as line:
        await line.socket.send("{")
        await line.send("dance")
        await line.socket.send(bytes(65_000))
        await line.send("text", text="Hi")
        assert await line.listen() == "Hello."
        assert [error["code"] for error in line.seen("error")] == ["unknown_message"] * 3


async def test_a_program_that_only_sends_nonsense(dana: Person, call: Call, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO")
    async with call(dana) as line:
        for number in range(200):
            await line.socket.send(f"nonsense {number}")
        with pytest.raises(websockets.ConnectionClosed):
            while True:
                await line.next()
    assert len(line.seen("error")) == 10
    messages = [record.message for record in caplog.records if "voice" in record.message]
    assert messages.count("unknown voice message") == 1, "it must not fill the log"


async def test_a_program_that_sends_faster_than_anybody_can_answer(
    dana: Person, call: Call, model: ScriptedModel
) -> None:
    model.will(*["Yes?"] * 100)
    async with call(dana) as line:
        for number in range(100):
            await line.send("text", text=f"Question {number}")
        assert (await line.until("error"))["code"] == "too_fast"
        await line.until("transcript", text="Question 5")
        await line.quiet(1)
    assert len(line.seen("transcript")) < 60


async def test_one_conversation_at_a_time(dana: Person, priya: Person, call: Call) -> None:
    async with call(dana, line="first-tab") as first, call(priya, line="first-tab"):
        with pytest.raises(websockets.ConnectionClosed) as closed:
            async with call(dana, line="second-tab") as second:
                await second.next()
        assert closed.value.rcvd is not None and closed.value.rcvd.code == 4409
        # The same tab, after its connection was lost.
        async with call(dana, line="first-tab") as again:
            with pytest.raises(websockets.ConnectionClosed):
                while True:
                    await first.next()
            assert again.seen("ready")


# --- Asking and answering ----------------------------------------------------


async def test_a_typed_question_is_answered_aloud(
    dana: Person, call: Call, model: ScriptedModel, ears: Ears, mouth: Mouth
) -> None:
    model.will("There are **two** open tasks. See [#12](/tasks/12) for the first one.")
    async with call(dana) as line:
        assert line.seen("ready") == [{"conversation_id": None, "stt": "server", "tts": "server"}]
        await line.send("text", text="What is open?")
        said = await line.listen()
        await line.until("state", state="idle")
    assert said == "There are two open tasks. See task 12 for the first one."
    assert mouth.said == ["There are two open tasks.", "See task 12 for the first one."]
    assert line.seen("transcript") == [{"text": "What is open?"}]
    # Every piece of audio says where it belongs.
    assert line.audio == [(1, 0, 2_400), (1, 0, 2_400), (1, 1, 2_400), (1, 1, 2_400)]
    states = [event["state"] for event in line.seen("state")]
    assert states[0] == "idle" and "thinking" in states and "speaking" in states

    question, answer = await stored(dana, line)
    assert (question["via"], answer["via"]) == ("voice", "voice")
    # On the screen, it is a written answer like any other.
    assert text_of(answer) == "There are **two** open tasks. See [#12](/tasks/12) for the first one."
    async with system_session("test") as db:
        message = (await db.scalars(select(Message).where(Message.role == "assistant"))).one()
        events = {event.kind: event for event in await db.scalars(select(UsageEvent))}
    assert message.timings["first_audio_ms"] >= 0
    assert (events["llm"].purpose, events["tts"].characters) == ("voice", len("See task 12 for the first one."))


async def test_push_to_talk(dana: Person, harbor: Client, call: Call, model: ScriptedModel, ears: Ears) -> None:
    ears.words = ["What is open at Harbor Dental?"]
    model.will("Nothing.")
    async with call(dana) as line:
        await line.microphone(QUESTION)
        assert await line.quiet() == ["state"], "nobody has pressed the button"
        await line.send("talk", action="start")
        await line.until("state", state="hearing")
        await line.microphone(QUESTION)
        await line.send("talk", action="stop")
        assert (await line.until("transcript"))["text"] == "What is open at Harbor Dental?"
        assert await line.listen() == "Nothing."
    assert ears.heard == [QUESTION]
    # Names that a stranger would misspell.
    assert "Harbor Dental Group" in ears.hints and "Dana Whitfield" in ears.hints


async def test_pressing_the_button_and_saying_nothing(dana: Person, call: Call, ears: Ears) -> None:
    async with call(dana) as line:
        await line.send("talk", action="start")
        await line.microphone(SILENCE)
        await line.send("talk", action="stop")
        await line.until("nothing_heard")
        await line.send("talk", action="start")
        await line.microphone(QUESTION)
        await line.send("talk", action="cancel")
        await line.until("state", state="idle")
    assert ears.heard == [], "silence costs nothing"


async def test_an_open_microphone(dana: Person, call: Call, model: ScriptedModel, ears: Ears) -> None:
    ears.words = ["What is open?", ""]
    model.will("Nothing.")
    async with call(dana, "continuous") as line:
        await line.until("state", state="listening")
        await line.microphone(SILENCE, QUESTION, SILENCE)
        await line.until("state", state="hearing")
        await line.until("transcript", text="What is open?")
        assert await line.listen() == "Nothing."
        await line.until("state", state="listening")
        # A cough that sounded like speech.
        await line.microphone(QUESTION, SILENCE)
        await line.until("nothing_heard")
    assert len(ears.heard) == 2, "the transcription that began early is used, and not made twice"
    assert len(ears.heard[0]) < len(QUESTION) + SECOND, "only what was said, and not the silence around it"


async def test_a_microphone_that_is_switched_off(dana: Person, call: Call, ears: Ears) -> None:
    async with call(dana, "continuous") as line:
        await line.send("mute", muted=True)
        await line.until("state", state="idle")
        await line.microphone(QUESTION, SILENCE)
        assert await line.quiet() == []
        await line.send("mute", muted=False)
        await line.until("state", state="listening")
    assert ears.heard == []


async def test_a_conversation_goes_on_in_writing_and_back(
    dana: Person, renee: Person, call: Call, model: ScriptedModel
) -> None:
    model.will("Hello.", "Written.", "Spoken.")
    async with call(dana) as line:
        await line.send("text", text="Hi there")
        await line.listen()
    conversation = line.seen("run.started")[0]["conversation"]
    assert (conversation["title"], conversation["channel"]) == ("Hi there", "voice")
    more = {"message": "And in writing?", "conversation_id": conversation["id"]}
    read_events(await dana.post("/chat", json=more))
    async with call(dana, conversation_id=conversation["id"]) as line:
        await line.send("text", text="And aloud?")
        await line.listen()
    assert [message["via"] for message in await stored(dana, line)] == ["voice"] * 2 + ["chat"] * 2 + ["voice"] * 2
    # What applies only to speaking is told with the question. The rest stays the same, and so it stays cached.
    aloud, written, _ = model.requests
    assert aloud.system == written.system
    assert (aloud.effort, written.effort) == ("low", "medium")
    with pytest.raises(websockets.ConnectionClosed):
        async with call(renee, conversation_id=conversation["id"]):
            pass


# --- Interrupting ------------------------------------------------------------


async def speaking(line: Line) -> dict[str, Any]:
    """The first sentence of the answer can be heard."""
    say = await line.until("say")
    assert not line.waits, "nobody can hear this"
    await line.send("playback", turn=say["turn"], sentence=say["sentence"], state="started")
    await line.until("state", state="speaking")
    return say


LONG = "This is the first long sentence. This is the second long sentence. This is the third long sentence."


async def test_somebody_who_only_agrees_does_not_interrupt(
    dana: Person, call: Call, model: ScriptedModel, ears: Ears
) -> None:
    ears.words = ["Mm-hmm."]
    model.will(LONG)
    async with call(dana, "continuous") as line:
        await line.send("text", text="Tell me")
        await speaking(line)
        await line.microphone(QUESTION, SILENCE)
        await line.until("voice", action="pause")
        await line.until("voice", action="resume")
    assert not line.seen("interrupted")
    assert len(line.seen("transcript")) == 1, "“mm-hmm” is not a message"


async def test_stop_means_stop(dana: Person, call: Call, model: ScriptedModel, ears: Ears) -> None:
    ears.words = ["Stop!"]
    model.will(LONG, "Yes?")
    async with call(dana, "continuous") as line:
        await line.send("text", text="Tell me")
        say = await speaking(line)
        await line.microphone(QUESTION, SILENCE)
        await line.until("interrupted", turn=say["turn"])
        await line.until("state", state="listening")
        assert len(model.requests) == 1, "nobody wants an answer to “stop”"
        await line.send("text", text="Something else")
        await line.listen()
    heard = str(model.requests[1].turns[-1])
    assert "Your last answer was interrupted" in heard
    assert "“…This is the first long sentence.”" in heard


async def test_asking_something_else_in_the_middle(dana: Person, call: Call, model: ScriptedModel, ears: Ears) -> None:
    ears.words = ["Only the urgent ones."]
    model.will(LONG, "One is urgent.")
    async with call(dana, "continuous") as line:
        await line.send("text", text="Tell me")
        first = await speaking(line)
        await line.microphone(QUESTION, SILENCE)
        await line.until("interrupted", turn=first["turn"])
        assert await line.listen() == "One is urgent."
        assert line.seen("say")[-1]["turn"] == first["turn"] + 1


async def test_asking_something_else_with_the_key(
    dana: Person, call: Call, model: ScriptedModel, ears: Ears, mouth: Mouth
) -> None:
    """The voice waits from the moment the key is pressed. The next answer must not wait as well."""
    ears.words, mouth.seconds = ["Only the urgent ones."], 3
    model.will(LONG, "One is urgent.")
    async with call(dana) as line:
        await line.send("text", text="Tell me")
        first = await speaking(line)
        await line.hold_the_key(QUESTION)
        await line.until("voice", action="pause")
        await line.until("interrupted", turn=first["turn"])
        assert await line.listen() == "One is urgent."


@pytest.mark.parametrize("mode", ["push_to_talk", "continuous"])
async def test_after_nothing_the_voice_goes_on_where_it_stopped(
    dana: Person, call: Call, model: ScriptedModel, ears: Ears, mode: str
) -> None:
    ears.words = [""]
    model.will(LONG)
    async with call(dana, mode) as line:
        await line.send("text", text="Tell me")
        await speaking(line)
        await (line.hold_the_key(SILENCE) if mode == "push_to_talk" else line.microphone(QUESTION, SILENCE))
        await line.until("nothing_heard")
        await line.until("voice", action="resume")
        await line.until("state", state="speaking")
    assert not line.seen("interrupted")


async def test_an_answer_that_ends_while_somebody_begins_to_speak(
    dana: Person, call: Call, model: ScriptedModel, ears: Ears
) -> None:
    """Between the two there is a network: the voice had just finished when it was asked to wait."""
    ears.words = ["And tomorrow?"]
    model.will("Nothing is due today.", "Two are due tomorrow.")
    async with call(dana, "continuous") as line:
        await line.send("text", text="What is due today?")
        say = await speaking(line)
        await line.microphone(QUESTION)
        await line.until("voice", action="pause")
        await line.send("playback", turn=say["turn"], state="done")
        await line.microphone(SILENCE)
        await line.until("transcript", text="And tomorrow?")
        assert await line.listen() == "Two are due tomorrow."


async def test_somebody_who_goes_on_speaking(dana: Person, call: Call, model: ScriptedModel, ears: Ears) -> None:
    """The answer to the first half does not talk over the second one."""
    ears.words = ["What is due today", "at Harbor Dental?"]
    model.will("Seven tasks are due.", "One is due.")
    async with call(dana, "continuous") as line:
        await line.microphone(QUESTION, SILENCE, QUESTION)
        await line.until("transcript", text="What is due today")
        await line.until("say", text="Seven tasks are due.")
        assert line.waits
        await line.microphone(SILENCE)
        await line.until("transcript", text="at Harbor Dental?")
        assert await line.listen() == "One is due."
    assert "did not hear your last answer" in str(model.requests[1].turns[-1])


async def test_choosing_the_other_mode_in_the_middle(
    dana: Person, call: Call, model: ScriptedModel, ears: Ears
) -> None:
    model.will(LONG)
    async with call(dana) as line:
        await line.send("text", text="Tell me")
        await speaking(line)
        await line.send("talk", action="start")
        await line.until("voice", action="pause")
        await line.send("mode", mode="continuous")
        await line.until("voice", action="resume")
        await line.until("state", state="speaking")


async def test_a_short_answer_to_a_question_of_the_model(
    dana: Person, call: Call, model: ScriptedModel, ears: Ears, mouth: Mouth
) -> None:
    """In the middle of an answer, "okay" only means "go on". But not when the question has come, or with the key."""
    question = "I have found two people with this name. Do you mean Dana Whitfield, from the Service Desk?"
    ears.words, mouth.seconds = ["Okay.", "Yes.", "Yes."], 3
    model.will(question, "She is on call.", question, "She is on call.")
    async with call(dana, "continuous") as line:
        await line.send("text", text="Is Dana there?")
        say = await speaking(line)
        await line.until("say.end")
        await line.microphone(WORD, SILENCE)
        await line.until("voice", action="resume")
        await line.send("playback", turn=say["turn"], sentence=1, state="started")
        await line.microphone(WORD, SILENCE)
        await line.until("transcript", text="Yes.")
        assert await line.listen() == "She is on call."
    async with call(dana) as line:
        await line.send("text", text="Is Dana there?")
        await speaking(line)
        await line.hold_the_key(WORD, SILENCE)
        await line.until("transcript", text="Yes.")
        assert await line.listen() == "She is on call."


async def test_the_button_interrupts_while_the_assistant_still_thinks(
    dana: Person, call: Call, model: ScriptedModel
) -> None:
    model.pause = 0.05
    model.will("word " * 100)
    async with call(dana) as line:
        await line.send("text", text="Tell me")
        for _ in range(3):
            await line.until("text.delta")
        await line.send("interrupt")
        await line.until("interrupted")
        await line.until("state", state="idle")
        answer = (await stored(dana, line))[-1]
    assert answer["stop_reason"] == "interrupted"
    assert 0 < text_of(answer).count("word") < 50


async def test_stopped_from_another_window(dana: Person, call: Call, model: ScriptedModel, ears: Ears) -> None:
    """The conversation is open as text as well, and somebody presses Stop there."""
    model.pause = 0.05
    model.will("This is the first sentence. " + "word " * 100, "Yes?")
    async with call(dana) as line:
        await line.send("text", text="Tell me")
        say = await line.until("say")
        await line.send("playback", turn=say["turn"], sentence=0, state="started")
        await line.until("text.delta")
        conversation = line.seen("run.started")[-1]["conversation"]["id"]
        assert (await dana.post(f"/chat/conversations/{conversation}/stop")).status_code == 204
        await line.until("interrupted", turn=say["turn"])
        await line.until("state", state="idle")
        assert (await stored(dana, line))[-1]["stop_reason"] == "interrupted"
        await line.send("text", text="Something else")
        assert await line.listen() == "Yes?"
    assert "Your last answer was interrupted" in str(model.requests[1].turns[-1])


async def test_a_browser_that_goes_away(dana: Person, call: Call, model: ScriptedModel) -> None:
    """Nobody listens anymore, so the assistant stops. What it has said so far is kept."""
    model.pause = 0.05
    model.will("word " * 100)
    async with call(dana) as line:
        await line.send("text", text="Tell me")
        for _ in range(3):
            await line.until("text.delta")
    for _ in range(100):
        messages = await stored(dana, line)
        if len(messages) == 2:
            break
        await asyncio.sleep(0.02)
    assert messages[1]["stop_reason"] == "interrupted"


async def test_a_question_in_the_last_moment(dana: Person, call: Call, model: ScriptedModel) -> None:
    """The connection breaks right after it. Nobody would get the answer, so the model is not asked for one."""
    model.pause = 0.05
    model.will("word " * 100, "Nobody hears this.")
    async with call(dana) as line:
        await line.send("text", text="Tell me")
        for _ in range(3):
            await line.until("text.delta")
        await line.send("text", text="Something else")
    await asyncio.sleep(0.5)
    assert len(model.requests) == 1
    assert [message["role"] for message in await stored(dana, line)] == ["user", "assistant"]


async def test_not_everything_is_made_in_advance(dana: Person, call: Call, model: ScriptedModel, mouth: Mouth) -> None:
    """Whoever interrupts a long answer should not have paid for all of it."""
    model.will(" ".join(f"This is the sentence with the number {number}." for number in range(10)))
    async with call(dana) as line:
        await line.send("text", text="Tell me")
        await line.quiet()
        assert len(mouth.said) == 3
        await line.send("playback", turn=1, sentence=2, state="started")
        await line.quiet()
        assert len(mouth.said) == 5


# --- Asking for an OK --------------------------------------------------------


async def test_yes_and_no_aloud(dana: Person, harbor: Client, call: Call, model: ScriptedModel, ears: Ears) -> None:
    ears.words = ["Yes, please.", "No, don't."]
    model.will(uses(PRINTER), "It is done.", uses(PRINTER), "All right.")
    async with call(dana, "continuous") as line:
        await line.send("text", text="The printer at Harbor is offline")
        question = await line.listen()
        assert question.startswith("Shall I create the task “Printer is offline” for Harbor Dental Group?")
        assert question.endswith("Priority: high. Team: Service Desk.")
        await line.until("state", state="awaiting_approval")
        assert await tasks() == 0
        await line.say(WORD)
        await line.until("transcript", text="Yes, please.")
        assert await line.listen() == "It is done."
        assert await tasks() == 1
        await line.send("text", text="Once more")
        await line.listen()
        await line.until("state", state="awaiting_approval")
        await line.say(WORD)
        assert await line.listen() == "All right."
    assert await tasks() == 1
    async with system_session("test") as db:
        log = await db.scalars(
            select(ActivityLog).where(ActivityLog.action.startswith("tool.")).order_by(ActivityLog.created_at)
        )
        assert [(row.action, row.via, row.data["decided_via"]) for row in log] == [
            ("tool.succeeded", "voice", "voice"),
            ("tool.declined", "voice", "voice"),
        ]


async def test_a_yes_that_came_before_the_question(
    dana: Person, harbor: Client, call: Call, model: ScriptedModel, ears: Ears
) -> None:
    """It was meant for something else, so it is no OK."""
    ears.words = ["Yes."]
    model.will(uses(PRINTER, text="I will write a ticket for that."), "Yes to what?")
    async with call(dana, "continuous") as line:
        await line.send("text", text="The printer at Harbor is offline")
        await speaking(line)
        await line.say(WORD)
        # The voice was still at the sentence before the question.
        assert (await line.until("voice"))["action"] == "pause"
        assert (await line.until("voice"))["action"] == "resume"
    assert await tasks() == 0


@pytest.mark.parametrize(
    ("said", "created"),
    [("Okay.", 0), ("Yes.", 0), ("Perfect!", 0), ("Go ahead.", 1), ("Yes, please.", 1), ("No!", 0)],
)
async def test_what_is_said_while_the_question_is_read(
    dana: Person, harbor: Client, call: Call, model: ScriptedModel, ears: Ears, mouth: Mouth, said: str, created: int
) -> None:
    """With an open microphone, "okay" often only means "go on". Then the question goes on, and stays open."""
    ears.words, mouth.seconds = [said, "Yes."], 5
    model.will(uses(PRINTER), "All right.")
    async with call(dana, "continuous") as line:
        await line.send("text", text="The printer at Harbor is offline")
        question = await speaking(line)
        await asyncio.sleep(0.5)
        await line.say(WORD)
        if created or said == "No!":
            await line.until("transcript", text=said)
            await line.until("interrupted")
            assert await line.listen() == "All right."
            assert await tasks() == created
            return
        await line.until("voice", action="pause")
        await line.until("voice", action="resume")
        assert await tasks() == 0
        assert len(line.seen("transcript")) == 1
        # When they have heard it, the same word counts.
        await line.send("playback", turn=question["turn"], state="done")
        await line.until("state", state="awaiting_approval")
        await line.say(WORD)
        assert await line.listen() == "All right."
    assert await tasks() == 1


async def test_a_yes_a_little_before_the_end_of_the_question(
    dana: Person, harbor: Client, call: Call, model: ScriptedModel, ears: Ears, mouth: Mouth
) -> None:
    """That is how people talk. And the time in which the voice was waiting does not count."""
    ears.words, mouth.seconds = ["Hm.", "Yes."], 2.5
    model.will(uses(PRINTER), "Done.")
    async with call(dana, "continuous") as line:
        await line.send("text", text="The printer at Harbor is offline")
        await speaking(line)
        await line.say(WORD)
        await line.until("voice", action="resume")
        await line.say(WORD)
        assert await line.listen() == "Done."
    assert await tasks() == 1


async def test_after_pressing_the_key_every_yes_counts(
    dana: Person, harbor: Client, call: Call, model: ScriptedModel, ears: Ears, mouth: Mouth
) -> None:
    """Nobody presses it just to show that they are listening."""
    ears.words, mouth.seconds = ["Yes."], 5
    model.will(uses(PRINTER), "Done.")
    async with call(dana) as line:
        await line.send("text", text="The printer at Harbor is offline")
        await speaking(line)
        await line.send("talk", action="start")
        await line.microphone(WORD, SILENCE)
        await line.send("talk", action="stop")
        await line.until("interrupted")
        assert await line.listen() == "Done."
    assert await tasks() == 1


TICKET = "I will write a ticket for that."


async def test_a_yes_with_the_key_before_the_question(
    dana: Person, harbor: Client, call: Call, model: ScriptedModel, ears: Ears, mouth: Mouth
) -> None:
    """It is too early. So the voice goes on to the question, and the next one counts."""
    ears.words, mouth.seconds = ["Yes.", "Yes."], 3
    model.will(uses(PRINTER, text=TICKET), "Done.")
    async with call(dana) as line:
        await line.send("text", text="The printer at Harbor is offline")
        say = await speaking(line)
        await line.until("say.end")
        await line.hold_the_key(WORD, SILENCE)
        await line.until("voice", action="resume")
        assert await tasks() == 0
        await line.send("playback", turn=say["turn"], sentence=1, state="started")
        await line.hold_the_key(WORD, SILENCE)
        await line.until("interrupted")
        assert await line.listen() == "Done."
    assert await tasks() == 1


@pytest.mark.parametrize("stop", ["the key", "Hold on."])
@pytest.mark.parametrize("has_begun", [False, True])
async def test_a_yes_after_the_voice_was_stopped(
    dana: Person, harbor: Client, call: Call, model: ScriptedModel, ears: Ears, mouth: Mouth, stop: str, has_begun: bool
) -> None:
    """Whoever stopped it before the question is asked again: nobody approves what they have not heard."""
    ears.words, mouth.seconds = ["Yes."] * 2 if stop == "the key" else [stop, "Yes.", "Yes."], 3
    model.will(uses(PRINTER, text=TICKET), "Done.")
    async with call(dana, "continuous") as line:
        await line.send("text", text="The printer at Harbor is offline")
        say = await speaking(line)
        await line.until("say.end")
        if has_begun:
            await line.send("playback", turn=say["turn"], sentence=1, state="started")
        await (line.send("interrupt") if stop == "the key" else line.say(WORD))
        await line.until("interrupted")
        await line.until("state", state="awaiting_approval")
        await line.say(WORD)
        if not has_begun:
            question = await line.listen()
            assert question.startswith("Shall I create the task “Printer is offline”")
            assert await tasks() == 0
            await line.say(WORD)
        await line.until("transcript", text="Yes.")
        assert await line.listen() == "Done."
    assert await tasks() == 1


async def test_what_is_done_is_not_asked_about_again(
    dana: Person, harbor: Client, call: Call, model: ScriptedModel
) -> None:
    """The task is there, and then the model does not answer."""
    model.will(uses(PRINTER), ModelError("The AI service does not answer.", code="llm_unavailable", retryable=False))
    async with call(dana) as line:
        await line.send("text", text="The printer at Harbor is offline")
        await line.listen()
        await line.send("text", text="yes")
        assert await line.listen() == "The AI service does not answer."
        await line.until("state", state="idle")
    assert await tasks() == 1


async def test_a_second_click_does_not_cut_off_the_answer(
    dana: Person, harbor: Client, call: Call, model: ScriptedModel
) -> None:
    model.pause = 0.02
    model.will(uses(PRINTER), "It is done.")
    async with call(dana) as line:
        await line.send("text", text="The printer at Harbor is offline")
        parts = (await completed(line))["parts"]
        question = await line.until("say.end")
        call_id = next(part["call"]["id"] for part in parts if part["type"] == "tool")
        for _ in range(3):
            await line.send("decision", call_id=call_id, approved=True)
        await line.send("text", text="yes")
        assert await line.listen() == "It is done."
    assert not line.seen("error") and line.seen("interrupted") == [question], "only the question"
    assert await tasks() == 1


async def test_a_yes_that_the_browser_has_understood(
    dana: Person, harbor: Client, call: Call, model: ScriptedModel
) -> None:
    """It comes as text, but it was spoken. So it matters when."""
    model.will(uses(PRINTER, text="I will write a ticket for that."), "Done.")
    async with call(dana, "continuous") as line:
        await line.send("text", text="The printer at Harbor is offline")
        await line.listen()
        await line.send("text", text="Yes.", spoken_ms=20_000)
        assert "transcript" not in await line.quiet()
        assert await tasks() == 0
        await line.send("text", text="Yes.", spoken_ms=0)
        assert await line.listen() == "Done."
    assert await tasks() == 1


async def test_one_yes_is_good_for_one_action(
    dana: Person, harbor: Client, call: Call, model: ScriptedModel, ears: Ears
) -> None:
    ears.words = ["Yes.", "Yes, go ahead.", "Yes."]
    scanner = ("create_task", {"title": "Scanner is slow", "client": "Harbor"})
    model.will(uses(PRINTER, scanner), "Both are written down.")
    async with call(dana, "continuous") as line:
        await line.send("text", text="The printer at Harbor is offline, and the scanner is slow")
        assert "“Printer is offline”" in await line.listen()
        await line.until("state", state="awaiting_approval")
        await line.say(WORD)
        second = await line.until("say")
        assert "“Scanner is slow”" in second["text"]
        # Said twice, but nobody has heard the second question yet.
        await line.microphone(WORD, SILENCE)
        await line.quiet(1)
        assert ears.words == ["Yes."] and await tasks() == 1
        for state in ("started", "done"):
            await line.send("playback", turn=second["turn"], sentence=1, state=state)
        await line.say(WORD)
        assert await line.listen() == "Both are written down."
    assert await tasks() == 2


def test_the_question() -> None:
    """People answer as soon as they have heard it. So what makes it special comes first."""

    def fact(label: str, value: str, before: str | None = None) -> dict[str, Any]:
        return {"label": label, "value": value, "before": before}

    call = ToolCall(
        label="Start the workflow “Billing setup” for Harbor",
        approval_reason="This workflow sends data to another system: billing.example.",
        preview=[fact("Client", "Harbor"), fact("Plan", "Basic"), fact("What will happen", "1. Order\n2. Bill")],
    )
    assert question_about(call) == (
        "This workflow sends data to another system: billing.example.",
        "Shall I start the workflow “Billing setup” for Harbor?",
        "Plan: Basic. The rest is on your screen.",
    )
    call = ToolCall(
        label="Change #1042 Token of the notebook",
        preview=[fact("Priority", "normal", "urgent"), fact("Comment", "no"), fact("Assigned to", "nobody yet")],
    )
    assert question_about(call) == (
        "",
        "Shall I change task 1042 Token of the notebook?",
        "Priority: normal, instead of urgent. Comment: no.",
    )
    call.preview = [fact(name, name) for name in ("One", "Two", "Three", "Four")]
    assert question_about(call)[2] == "One: One. Two: Two. Three: Three. The rest is on your screen."


async def test_yes_but(dana: Person, harbor: Client, call: Call, model: ScriptedModel, ears: Ears) -> None:
    ears.words = ["Yes, but make it urgent."]
    urgent = ("create_task", {**PRINTER[1], "priority": "urgent"})
    model.will(uses(PRINTER), uses(urgent), "Done.")
    async with call(dana, "continuous") as line:
        await line.send("text", text="The printer at Harbor is offline")
        await line.listen()
        await line.until("state", state="awaiting_approval")
        await line.say(WORD)
        question = await line.listen()
        assert "Priority: urgent." in question
        assert await tasks() == 0
        await line.send("text", text="ok")
        assert await line.listen() == "Done."
    async with system_session("test") as db:
        assert (await db.scalars(select(Task))).one().priority == "urgent"


async def test_the_button_on_the_card_works_too(dana: Person, harbor: Client, call: Call, model: ScriptedModel) -> None:
    model.will(uses(PRINTER), "Done.")
    async with call(dana) as line:
        await line.send("text", text="The printer at Harbor is offline")
        parts = (await completed(line))["parts"]
        call_id = next(part["call"]["id"] for part in parts if part["type"] == "tool")
        # Without waiting for the end of the question.
        await line.send("decision", call_id=call_id, approved=True)
        await line.until("interrupted")
        assert await line.listen() == "Done."
        # Twice is once.
        await line.send("decision", call_id=call_id, approved=True)
        assert (await line.until("error"))["code"] == "already_decided"
    assert await tasks() == 1


async def completed(line: Line) -> dict[str, Any]:
    """The next answer of the assistant."""
    while True:
        message = (await line.until("message.completed"))["message"]
        if message["role"] == "assistant":
            return message


async def test_a_question_that_is_still_open_is_asked_again(
    dana: Person, harbor: Client, call: Call, model: ScriptedModel
) -> None:
    model.will(uses(PRINTER), "Done.")
    events = read_events(await dana.post("/chat", json={"message": "The printer at Harbor is offline"}))
    conversation = events[0][1]["conversation"]["id"]
    async with call(dana, conversation_id=conversation) as line:
        assert (await line.listen()).startswith("Shall I create the task “Printer is offline”")
        await line.send("text", text="yes")
        assert await line.listen() == "Done."
    assert last(line.events, "tool.finished")["call"]["decided_via"] == "voice"
    assert await tasks() == 1


# --- When something does not work --------------------------------------------


async def test_a_speech_service_that_does_not_answer(
    dana: Person, call: Call, model: ScriptedModel, ears: Ears, mouth: Mouth
) -> None:
    ears.words = [SpeechError("connection refused by 10.0.0.7")]
    mouth.broken = True
    model.will("Hello.")
    async with call(dana, "continuous") as line:
        await line.microphone(QUESTION, SILENCE)
        error = await line.until("error")
        assert (error["code"], error["retryable"]) == ("speech_failed", True)
        assert "10.0.0.7" not in str(line.events)
        await line.until("state", state="listening")
        # Without a voice of our own, the browser reads it out.
        await line.send("text", text="Hi")
        await line.until("say", has_audio=True)
        await line.until("say", has_audio=False, text="Hello.")
    async with system_session("test") as db:
        errors = {event.kind: event.error for event in await db.scalars(select(UsageEvent))}
    assert (errors["stt"], errors["tts"], errors["llm"]) == ("speech_failed", "speech_failed", None)


async def test_a_browser_that_does_everything_itself(dana: Person, call: Call, model: ScriptedModel) -> None:
    model.will("Hello.")
    async with call(dana, "continuous") as line:
        assert line.seen("ready")[0]["stt"] == line.seen("ready")[0]["tts"] == "browser"
        await line.microphone(QUESTION, SILENCE)
        assert "transcript" not in await line.quiet()
        await line.send("text", text="Hi")
        assert (await line.until("say"))["has_audio"] is False


async def test_problems_are_said_aloud(
    dana: Person, morgan: Person, call: Call, model: ScriptedModel, ears: Ears, mouth: Mouth
) -> None:
    async with system_session("test data") as db:
        db.add(UsageEvent(kind="llm", purpose="chat", provider="x", model="x", user_id=dana.id, cost_micros=2_000_000))
        await db.commit()
    await morgan.patch("/admin/settings", json={"daily_budget_per_person": 1})
    async with call(dana) as line:
        await line.send("text", text="Hi")
        said = await line.listen()
        assert last(line.events, "error")["code"] == "budget_used_up"
        assert said.startswith("You have used up your budget")
        # That the money is gone must not cost more of it: the browser has a voice of its own.
        assert not line.seen("say")[-1]["has_audio"]
        await line.send("talk", action="start")
        await line.microphone(QUESTION, SILENCE)
        await line.send("talk", action="stop")
        assert (await line.until("error"))["code"] == "budget_used_up"
    assert not model.requests and not ears.heard and not mouth.said


async def test_somebody_who_is_signed_out(dana: Person, morgan: Person, call: Call, model: ScriptedModel) -> None:
    async with call(dana) as line:
        await morgan.patch(f"/admin/people/{dana.id}", json={"is_active": False})
        assert (await line.until("goodbye"))["reason"] == "signed_out"
        with pytest.raises(websockets.ConnectionClosed):
            await line.next()


async def test_signing_out_ends_the_voice_of_this_browser_only(
    dana: Person, anonymous: httpx.AsyncClient, call: Call, model: ScriptedModel
) -> None:
    body = {"email": dana.user.email, "password": PASSWORD}
    assert (await anonymous.post("/api/v1/auth/login", json=body)).status_code == 200
    model.will("Still here.")
    async with call(dana) as line:
        assert (await anonymous.post("/api/v1/auth/logout")).status_code == 204
        await line.send("text", text="Are you there?")
        assert await line.listen() == "Still here."
        assert (await dana.post("/auth/logout")).status_code == 204
        assert (await line.until("goodbye"))["reason"] == "signed_out"


async def test_nobody_is_there_anymore(dana: Person, call: Call, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "voice_idle_minutes", 0)
    async with call(dana) as line:
        assert (await line.next(8))[0] == "state"
        assert (await line.next(8)) == ("goodbye", {"reason": "idle"})


# --- What was said -----------------------------------------------------------


def feed(listener: Listener, pcm: bytes) -> list[Any]:
    return [event for start in range(0, len(pcm), 640) for event in listener.feed(pcm[start : start + 640])]


def test_where_speech_begins_and_ends() -> None:
    listener = Listener(pause_ms=700, max_seconds=60)
    events = feed(listener, SILENCE * 2 + QUESTION + SILENCE)
    assert [type(event) for event in events] == [Began, Paused, Ended]
    ended = events[-1]
    assert 1.5 < len(ended.pcm) / SECOND < 3
    assert 690 <= ended.silence_ms <= 740
    # Somebody who thinks for a moment has not finished.
    events = feed(listener, QUESTION + SILENCE[: SECOND // 10] + QUESTION + SILENCE)
    assert [type(event) for event in events] == [Began, Paused, WentOn, Paused, Ended]


def test_what_is_not_speech() -> None:
    import random

    noise = random.Random(1)
    hiss = b"".join(struct.pack("<h", noise.randint(-600, 600)) for _ in range(32_000))
    listener = Listener(pause_ms=700, max_seconds=60)
    assert feed(listener, hiss + SILENCE) == []
    recording = HeldRecording(max_seconds=60)
    recording.add(hiss)
    assert recording.finish() is None


def test_nobody_speaks_faster_than_time_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 0.0
    monkeypatch.setattr("app.services.speech.listening.monotonic", lambda: now)
    real_time, second = RealTime(), bytes(SECOND)
    # A program could send hours of silence. After a hiccup of the network, some seconds are fine.
    assert [real_time.admits(second) for _ in range(30)].count(True) == 20
    now = 5.0
    assert [real_time.admits(second) for _ in range(30)].count(True) == 5
    for now in range(6, 600):
        assert real_time.admits(second), now


def test_a_recording_that_never_ends() -> None:
    recording = HeldRecording(max_seconds=1)
    assert recording.add(QUESTION[:20_000]) is True
    assert recording.add(QUESTION) is False
    assert len(recording.finish() or b"") == SECOND
    listener = Listener(pause_ms=700, max_seconds=2)
    assert Ended in [type(event) for event in feed(listener, QUESTION * 4)]


@pytest.mark.parametrize(
    ("said", "meant"),
    [
        ("Yes.", True),
        ("Yeah, go ahead!", True),
        ("Yes, please do that.", True),
        ("Yes please, thank you very much!", True),
        ("Okay, yes, go ahead and create it.", True),
        ("Sure, that would be great, thanks.", True),
        ("Please do.", True),
        ("Fine, let’s do it", True),
        ("Yeah, you can.", True),
        ("Okay, do it, please.", True),
        ("Uh, yes", True),
        ("That's right.", True),
        ("Yes, but make it urgent", None),
        ("Yes, create the one for Harbor Dental", None),
        # The first words of something longer, a yes to a question that was not asked, or both at once.
        ("Do", None),
        ("You can", None),
        ("Yes, cancel it", None),
        ("No, do it", None),
        ("That's okay", None),
        ("Please", None),
        ("Thanks", None),
        ("Approved?", None),
        ("OK?", None),
        ("ok 👎", None),
        ("Yes…", True),
        ("No.", False),
        ("No, don’t do it", False),
        ("No, please don’t.", False),
        ("Please cancel that", False),
        ("No no, leave it, thanks", False),
        ("Never mind, thanks", False),
        ("Nobody", None),
        ("Yesterday", None),
        ("What was the question?", None),
        ("", None),
    ],
)
def test_what_counts_as_an_ok(said: str, meant: bool | None) -> None:
    assert read_decision(said) is meant


def test_small_words() -> None:
    orders = (
        "Go ahead!",
        "Okay, do it.",
        "Yes, please.",
        "Approved",
        "Sure, go for it",
        "Yes, create it",
        "Please do.",
    )
    assert all(is_order(said) for said in orders)
    assert not any(is_order(said) for said in ("Okay.", "Yes.", "Right", "Sure", "Yeah, yeah", "Perfect"))
    assert is_stop("Stop talking!") and is_stop("Wait.") and not is_stop("Stop the backup at Harbor")
    assert is_listening_noise("Mm-hmm.") and is_listening_noise("Okay.") and not is_listening_noise("Okay, and then?")


@pytest.mark.parametrize(
    ("written", "spoken"),
    [
        ("**Two** tasks are `open`.", "Two tasks are open."),
        ("See [#1041](/tasks/1041).", "See task 1041."),
        ("Task #1041 is done", "Task 1041 is done"),
        ("# Title\n- one\n- two", "Title one two"),
        ("Go to https://status.example/x?y=1 now", "Go to the link on your screen now"),
        ("| A | B |\n|---|---|\n| 1 | 2 |", ", A, B,, 1, 2,"),
        ("Done ✅ 🎉", "Done"),
        ("5 * 3 and snake_case_name", "5 * 3 and snake_case_name"),
        ("[whispers] <b>hi</b>", "whispers b hi /b"),
    ],
)
def test_what_a_voice_can_read(written: str, spoken: str) -> None:
    assert speakable(written) == spoken


def test_sentences() -> None:
    sentences = Sentences()
    pieces: list[str] = []
    text = "Dr. Lee called at 9 a.m. about the outage. It is fixed! Is that all? Yes"
    for letter in text:
        pieces += sentences.add(letter)
    pieces += sentences.finish()
    assert " ".join(pieces) == text
    assert pieces[0].startswith("Dr. Lee called")
    # A long first sentence begins to sound at its first comma.
    early = Sentences()
    text = "The backup of Harbor Dental failed three times during this night, because the disk is full. "
    begun = [piece for word in text.split() for piece in early.add(word + " ")]
    assert begun == ["The backup of Harbor Dental failed three times during this night,", "because the disk is full."]
    link = Sentences().add(
        "Please have a look at [the runbook, which explains, all of it](/knowledge/1), and then call"
    )
    assert all("knowledge" not in piece for piece in link)
