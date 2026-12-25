"""A spoken conversation: the microphone comes in, the voice goes out, the assistant is in between.

    microphone -> what was said (VAD) -> text (STT) -> assistant with its tools -> sentences -> voice (TTS)

Everything overlaps. The first sentence is read out while the assistant still writes the
second, and the microphone stays open all the time, so that people can interrupt. What
people do arrives in one queue and is worked off in order; an interruption only cancels
the turn that is running. The conversation itself is an ordinary one: it is stored like
a written one and can go on in writing.
"""

import asyncio
import json
import logging
import re
import struct
import time
from collections.abc import Callable, Coroutine
from contextlib import suppress
from dataclasses import dataclass, field, replace
from functools import partial
from typing import Any
from uuid import UUID

from fastapi import WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from app.core.actor import Via
from app.core.config import get_settings
from app.core.db import user_session
from app.core.deps import Claims, actor_for, client_ip, load_user
from app.core.errors import AppError, RateLimited, Unauthorized, unexpected
from app.core.language import reader, say, told
from app.core.redis import SESSIONS_ENDED, check_rate_limit, get_redis, user_channel
from app.core.sse import Emit, finish_anyway
from app.models import ToolCall, User
from app.schemas.voice import (
    CLIENT_MESSAGE,
    ChangeMode,
    Decision,
    Interrupt,
    Mute,
    Playback,
    SaidText,
    Start,
    Talk,
    VoiceState,
)
from app.services import (
    agent_service,
    assistant_service,
    client_service,
    conversation_service,
    directory_service,
    usage_service,
)
from app.services.agent_service import Assignment
from app.services.llm.factory import get_provider
from app.services.speech import factory
from app.services.speech.base import RATE_IN, RATE_OUT, SpeechError, Synthesizer, Transcriber
from app.services.speech.listening import Began, HeldRecording, Listener, Paused, RealTime, WentOn
from app.services.speech.text import Sentences, is_listening_noise, is_order, is_stop, read_decision, speakable

logger = logging.getLogger(__name__)

# The browser sends pieces of 20 to 100 ms. This is two seconds.
_MOST_BYTES = 64_000
# How many sentences are made ahead of the one that can be heard. More would cost money when somebody interrupts.
_AHEAD = 2
_UTTERANCES_PER_MINUTE = 40
# What waits to be worked off, or to be sent. More than that is no conversation.
_MOST_WAITING = 12
_MOST_UNSENT = 4_000
_MOST_NONSENSE = 10
# People begin to answer a little before a question has ended, and a recording begins a little before the first word.
_OVERLAP_SECONDS = 1.0
# How fast the voice of a browser reads. Nobody tells us.
_LETTERS_PER_SECOND = 15
_NOT_UNDERSTOOD = say("I could not hear you, because the speech service does not answer. Please try again, or type.")

type Work = Callable[[Emit, Assignment], Coroutine[Any, Any, None]]


@dataclass(frozen=True, slots=True)
class _Heard:
    pcm: bytes
    # When the first and the last word were spoken, on the monotonic clock.
    began: float
    ended: float
    in_passing: bool
    # Already on its way, if the end was foreseeable.
    transcript: asyncio.Task[str] | None = None


@dataclass(frozen=True, slots=True)
class _Said:
    text: str
    # The first word is unknown when it was typed.
    began: float | None
    ended: float
    # An open microphone also hears the "okay" of somebody who only shows that they are listening.
    in_passing: bool = False
    stt_ms: int | None = None


@dataclass(frozen=True, slots=True)
class _Decided:
    call_id: UUID
    approved: bool


@dataclass
class _Turn:
    """One answer of the assistant, from the last word of the person to the last word of the voice."""

    number: int
    asked_at: float
    stt_ms: int | None = None
    # What the person said. A new conversation gets it as its title.
    asked: str = ""
    # The action that somebody has just decided about.
    decides: UUID | None = None
    pieces: asyncio.Queue[str | None] = field(default_factory=asyncio.Queue)
    piece_count: int = 0
    writing: Sentences = field(default_factory=Sentences)
    # True when the text of the current message has been streamed, so it must not be read out again.
    has_streamed: bool = False
    # What has been sent to the browser, and the number of the sentence that can be heard.
    spoken: list[str] = field(default_factory=list)
    is_all_sent: bool = False
    playing: int | None = None
    is_audible: bool = False
    all_heard: asyncio.Event = field(default_factory=asyncio.Event)
    moved: asyncio.Event = field(default_factory=asyncio.Event)
    # The number of the sentence that asks for an OK, since when it can be heard, and when it was over.
    question_at: int | None = None
    question_since: float | None = None
    question_until: float | None = None
    paused_seconds: float = 0
    # How long every sentence takes to say, as far as it is known.
    seconds: list[float] = field(default_factory=list)
    # A refusal because of too many questions, or too much money: saying it must not cost anything.
    is_refused: bool = False
    running_tools: set[str] = field(default_factory=set)
    answer_id: UUID | None = None
    first_audio_ms: int | None = None
    # The assistant is still at work, and not only the voice.
    is_thinking: bool = False
    # Somebody has interrupted it. Whatever is still written will not be read out.
    is_over: bool = False
    # Everything has been said, and heard.
    is_complete: bool = False

    def say(self, *pieces: str) -> None:
        for piece in () if self.is_over else pieces:
            self.pieces.put_nowait(piece)
            self.piece_count += 1

    def end_of_question(self) -> float:
        """When it was over, or will be."""
        assert self.question_at is not None and self.question_since is not None
        length = self.seconds[self.question_at] or len(self.spoken[self.question_at]) / _LETTERS_PER_SECOND
        expected = self.question_since + length + self.paused_seconds
        return min(expected, self.question_until or expected)

    def take_back(self) -> None:
        """Forget what is not being read out yet."""
        self.writing = Sentences()
        while not self.pieces.empty():
            self.pieces.get_nowait()
            self.piece_count -= 1

    def what_was_heard(self) -> str | None:
        """For the assistant, when somebody has interrupted it."""
        if self.is_complete or not self.spoken:
            return None
        if self.playing is None:
            return "The person went on speaking and did not hear your last answer."
        heard = " ".join(self.spoken[: self.playing + 1])
        return f"Your last answer was interrupted. The person heard it until about here: “…{heard[-160:]}”"


class VoiceSession:
    def __init__(self, websocket: WebSocket, claims: Claims, user: User, start: Start) -> None:
        settings = get_settings()
        self._websocket = websocket
        self._claims = claims
        self._actor = actor_for(user, via=Via.VOICE, ip=client_ip(websocket), session_id=claims.session_id)
        self._mode = start.mode
        self._conversation_id = start.conversation_id
        self._config_version: int | None = None
        # None: the browser does it.
        self._transcriber: Transcriber | None = None
        self._synthesizer: Synthesizer | None = None
        self._hints: list[str] = []

        self._listener = Listener(pause_ms=settings.voice_pause_ms, max_seconds=settings.voice_max_utterance_seconds)
        self._recording: HeldRecording | None = None
        self._recording_since = 0.0
        self._muted = False
        # How many recordings are waiting to be understood.
        self._not_understood = 0
        self._early_transcript: asyncio.Task[str] | None = None

        self._real_time = RealTime()
        self._nonsense = 0

        self._inbox: asyncio.Queue[_Heard | _Said | _Decided] = asyncio.Queue()
        self._outbox: asyncio.Queue[str | bytes] = asyncio.Queue()
        self._turn: _Turn | None = None
        self._turn_task: asyncio.Task[None] | None = None
        self._turn_number = 0
        # Actions that wait for an OK, by the id of the call, in the order in which they are asked about.
        self._open: dict[str, dict[str, Any]] = {}
        self._remark: str | None = None
        self._state: VoiceState | None = None
        # Since when the voice waits because somebody has started to speak. The browser waits as well, and as long.
        self._paused_since: float | None = None
        self._is_between_turns = False
        self._last_sign_of_life = time.monotonic()

    # --- The session ---------------------------------------------------------

    async def run(self) -> None:
        self._transcriber = await factory.make_transcriber()
        self._synthesizer = await factory.make_synthesizer()
        async with user_session(self._actor) as db:
            if self._conversation_id:
                conversation = await conversation_service.read(db, self._actor, self._conversation_id)
                if conversation.messages:
                    self._remember_questions(conversation.messages[-1].model_dump(mode="json"))
            people = await directory_service.list_colleagues(db)
            self._hints = [
                *await client_service.names_for_speech(db, self._actor),
                *(person.full_name for person in people),
            ]
        self._send(
            "ready",
            conversation_id=self._conversation_id,
            stt="server" if self._transcriber else "browser",
            tts="server" if self._synthesizer else "browser",
        )
        self._show_state()
        if self._open:
            await self._begin(None, time.monotonic())
        jobs = [asyncio.create_task(job) for job in (self._receive(), self._deliver(), self._work(), self._watch())]
        try:
            done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
            for job in done:
                job.result()
        except WebSocketDisconnect:
            pass
        finally:
            await finish_anyway(self._end(jobs))

    async def _end(self, jobs: list[asyncio.Task[None]]) -> None:
        # A question that is still waiting must not begin another turn. Nobody is there for it.
        for job in jobs:
            job.cancel()
        # What the assistant has said so far belongs into the conversation.
        await self._stop_turn()
        self._drop_early_transcript()
        await asyncio.gather(*jobs, return_exceptions=True)
        with suppress(Exception):
            if self._transcriber:
                await self._transcriber.close()
            if self._synthesizer:
                await self._synthesizer.close()

    async def _watch(self) -> None:
        """Ends the session when nobody is there anymore, or when the person has been signed out."""
        idle_seconds = get_settings().voice_idle_minutes * 60
        assert self._actor.user_id is not None
        async with get_redis().pubsub(ignore_subscribe_messages=True) as pubsub:
            await pubsub.subscribe(user_channel(self._actor.user_id))
            while True:
                message = await pubsub.get_message(timeout=5)
                if message and json.loads(message["data"])["type"] == SESSIONS_ENDED:
                    try:
                        await load_user(*self._claims)
                    except Unauthorized:
                        return self._say_goodbye("signed_out")
                if self._is_busy:
                    self._last_sign_of_life = time.monotonic()
                elif time.monotonic() - self._last_sign_of_life > idle_seconds:
                    return self._say_goodbye("idle")

    def _say_goodbye(self, reason: str) -> None:
        self._send("goodbye", reason=reason)

    async def flush(self) -> None:
        """Send what is left when the session has ended."""
        while not self._outbox.empty():
            await self._put_on_the_wire(self._outbox.get_nowait())

    # --- Between browser and server ------------------------------------------

    def _send(self, kind: str, /, **data: Any) -> None:
        self._outbox.put_nowait(json.dumps({"type": kind, **data}, ensure_ascii=False, default=str))

    async def _deliver(self) -> None:
        while True:
            await self._put_on_the_wire(await self._outbox.get())

    async def _put_on_the_wire(self, message: str | bytes) -> None:
        try:
            if isinstance(message, bytes):
                await self._websocket.send_bytes(message)
            else:
                await self._websocket.send_text(message)
        except RuntimeError as exc:
            # What Starlette says when the connection has been closed already.
            raise WebSocketDisconnect from exc

    async def _receive(self) -> None:
        while True:
            message = await self._websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
            try:
                if (pcm := message.get("bytes")) is None:
                    self._handle(CLIENT_MESSAGE.validate_json(message.get("text") or ""))
                elif len(pcm) > _MOST_BYTES:
                    self._reject(f"{len(pcm)} bytes of audio")
                elif self._real_time.admits(pcm):
                    self._hear(pcm)
            except ValidationError as exc:
                self._reject(str(exc.errors(include_input=False, include_url=False)))
            if self._nonsense >= _MOST_NONSENSE or self._outbox.qsize() > _MOST_UNSENT:
                logger.warning("voice connection ended: this is no browser of ours")
                return

    def _reject(self, reason: str) -> None:
        self._nonsense += 1
        if self._nonsense == 1:
            logger.info("unknown voice message", extra={"reason": reason[:300]})
        text = say("The browser sent something unexpected.")
        self._send("error", code="unknown_message", message=told(text), retryable=False)

    def _take_in(self, item: _Heard | _Said | _Decided) -> bool:
        if self._inbox.qsize() >= _MOST_WAITING:
            text = say("You are faster than I am. Please wait a moment.")
            self._send("error", code="too_fast", message=told(text), retryable=True)
            return False
        self._inbox.put_nowait(item)
        return True

    def _handle(self, message: Any) -> None:
        self._last_sign_of_life = time.monotonic()
        match message:
            case Talk(action="start"):
                self._recording = HeldRecording(max_seconds=get_settings().voice_max_utterance_seconds)
                self._recording_since = time.monotonic()
                self._pause()
            case Talk(action="stop"):
                self._finish_recording()
            case Talk(action="cancel"):
                self._recording = None
                self._resume()
            case ChangeMode(mode=mode):
                self._mode, self._recording = mode, None
                self._listener.reset()
                self._resume()
            case Mute(muted=muted):
                self._muted = muted
                self._listener.reset()
                self._resume()
            case SaidText(text=text, spoken_ms=spoken_ms):
                now = time.monotonic()
                began = None if spoken_ms is None else now - spoken_ms / 1000
                self._take_in(_Said(text, began, now, in_passing=self._mode == "continuous"))
            case Decision(call_id=call_id, approved=approved):
                self._take_in(_Decided(call_id, approved))
            case Interrupt():
                self._interrupt()
            case Playback():
                self._follow(message)
        self._show_state()

    def _follow(self, message: Playback) -> None:
        """The browser tells how far it is with reading out."""
        turn, now = self._turn, time.monotonic()
        if turn is None or message.turn != turn.number:
            return
        is_done = message.state == "done"
        if turn.question_since is not None and (is_done or message.sentence > (turn.question_at or 0)):
            turn.question_until = turn.question_until or now
        if is_done:
            turn.is_audible = False
            turn.all_heard.set()
        else:
            turn.playing, turn.is_audible = message.sentence, True
            if turn.question_at is not None and message.sentence >= turn.question_at:
                turn.question_since = turn.question_since or now
        turn.moved.set()
        self._listener.over_voice = turn.is_audible

    # --- Listening -----------------------------------------------------------

    def _hear(self, pcm: bytes) -> None:
        if self._transcriber is None or self._muted:
            return
        if self._recording is not None:
            if not self._recording.add(pcm):
                self._finish_recording()
            return
        if self._mode != "continuous":
            return
        for event in self._listener.feed(pcm):
            self._last_sign_of_life = now = time.monotonic()
            match event:
                case Began():
                    self._pause()
                case Paused():
                    self._early_transcript = asyncio.create_task(self._transcribe(event.pcm))
                case WentOn():
                    self._drop_early_transcript()
                case _:
                    began, ended = now - len(event.pcm) / 2 / RATE_IN, now - event.silence_ms / 1000
                    self._wait_for(_Heard(event.pcm, began, ended, True, self._early_transcript))
        self._show_state()

    def _wait_for(self, heard: _Heard) -> None:
        if self._take_in(heard):
            self._not_understood += 1
            self._early_transcript = None
        else:
            self._drop_early_transcript()
            self._resume()

    def _drop_early_transcript(self) -> None:
        if self._early_transcript:
            self._early_transcript.cancel()
            # Nobody will ask for its result anymore, and a failure is not worth a warning.
            self._early_transcript.add_done_callback(lambda task: task.cancelled() or task.exception())
            self._early_transcript = None

    def _finish_recording(self) -> None:
        if self._recording is None:
            return
        pcm, self._recording = self._recording.finish(), None
        if pcm:
            self._wait_for(_Heard(pcm, self._recording_since, time.monotonic(), False))
        else:
            self._send("nothing_heard")
            self._resume()
        self._show_state()

    @property
    def _is_spoken_to(self) -> bool:
        """Somebody is speaking, or has spoken, and it is not clear yet what they said."""
        is_speaking = self._recording is not None or self._listener.hears
        return is_speaking or self._not_understood > 0 or not self._inbox.empty()

    def _pause(self) -> None:
        """Somebody starts to speak: be quiet at once. Whether they meant us is clear when we know what they said."""
        if self._paused_since is None:
            self._paused_since = time.monotonic()
            self._send("voice", action="pause")

    def _resume(self) -> None:
        if self._paused_since is None or self._is_spoken_to:
            return
        if self._turn and self._turn.question_since is not None:
            self._turn.paused_seconds += time.monotonic() - self._paused_since
        self._paused_since = None
        self._send("voice", action="resume")

    # --- Reacting ------------------------------------------------------------

    async def _work(self) -> None:
        while True:
            match await self._inbox.get():
                case _Heard() as heard:
                    await self._understand(heard)
                case _Said() as said:
                    await self._react(said)
                case _Decided() as decided if not self._is_being_decided(decided.call_id):
                    await self._carry_out(decided, time.monotonic())
            # Now it is clear what they wanted. If it was nothing, the voice goes on where it stopped.
            self._resume()
            self._show_state()

    def _account(self) -> usage_service.Account:
        return usage_service.Account(self._actor, "voice", self._conversation_id, self._config_version)

    async def _transcribe(self, pcm: bytes) -> str:
        assert self._transcriber is not None
        await usage_service.require_budget(self._actor)
        await check_rate_limit(
            f"speech:{self._actor.user_id}",
            limit=_UTTERANCES_PER_MINUTE,
            window_seconds=60,
            message=say("You are speaking to me very often. Please wait a moment."),
        )
        return await usage_service.transcribe(self._transcriber, pcm, self._hints, self._account())

    async def _understand(self, heard: _Heard) -> None:
        self._show_state()
        text, started = "", time.monotonic()
        try:
            text = await (heard.transcript or self._transcribe(heard.pcm))
        except SpeechError as exc:
            logger.warning(
                "not transcribed",
                extra={"provider": self._transcriber and self._transcriber.name, "reason": str(exc)[:300]},
            )
            self._send("error", code="speech_failed", message=told(_NOT_UNDERSTOOD), retryable=True)
        except AppError as exc:
            self._send("error", code=exc.code, message=told(exc.message), retryable=exc.retryable)
        finally:
            self._not_understood -= 1
        if any(letter.isalnum() for letter in text):
            stt_ms = round((time.monotonic() - started) * 1000)
            await self._react(_Said(text, heard.began, heard.ended, heard.in_passing, stt_ms))
        else:
            self._send("nothing_heard")

    async def _react(self, said: _Said) -> None:
        text, is_spoken = said.text, said.began is not None
        call = UUID(next(iter(self._open))) if self._open else None
        # What is spoken is recognized as English. What is typed can be in their own language.
        decision = read_decision(text, reader.get() if said.began is None else "en") if call else None
        if call and decision is not None:
            if self._is_being_decided(call):
                return
            if self._answers_the_question(said, decision):
                self._send("transcript", text=text)
                await self._carry_out(_Decided(call, decision), said.ended, said.stt_ms)
                # The question did not have to be heard to its end.
                self._remark = None
                return
            if decision:
                # Too early: it was meant for what came before. They can say it again when they know the question.
                if not self._is_question_known():
                    await self._begin(None, said.ended)
                return
        if is_spoken and self._is_busy:
            if is_stop(text):
                self._interrupt()
                return
            # Nobody presses the key just to show that they are listening.
            if said.in_passing and is_listening_noise(text) and (self._open or not self._is_asking()):
                return
        self._send("transcript", text=text)
        await self._begin(partial(self._answer, text=text), said.ended, said.stt_ms, text)

    async def _carry_out(self, decided: _Decided, asked_at: float, stt_ms: int | None = None) -> None:
        work = partial(self._decide, call_id=decided.call_id, approved=decided.approved)
        await self._begin(work, asked_at, stt_ms, decides=decided.call_id)

    def _is_being_decided(self, call_id: UUID) -> bool:
        """A second click, or another "yes", must not interrupt what the first one has started."""
        turn = self._turn
        return self._is_busy and turn is not None and turn.is_thinking and turn.decides == call_id

    def _answers_the_question(self, said: _Said, decision: bool) -> bool:
        """Typed words refer to what is on the screen. Spoken ones only count if they came after the question, and
        that is the question of this turn: with a second one open, nobody approves both with one “yes, yes”."""
        if said.began is None:
            return True
        turn = self._turn
        if turn is None or turn.question_since is None:
            return False
        since = turn.question_since
        if decision and said.in_passing and not is_order(said.text):
            since = turn.end_of_question() - _OVERLAP_SECONDS
        return said.began >= since

    def _is_question_known(self) -> bool:
        """They have heard it, or will. They never will if somebody has stopped the voice before."""
        turn = self._turn
        return turn is not None and (turn.question_since is not None or (self._is_busy and not turn.is_over))

    def _is_asking(self) -> bool:
        """The voice is at its last sentence, and that is a question. Whoever says "okay" now answers it."""
        turn = self._turn
        if turn is None or not turn.is_all_sent or turn.playing is None:
            return False
        return turn.playing == len(turn.spoken) - 1 and turn.spoken[-1].rstrip("”\"’')").endswith("?")

    async def _answer(self, emit: Emit, assignment: Assignment, text: str) -> None:
        # Whatever was still open is settled by the assistant when it gets a new message.
        self._open.clear()
        remarks, self._remark = [self._remark] if self._remark else [], None
        await agent_service.answer(emit, assignment, text, remarks)

    async def _decide(self, emit: Emit, assignment: Assignment, call_id: UUID, approved: bool) -> None:
        # The question stays open until the tool begins. If it never does, it is asked again.
        try:
            await agent_service.decide(emit, assignment, call_id, approved=approved)
        except AppError as exc:
            if exc.code == "already_decided":
                # Somebody was faster, in another window.
                self._open.clear()
            raise

    # --- A turn --------------------------------------------------------------

    @property
    def _is_busy(self) -> bool:
        return self._turn_task is not None and not self._turn_task.done()

    async def _begin(
        self,
        work: Work | None,
        asked_at: float,
        stt_ms: int | None = None,
        asked: str = "",
        decides: UUID | None = None,
    ) -> None:
        self._is_between_turns = True
        try:
            await self._stop_turn()
            self._turn_number = (self._turn_number + 1) & 0xFFFF
            self._turn = _Turn(self._turn_number, asked_at, stt_ms, asked, decides, is_thinking=work is not None)
            self._turn_task = asyncio.create_task(self._do_turn(self._turn, work))
        finally:
            self._is_between_turns = False
        if self._is_spoken_to:
            # They went on speaking in the meantime.
            self._pause()
        self._show_state()

    def _interrupt(self) -> None:
        """Does not wait for the end of the turn, which may still have to save something."""
        turn, task = self._turn, self._turn_task
        if turn is None or task is None or task.done() or task.cancelling():
            return
        self._silence(turn)
        task.cancel()

    def _silence(self, turn: _Turn) -> None:
        self._remark = turn.what_was_heard() or self._remark
        self._send("interrupted", turn=turn.number)
        turn.take_back()
        turn.is_over = True
        turn.question_until = turn.question_until or time.monotonic()
        turn.is_audible = self._listener.over_voice = False
        self._paused_since = None

    async def _stop_turn(self) -> None:
        self._interrupt()
        if self._turn_task is not None and not self._turn_task.done():
            await asyncio.wait([self._turn_task])
        self._turn = None

    async def _do_turn(self, turn: _Turn, work: Work | None) -> None:
        voice = asyncio.create_task(self._speak(turn))
        try:
            if work:
                await self._think(turn, work)
            if self._open:
                await self._ask(turn, UUID(next(iter(self._open))))
            turn.pieces.put_nowait(None)
            await voice
            turn.running_tools.clear()
            if turn.spoken:
                await self._until_heard(turn)
            turn.is_complete = True
        except asyncio.CancelledError:
            # "Stop" in another window ends the turn as well. Then this browser is still talking.
            if not turn.is_over:
                self._silence(turn)
            raise
        finally:
            voice.cancel()
            await asyncio.wait([voice])
            turn.is_audible = self._listener.over_voice = False
            await finish_anyway(self._save_timings(turn))
            # A turn that was stopped is replaced by the next one, which then shows its own state.
            asyncio.get_running_loop().call_soon(self._show_state)

    async def _until_heard(self, turn: _Turn) -> None:
        """The browser says when it is done. If it does not, it has probably fallen asleep. But when the voice waits
        because somebody speaks, that takes as long as they want."""
        patience = 15 + max(sum(turn.seconds), sum(map(len, turn.spoken)) / 8)
        while not turn.all_heard.is_set():
            try:
                await asyncio.wait_for(turn.all_heard.wait(), patience)
            except TimeoutError:
                if self._paused_since is None:
                    return

    async def _think(self, turn: _Turn, work: Work) -> None:
        try:
            # Looked up again for every turn: a conversation can last longer than a permission.
            user = await load_user(*self._claims)
            self._actor = replace(actor_for(user, via=Via.VOICE), ip=self._actor.ip, session_id=self._actor.session_id)
            await work(partial(self._pass_on, turn), await self._assignment(turn))
        except AppError as exc:
            self._send("error", code=exc.code, message=told(exc.message), retryable=exc.retryable)
            turn.is_refused = isinstance(exc, RateLimited)
            turn.say(speakable(exc.message))
        except Exception:
            logger.exception("voice turn failed")
            self._send("error", code="internal_error", message=told(unexpected()), retryable=True)
            turn.say("Sorry, that did not work because of a technical problem.")
        finally:
            turn.is_thinking = False

    async def _assignment(self, turn: _Turn) -> Assignment:
        actor = self._actor
        provider = get_provider()
        await check_rate_limit(
            f"assistant:{actor.user_id}",
            limit=get_settings().messages_per_minute,
            window_seconds=60,
            message=say("You are sending messages very quickly. Please wait a moment."),
        )
        async with user_session(actor) as db:
            setup = await assistant_service.current(db)
            self._config_version = setup.version
            if self._conversation_id:
                conversation = await conversation_service.find(db, actor, self._conversation_id)
            else:
                conversation = await conversation_service.start(db, actor, turn.asked)
                self._conversation_id = conversation.id
        return Assignment(provider, setup, actor, conversation)

    def _pass_on(self, turn: _Turn, event: str, /, **data: Any) -> None:
        """Every event of the assistant goes to the screen, and what it says also to the voice."""
        self._send(event, **data)
        match event:
            case "text.delta":
                turn.has_streamed = True
                turn.say(*turn.writing.add(data["text"]))
            case "text.reset":
                turn.take_back()
            case "note":
                turn.say(*turn.writing.finish(), *filter(None, [speakable(data["text"])]))
            case "tool.preparing":
                turn.say(*turn.writing.finish())
            case "message.completed":
                self._complete(turn, data["message"])
            case "tool.started":
                self._open.pop(data["call"]["id"], None)
                turn.running_tools.add(data["call"]["id"])
            case "tool.finished":
                self._open.pop(data["call"]["id"], None)
                turn.running_tools.discard(data["call"]["id"])
        self._show_state()

    def _complete(self, turn: _Turn, message: dict[str, Any]) -> None:
        if message["role"] == "user":
            return
        turn.say(*turn.writing.finish())
        turn.answer_id = UUID(message["id"])
        if not turn.has_streamed and message["stop_reason"] != "interrupted":
            # Some sentences are not written by the model but come from us, such as a refusal.
            whole = Sentences()
            for part in message["parts"]:
                if part["type"] == "text":
                    turn.say(*whole.add(part["text"]), *whole.finish())
        turn.has_streamed = False
        turn.running_tools |= {
            part["call"]["id"]
            for part in message["parts"]
            if part["type"] == "tool" and part["call"]["status"] == "running"
        }
        self._remember_questions(message)

    # --- Asking for an OK ----------------------------------------------------

    def _remember_questions(self, message: dict[str, Any]) -> None:
        for part in message["parts"]:
            if part["type"] == "tool" and part["call"]["status"] == "pending_approval":
                self._open[part["call"]["id"]] = part["call"]

    async def _ask(self, turn: _Turn, call_id: UUID) -> None:
        """The application asks, not the model: people approve exactly what will happen, not a summary of it.
        The card on the screen is in their language. The voice speaks only English, so it needs the original."""
        async with user_session(self._actor) as db:
            call = await db.get(ToolCall, call_id)
        if call is None:
            return  # They have deleted the conversation in another tab.
        before, question, details = question_about(call)
        turn.say(*filter(None, [before]))
        turn.question_at = turn.piece_count
        turn.say(question, *filter(None, [details]))

    # --- Speaking ------------------------------------------------------------

    async def _speak(self, turn: _Turn) -> None:
        while (text := await turn.pieces.get()) is not None:
            number = len(turn.spoken)
            await self._wait_for_room(turn, number)
            synthesizer = await self._voice_for(turn)
            if turn.is_over:
                # Somebody has interrupted it in the meantime.
                return
            turn.spoken.append(text)
            turn.seconds.append(0)
            self._send("say", turn=turn.number, sentence=number, text=text, has_audio=synthesizer is not None)
            if synthesizer is None:
                self._note_first_sound(turn)
                continue
            header, is_silent = struct.pack("<HH", turn.number, number & 0xFFFF), True
            try:
                async for pcm in usage_service.speak(synthesizer, text, self._account()):
                    is_silent = False
                    self._note_first_sound(turn)
                    turn.seconds[number] += len(pcm) / 2 / RATE_OUT
                    self._outbox.put_nowait(header + pcm)
            except SpeechError as exc:
                logger.warning("not spoken", extra={"provider": synthesizer.name, "reason": str(exc)[:300]})
            if is_silent and not turn.is_over:
                # The browser has a voice as well. It sounds worse, but silence is no answer.
                self._send("say", turn=turn.number, sentence=number, text=text, has_audio=False)
        turn.is_all_sent = True
        self._send("say.end", turn=turn.number)

    async def _voice_for(self, turn: _Turn) -> Synthesizer | None:
        """None: the browser reads it out with its own voice, which costs nothing."""
        if self._synthesizer is None or turn.is_refused:
            return None
        try:
            await usage_service.require_budget(self._actor)
        except RateLimited:
            return None
        return self._synthesizer

    async def _wait_for_room(self, turn: _Turn, number: int) -> None:
        while number > (turn.playing if turn.playing is not None else 0) + _AHEAD:
            turn.moved.clear()
            try:
                await asyncio.wait_for(turn.moved.wait(), 30)
            except TimeoutError:
                return

    def _note_first_sound(self, turn: _Turn) -> None:
        if turn.first_audio_ms is None:
            turn.first_audio_ms = round((time.monotonic() - turn.asked_at) * 1000)

    async def _save_timings(self, turn: _Turn) -> None:
        if turn.answer_id is None or turn.first_audio_ms is None:
            return
        timings = {"first_audio_ms": turn.first_audio_ms}
        if turn.stt_ms is not None:
            timings["stt_ms"] = turn.stt_ms
        try:
            async with user_session(self._actor) as db:
                await conversation_service.add_timings(db, turn.answer_id, **timings)
        except Exception:
            logger.exception("timings not saved")

    # --- What the screen shows -----------------------------------------------

    def _current_state(self) -> VoiceState:
        turn = self._turn if self._is_busy else None
        if self._recording is not None or self._listener.hears:
            return "hearing"
        if self._not_understood:
            return "transcribing"
        if turn and turn.is_audible:
            return "speaking"
        if turn and turn.running_tools:
            return "working"
        if turn and turn.is_thinking and turn.decides:
            return "thinking"
        if turn and not self._open and (turn.is_thinking or not turn.all_heard.is_set()):
            return "thinking"
        if self._open:
            return "awaiting_approval"
        return "listening" if self._mode == "continuous" and not self._muted else "idle"

    def _show_state(self) -> None:
        if self._is_between_turns:
            return
        state = self._current_state()
        if state != self._state:
            self._state = state
            self._send("state", state=state)


def question_about(call: ToolCall) -> tuple[str, str, str]:
    """“Shall I create the task … for Harbor Dental Group?”, and “Priority: urgent.”

    Before the question comes what makes this action special. People answer as soon as they have heard the
    question, so it would be too late afterwards. And whatever is not read out is mentioned.
    """
    label, reason = str(call.label), call.approval_reason
    details: list[str] = []
    is_everything = True
    for fact in call.preview:
        value, before = str(fact["value"]), fact.get("before")
        is_in_question = re.search(rf"(?i)(?<!\w){re.escape(value)}(?!\w)", label)
        if is_in_question or (value in ("nobody yet", "normal", "request") and not before):
            continue
        if len(details) == 3 or len(value) > 120 or "\n" in value:
            is_everything = False
            continue
        details.append(f"{fact['label']}: {value}" + (f", instead of {before}" if before else "") + ".")
    if not is_everything:
        details.append("The rest is on your screen.")
    return (
        speakable(reason or ""),
        speakable(f"Shall I {label[:1].lower()}{label[1:]}?"),
        speakable(" ".join(details)),
    )
