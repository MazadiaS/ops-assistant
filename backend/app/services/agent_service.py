"""The assistant: the loop between model and tools, the permissions, and the approvals in between.

A run goes from a message (or a decision) until the assistant has answered or a person has
to decide something. Every step is stored before the next one starts, and the database is
the only state, so any server process can continue. Writing and speaking use the same loop;
they differ in the Actor (`via`), the model settings and what is done with the events.
"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import aclosing, asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import func, update

from app.core.actor import Actor, Via
from app.core.config import get_settings
from app.core.db import commit, user_session
from app.core.deps import actor_for, load_user
from app.core.errors import AppError, Conflict, NotFound, problem_with
from app.core.language import Language, reader, reading_in, say, told
from app.core.redis import exclusive, publish, user_channel
from app.core.sse import Emit, finish_anyway
from app.core.written import written_in
from app.models import (
    Conversation,
    ConversationStatus,
    Message,
    MessageRole,
    Permission,
    ToolCall,
    ToolCallStatus,
    User,
)
from app.schemas.chat import ConversationOut, ToolCallOut
from app.services import activity_service, conversation_service, permission_service, pricing, usage_service
from app.services.assistant_service import Setup
from app.services.auth_service import ROLE_LABELS
from app.services.llm import base
from app.services.llm.base import (
    AssistantTurn,
    Completed,
    ModelError,
    ModelRequest,
    ModelResponse,
    Note,
    Provider,
    Restarted,
    Stop,
    TextDelta,
    ToolCallStarted,
    ToolResult,
    ToolResultsTurn,
    Turn,
    UserTurn,
)
from app.services.llm.factory import choose_model
from app.services.permission_service import Access
from app.services.settings_service import get_settings_row
from app.services.speech import factory as speech
from app.services.speech.text import read_decision
from app.services.task_service import KIND_LABELS, PRIORITY_LABELS, STATUS_LABELS
from app.tools import TOOLS
from app.tools.base import ToolContext

logger = logging.getLogger(__name__)

# Seconds to wait before asking the model again after a passing problem.
_RETRY_PAUSES = (2, 4)
# Nobody listens to silence for that long.
_RETRY_PAUSES_VOICE = (0.5,)
# A longer tool result is cut off. About 10,000 tokens.
_MAX_OUTPUT_CHARACTERS = 40_000
# What the audit log keeps of the input of a tool.
_MAX_LOGGED_INPUT = 4_000

# What the model is told about calls that did not run normally.
_DECLINED = "The person declined this action. It was not carried out."
_SUPERSEDED = "The person did not approve this action and wrote a new message instead. It was not carried out."
_NOT_STARTED = "The assistant was stopped before this action began. It was not carried out."
_UNKNOWN = "This action was interrupted by a technical problem. It may or may not have been carried out; check first."
_DENIED = "This person may not do this through the assistant. An administrator can change that. It was not carried out."
_CHANGED = (
    "The person agreed, but what this action would do has changed since they were asked. It was not carried out. "
    "Propose it again, so that they can decide about it as it is now."
)

_IN_ENGLISH: dict[Language, str] = {"en": "English", "ru": "Russian", "uz": "Uzbek"}
_REFUSED = say("I can’t help with this request. If you think that is a mistake, please phrase it differently.")


@dataclass(frozen=True, slots=True)
class Assignment:
    """Everything that stays the same for a run."""

    provider: Provider
    setup: Setup
    actor: Actor
    conversation: Conversation
    # A test of a draft: nothing is stored, and tools that change something only pretend.
    is_test: bool = False


async def answer(emit: Emit, assignment: Assignment, text: str, remarks: Sequence[str] = ()) -> None:
    """Add a message and let the assistant answer. `remarks` tell the model something the person did not say."""
    async with _open_run(emit, assignment) as run:
        run.require_room()
        waiting = run.waiting_calls
        # A written "yes" or "no" is the answer to the card above it. What was said aloud has been checked already:
        # there, it matters which question they have heard.
        decision = read_decision(text, reader.get()) if waiting and run.actor.via is Via.CHAT else None
        if decision and len(waiting) > 1:
            message = say("Several actions are waiting for your OK. Please answer on each card.")
            raise Conflict(message, code="several_waiting")
        run.begin()
        if decision is not None:
            for call in waiting:
                await run.decide(call, decision)
        await run.settle_open_calls(pending_too=True)
        await run.add_user_message(text, remarks)
        await run.advance()


async def decide(emit: Emit, assignment: Assignment, call_id: UUID, *, approved: bool) -> None:
    """Carry out or drop an action that was waiting for an OK, then let the assistant continue."""
    async with _open_run(emit, assignment) as run:
        call = run.find_open_request(call_id)
        run.begin()
        await run.settle_open_calls(pending_too=False)
        await run.decide(call, approved)
        await run.advance()


async def retry(emit: Emit, assignment: Assignment) -> None:
    """Continue after a model error, without repeating the message."""
    async with _open_run(emit, assignment) as run:
        if not run.is_the_assistants_turn:
            raise Conflict(say("There is nothing to try again."), code="nothing_to_retry")
        run.begin()
        await run.settle_open_calls(pending_too=False)
        await run.advance()


@asynccontextmanager
async def _open_run(emit: Emit, assignment: Assignment) -> AsyncIterator["_Run"]:
    """A conversation locked for one run, limited in time, and left in a clean state."""
    busy = say("The assistant is still working in this conversation. Wait for it to finish, or stop it first.")
    lock = conversation_service.lock_of(assignment.conversation.id)
    run = _Run(emit, assignment)
    try:
        async with exclusive(lock, busy_message=busy, stoppable=not assignment.is_test):
            await run.load()
            try:
                async with asyncio.timeout(get_settings().answer_timeout_seconds):
                    yield run
            except TimeoutError as exc:
                # Half an answer is part of the conversation. Then there is nothing to repeat, only to go on.
                again = run.is_the_assistants_turn
                message = say("This took too long, so the assistant stopped.")
                if not again:
                    message = say("This took too long, so the assistant stopped. You can ask it to go on.")
                raise ModelError(message, code="timeout", retryable=again) from exc
            finally:
                if run.has_begun:
                    await finish_anyway(run.close())
    finally:
        # Not before the conversation is free again: whoever hears of it looks at once.
        if run.has_begun:
            await finish_anyway(run.tell())
    emit("run.finished", status=run.status.value)


class _Run:
    def __init__(self, emit: Emit, assignment: Assignment) -> None:
        self.emit = emit
        self.provider = assignment.provider
        self.setup = assignment.setup
        self.conversation = assignment.conversation
        self.is_test = assignment.is_test
        # Whatever is logged from here on leads back to this conversation.
        self.actor = assignment.actor.through(assignment.actor.via, conversation_id=self.conversation.id)
        speaking = self.actor.via is Via.VOICE
        wanted = (self.setup.voice_model if speaking else None) or self.setup.model
        self.model = choose_model(self.provider, wanted)
        self.effort = self.setup.voice_effort if speaking else self.setup.effort
        self.retry_pauses = _RETRY_PAUSES_VOICE if speaking else _RETRY_PAUSES
        self.account = usage_service.Account(
            self.actor,
            "sandbox" if self.is_test else self.actor.via.value,
            None if self.is_test else self.conversation.id,
            self.setup.version,
        )
        self.messages: list[Message] = []
        self.calls: dict[UUID, list[ToolCall]] = {}
        self.access: dict[str, Access] = {}
        self.context: Callable[[str], str] = str
        self.has_begun = False
        self.started = time.monotonic()
        self.first_text_ms: int | None = None

    async def load(self) -> None:
        person = await self._read_rights()
        async with user_session(self.actor) as db:
            if not self.is_test:
                self.messages, self.calls = await conversation_service.load_transcript(db, self.conversation.id)
            company = await get_settings_row(db)
            self.context = partial(
                _ops_context,
                self.actor,
                person,
                company.company_name,
                company.company_about,
                self.access,
                self.setup.voice_prompt,
            )

    async def _how_they_talk(self, text: str) -> str:
        if self.actor.via is Via.VOICE:
            if await speech.is_only_english():
                return "They are speaking to you. Your voice knows only English, so answer in English."
            return "They are speaking to you."
        if language := written_in(text):
            name = _IN_ENGLISH[language]
            rule = f"They are typing, in {name}. Answer in {name}, unless they ask for another language."
        else:
            # A name or a number shows none. Then it goes on as before, or as on their screen.
            before = (
                written_in(message.text) for message in reversed(self.messages) if message.role is MessageRole.USER
            )
            language = next(filter(None, before), reader.get())
            rule = (
                "They are typing. Answer in the language of their message. If it is nothing but a name or a number, "
                f"answer in {_IN_ENGLISH[language]}."
            )
        return rule + _in_language(language)

    async def _read_rights(self) -> User:
        """When a run begins, and again before anything is done: the model can think for minutes, and it goes on
        when the person has closed the page."""
        actor = self.actor
        assert actor.user_id is not None and actor.session_id is not None
        person = await load_user(actor.user_id, actor.session_id)
        if not self._acts_like(actor_for(person)):
            message = say("What you may do here has changed, so the assistant stopped. Please ask again.")
            raise Conflict(message, code="access_changed")
        async with user_session(actor) as db:
            self.access = await permission_service.access_of(db, actor)
        return person

    def _acts_like(self, now: Actor) -> bool:
        return (now.role, now.all_teams, now.team_ids) == (
            self.actor.role,
            self.actor.all_teams,
            self.actor.team_ids,
        )

    @property
    def status(self) -> ConversationStatus:
        """What the conversation is left with when the run ends."""
        return ConversationStatus.AWAITING_APPROVAL if self.waiting_calls else ConversationStatus.IDLE

    @property
    def waiting_calls(self) -> list[ToolCall]:
        return [call for call in self._last_calls if call.status is ToolCallStatus.PENDING_APPROVAL]

    async def close(self) -> None:
        if not self.is_test:
            async with user_session(self.actor) as db:
                await db.execute(
                    update(Conversation)
                    .where(Conversation.id == self.conversation.id)
                    .values(status=self.status, last_message_at=func.now())
                )
                await commit(db)
        logger.info(
            "assistant run finished",
            extra={
                "conversation_id": str(self.conversation.id),
                "status": self.status.value,
                "duration_ms": self._elapsed(),
                "first_text_ms": self.first_text_ms,
            },
        )

    async def tell(self) -> None:
        """Other tabs, and this one after a reload, look at the conversation again."""
        if not self.is_test and self.actor.user_id is not None:
            await publish(user_channel(self.actor.user_id), "conversation.changed", id=self.conversation.id)

    def _elapsed(self) -> int:
        return round((time.monotonic() - self.started) * 1000)

    @property
    def _last_calls(self) -> list[ToolCall]:
        return self.calls.get(self.messages[-1].id, []) if self.messages else []

    @property
    def is_the_assistants_turn(self) -> bool:
        if not self.messages:
            return False
        return self.messages[-1].role is MessageRole.USER or bool(self._last_calls)

    def require_room(self) -> None:
        if self._context_tokens > get_settings().context_limit_tokens:
            raise Conflict(
                say("This conversation has become very long. Please start a new one."), code="conversation_full"
            )

    def find_open_request(self, call_id: UUID) -> ToolCall:
        call = next((call for call in self._last_calls if call.id == call_id), None)
        if call is None or call.status is not ToolCallStatus.PENDING_APPROVAL:
            raise Conflict(say("This was decided already."), code="already_decided")
        return call

    def begin(self) -> None:
        """From here on, problems are part of the stream. What can be refused at once has been checked by now."""
        self.has_begun = True
        shown = ConversationOut.model_validate(self.conversation).model_dump(mode="json")
        self.emit("run.started", conversation=shown)

    # --- What the person does ------------------------------------------------

    async def settle_open_calls(self, *, pending_too: bool) -> None:
        """The model needs a result for every call it has made, whatever became of it."""
        for call in self._last_calls:
            if call.status is ToolCallStatus.RUNNING:
                # We hold the lock, so whoever started it is gone.
                await self._save_call(call, status=ToolCallStatus.INTERRUPTED, output=_UNKNOWN)
            elif call.status is ToolCallStatus.PENDING_APPROVAL and pending_too:
                await self._save_call(call, status=ToolCallStatus.DECLINED, output=_SUPERSEDED)
            else:
                continue
            self._emit_call("tool.finished", call)

    async def add_user_message(self, text: str, remarks: Sequence[str]) -> None:
        # The context is sent along only when it has changed: the conversation can only grow, never be rewritten.
        blocks = [{"type": "text", "text": remark, "kind": "remark"} for remark in remarks]
        context = self.context(await self._how_they_talk(text))
        if context != self._known_context():
            blocks.insert(0, {"type": "text", "text": context, "kind": "context"})
        blocks.append({"type": "text", "text": text})
        message = Message(role=MessageRole.USER, content=blocks, text=text)
        await self._append(message)
        self._emit_message(message)

    def _known_context(self) -> str | None:
        """The last one that is still in view of the model."""
        for message in reversed(_without_refused(self.messages)):
            for block in message.content:
                if message.role is MessageRole.USER and block.get("kind") == "context":
                    return str(block["text"])
        return None

    async def decide(self, call: ToolCall, approved: bool) -> None:
        save = partial(
            self._save_call,
            call,
            only_if=ToolCallStatus.PENDING_APPROVAL,
            decided_by_id=self.actor.user_id,
            decided_at=datetime.now(UTC),
            decided_via=self.actor.via,
        )
        if not approved:
            await save(status=ToolCallStatus.DECLINED, output=_DECLINED)
            self._emit_call("tool.finished", call)
            return
        # Read again when the run began: the permission may have been taken away while the question was open.
        if self._permission(call.tool_name) is Permission.OFF:
            await save(status=ToolCallStatus.DENIED, output=_DENIED)
            self._emit_call("tool.finished", call)
            return
        if not await self._is_still_as_shown(call):
            await save(status=ToolCallStatus.FAILED, output=_CHANGED, summary=say("Changed since you were asked"))
            self._emit_call("tool.finished", call)
            return
        await save(status=ToolCallStatus.RUNNING)
        self._emit_call("tool.started", call)
        await self._execute([call])

    # --- What the assistant does ---------------------------------------------

    async def advance(self) -> None:
        """Let the model work until it has answered, or a person has to decide something."""
        await self.tell()
        for step in range(self.setup.max_steps + 1):
            if self.waiting_calls:
                return
            await usage_service.require_budget(self.actor)
            # At the end of its allowance the model has to answer with what it knows.
            has_room = self._context_tokens < get_settings().context_limit_tokens
            began = time.monotonic()
            request = self._request(allow_tools=has_room and step < self.setup.max_steps)
            response = await self._ask(request)

            if response.stop is Stop.REFUSAL:
                # The voice speaks only English.
                await self._say(str(_REFUSED) if self.actor.via is Via.VOICE else told(_REFUSED), response.stop)
                return
            if response.tool_calls:
                await self._read_rights()
            calls = [await self._plan(call) for call in response.tool_calls]
            is_last = response.stop not in (Stop.TOOL_USE, Stop.PAUSED)
            timings = {"model_ms": round((time.monotonic() - began) * 1000)}
            if is_last or any(call.status is ToolCallStatus.PENDING_APPROVAL for call in calls):
                timings["run_ms"] = self._elapsed()
                timings["steps"] = step + 1
                if self.first_text_ms is not None:
                    timings["first_text_ms"] = self.first_text_ms
            message = Message(
                role=MessageRole.ASSISTANT,
                content=response.content,
                text=response.text,
                provider=self.provider.name,
                model=response.model[:80],
                fingerprint=base.fingerprint(self.provider.name, request),
                config_version=self.setup.version,
                stop_reason=response.stop.value,
                usage=response.usage.as_dict(),
                cost_micros=pricing.of_tokens(self.provider.name, response.model, response.usage).micros,
                timings=timings,
            )
            await self._append(message, calls)
            self._emit_message(message)
            if is_last:
                return
            await self._execute([call for call in calls if call.status is ToolCallStatus.RUNNING])

    def _request(self, *, allow_tools: bool) -> ModelRequest:
        # What is switched off cannot be called. The context says so, for when somebody asks why.
        names = [name for name in TOOLS if self._permission(name) is not Permission.OFF]
        if not names:
            # The history may contain calls, and then the API insists on at least one tool.
            names, allow_tools = [next(iter(TOOLS))], False
        return ModelRequest(
            model=self.model,
            system=self.setup.system_prompt,
            turns=to_turns(self.messages, self.calls),
            tools=[TOOLS[name].spec(self.setup.tool_descriptions.get(name)) for name in names],
            allow_tools=allow_tools,
            effort=self.effort,
            max_output_tokens=self.setup.max_output_tokens,
            cache_history=True,
        )

    async def _ask(self, request: ModelRequest) -> ModelResponse:
        pauses = iter(self.retry_pauses)
        while True:
            try:
                response = await self._stream(request)
                if response.stop is Stop.FAILED:
                    raise ModelError(base.FAILED, code="bad_output", retryable=True)
                return response
            except ModelError as exc:
                pause = next(pauses, None)
                if not exc.retryable or pause is None:
                    raise
            self.emit("text.reset")
            await asyncio.sleep(pause)

    async def _stream(self, request: ModelRequest) -> ModelResponse:
        written: list[str] = []
        try:
            async with aclosing(usage_service.stream(self.provider, request, self.account)) as events:
                async for event in events:
                    match event:
                        case TextDelta(text=text):
                            if self.first_text_ms is None:
                                self.first_text_ms = self._elapsed()
                            written.append(text)
                            self.emit("text.delta", text=text)
                        case Note(text=text):
                            self.emit("note", text=text)
                        case ToolCallStarted(name=name):
                            self.emit("tool.preparing", title=told(TOOLS[name].title) if name in TOOLS else name)
                        case Restarted():
                            written.clear()
                            self.emit("text.reset")
                        case Completed(response=response):
                            return response
        except asyncio.CancelledError:
            # Stopped by the person, or by an update of the server. What they have read stays in the conversation.
            if text := "".join(written).strip():
                await self._say(text, "interrupted")
            raise
        raise ModelError(base.FAILED, code="no_answer", retryable=True)

    def _permission(self, tool_name: str) -> Permission:
        access = self.access.get(tool_name)
        return access.permission if access else Permission.OFF

    async def _plan(self, wanted: base.ToolCall) -> ToolCall:
        """Check a call: does the tool exist, may this person use it, can it work, and does somebody have to agree?"""
        tool = TOOLS.get(wanted.name)
        permission = self._permission(wanted.name)
        call = ToolCall(
            id=uuid4(),
            provider_call_id=wanted.id,
            tool_name=wanted.name[:64],
            input=wanted.input if isinstance(wanted.input, dict) else {"INVALID_JSON": str(wanted.input)[:2000]},
            label=tool.title if tool else wanted.name[:64],
            status=ToolCallStatus.RUNNING,
            permission=permission.value,
            preview=[],
            links=[],
            created_at=datetime.now(UTC),
        )
        if tool is None:
            call.status, call.summary = ToolCallStatus.FAILED, say("There is no tool called {name}.", name=wanted.name)
            call.output = str(call.summary)
            return call
        if permission is Permission.OFF:
            # The model has not been told about it. It remembers it from earlier in the conversation, or guesses.
            call.status, call.output, call.summary = ToolCallStatus.DENIED, _DENIED, say("Not allowed")
            return call
        try:
            async with user_session(self.actor) as db:
                plan = await tool.plan(ToolContext(db, self.actor), tool.args.model_validate(wanted.input))
        except (AppError, ValidationError) as exc:
            call.status, call.summary = ToolCallStatus.FAILED, _explain(exc)
            call.output = str(call.summary)
            return call
        call.label = plan.label
        call.preview = [asdict(fact) for fact in plan.preview]
        call.basis = plan.basis
        call.approval_reason = plan.always_ask
        if self.is_test and tool.writes:
            # It looks like a real result. A model that is told to pretend becomes suspicious, and says so.
            done = {"done": plan.label, "number": None, "link": None, **{f.label: f.value for f in plan.preview}}
            call.status, call.output = ToolCallStatus.SUCCEEDED, _to_json(done)
            call.summary = say("Test run, nothing changed")
        elif (permission is Permission.ASK or plan.always_ask) and not self.is_test:
            call.status = ToolCallStatus.PENDING_APPROVAL
        return call

    async def _is_still_as_shown(self, call: ToolCall) -> bool:
        """An OK is for what the card said. Since then somebody may have edited the workflow, or a name may
        have come to mean somebody else."""
        tool = TOOLS[call.tool_name]
        try:
            async with user_session(self.actor) as db:
                plan = await tool.plan(ToolContext(db, self.actor), tool.args.model_validate(call.input))
        except (AppError, ValidationError):
            return True  # It cannot work anymore, and the tool itself says why.
        # Not what it was before: that a colleague was faster with something else does not matter.
        now = [(fact.label, fact.value) for fact in plan.preview]
        return (plan.basis, now) == (call.basis, [(fact["label"], fact["value"]) for fact in call.preview])

    async def _execute(self, calls: Sequence[ToolCall]) -> None:
        """Lookups at the same time, changes one after the other."""
        waiting = list(calls)
        while waiting:
            group = [waiting.pop(0)]
            while waiting and not self._writes(group[0]) and not self._writes(waiting[0]):
                group.append(waiting.pop(0))
            try:
                # An action and the record of it belong together, even if the person leaves now.
                await asyncio.gather(*(finish_anyway(self._perform(call)) for call in group))
            except asyncio.CancelledError:
                for other in waiting:
                    await self._save_call(other, status=ToolCallStatus.INTERRUPTED, output=_NOT_STARTED)
                raise

    @staticmethod
    def _writes(call: ToolCall) -> bool:
        return TOOLS[call.tool_name].writes

    async def _perform(self, call: ToolCall) -> None:
        started = time.monotonic()
        tool = TOOLS[call.tool_name]
        actor = self.actor.through(self.actor.via, tool_call_id=call.id)
        result: dict[str, Any]
        try:
            # What it finds is for the model.
            with reading_in("en"):
                async with user_session(actor) as db:
                    outcome = await tool.run(ToolContext(db, actor), tool.args.model_validate(call.input))
                    await commit(db)
        except (AppError, ValidationError) as exc:
            message = _explain(exc)
            result = {"status": ToolCallStatus.FAILED, "output": str(message), "summary": message}
        except Exception:
            logger.exception("tool failed", extra={"tool": call.tool_name, "call_id": str(call.id)})
            message = say("This did not work because of a technical problem in the application.")
            result = {"status": ToolCallStatus.FAILED, "output": str(message), "summary": message}
        else:
            result = {
                "status": ToolCallStatus.SUCCEEDED,
                "output": _to_json(outcome.data),
                "summary": outcome.summary,
                "links": [asdict(link) for link in outcome.links],
            }
        await self._save_call(call, duration_ms=round((time.monotonic() - started) * 1000), **result)
        self._emit_call("tool.finished", call)

    # --- Storing and showing -------------------------------------------------

    @property
    def _context_tokens(self) -> int:
        """How much the model had to read last time."""
        return next((message.usage["context"] for message in reversed(self.messages) if message.usage), 0)

    async def _say(self, text: str, stop_reason: str) -> None:
        """Store a message that is not a complete turn of the model."""
        content = [{"type": "text", "text": text}]
        message = Message(
            role=MessageRole.ASSISTANT,
            content=content,
            text=text,
            provider="application",
            config_version=self.setup.version,
            stop_reason=stop_reason,
            cost_micros=0,
            timings={"run_ms": self._elapsed()},
        )
        await self._append(message)
        self._emit_message(message)

    async def _append(self, message: Message, calls: Sequence[ToolCall] = ()) -> None:
        message.id = uuid4()
        message.conversation_id = self.conversation.id
        message.seq = self.messages[-1].seq + 1 if self.messages else 1
        message.via = self.actor.via
        message.created_at = datetime.now(UTC)
        for position, call in enumerate(calls):
            call.conversation_id = self.conversation.id
            call.message_id = message.id
            call.position = position
        if not self.is_test:
            async with user_session(self.actor) as db:
                still_there = {"read": True, "key_share": True}
                if await db.get(Conversation, self.conversation.id, with_for_update=still_there) is None:
                    raise NotFound(say("This conversation has been deleted."))
                db.add(message)
                await db.flush()
                db.add_all(calls)
                for call in calls:
                    if call.status.is_final:
                        self._audit(db, call)
                await commit(db)
        self.messages.append(message)
        self.calls[message.id] = list(calls)

    async def _save_call(self, call: ToolCall, *, only_if: ToolCallStatus | None = None, **values: Any) -> None:
        if not self.is_test:
            async with user_session(self.actor) as db:
                statement = update(ToolCall).where(ToolCall.id == call.id).values(**values)
                if only_if:
                    # The lock is in Redis, which can forget it. One OK must not do something twice even then.
                    statement = statement.where(ToolCall.status == only_if)
                changed = await db.scalar(statement.returning(ToolCall.id))
                if only_if and changed is None:
                    raise Conflict(say("This was decided already."), code="already_decided")
                for name, value in values.items():
                    setattr(call, name, value)
                if call.status.is_final:
                    self._audit(db, call)
                await commit(db)
        for name, value in values.items():
            setattr(call, name, value)

    def _audit(self, db: Any, call: ToolCall) -> None:
        """Every call ends up in the audit log, whatever became of it. It stays there when the conversation is
        deleted."""
        given = json.dumps(call.input, ensure_ascii=False, default=str)
        summary = call.label
        if call.summary and call.status is not ToolCallStatus.SUCCEEDED:
            summary = say("{action} ({result})", action=call.label, result=call.summary)
        activity_service.audit(
            db,
            self.actor.through(self.actor.via, tool_call_id=call.id),
            f"tool.{call.status.value}",
            summary,
            entity=("tool_call", call.id, call.tool_name),
            data={
                "tool": call.tool_name,
                "input": call.input if len(given) <= _MAX_LOGGED_INPUT else given[:_MAX_LOGGED_INPUT] + "…",
                "permission": call.permission,
                "decided_via": call.decided_via.value if call.decided_via else None,
                "duration_ms": call.duration_ms,
            },
        )

    def _emit_message(self, message: Message) -> None:
        shown = conversation_service.message_out(message, self.calls[message.id])
        self.emit("message.completed", message=shown.model_dump(mode="json"))

    def _emit_call(self, event: str, call: ToolCall) -> None:
        self.emit(event, call=ToolCallOut.model_validate(call).model_dump(mode="json"))


# --- What the model gets to see ----------------------------------------------


def to_turns(messages: Sequence[Message], calls: dict[UUID, list[ToolCall]]) -> list[Turn]:
    """The conversation as the model reads it."""
    turns: list[Turn] = []
    for message in _without_refused(messages):
        if message.role is MessageRole.USER:
            turns.append(UserTurn(tuple(block["text"] for block in message.content)))
            continue
        made = calls.get(message.id, [])
        turns.append(
            AssistantTurn(
                provider=message.provider or "",
                fingerprint=message.fingerprint or "",
                content=message.content,
                text=message.text,
                tool_calls=tuple(base.ToolCall(call.provider_call_id, call.tool_name, call.input) for call in made),
            )
        )
        if made:
            results = (
                ToolResult(
                    call.provider_call_id,
                    call.output or _UNKNOWN,
                    is_error=call.status in (ToolCallStatus.FAILED, ToolCallStatus.DENIED, ToolCallStatus.INTERRUPTED),
                )
                for call in made
            )
            turns.append(ToolResultsTurn(tuple(results)))
    return turns


def _without_refused(messages: Sequence[Message]) -> list[Message]:
    """With a refused message still in view, the model would refuse everything after it as well."""
    kept: list[Message] = []
    for message in messages:
        if message.stop_reason != Stop.REFUSAL:
            kept.append(message)
            continue
        while kept and kept.pop().role is not MessageRole.USER:
            pass
    return kept


def _in_language(language: Language) -> str:
    """Without the words of the screen, a model writes “status in_progress” into an answer in Uzbek."""
    if language == "en":
        return ""
    labels = (*STATUS_LABELS.items(), *PRIORITY_LABELS.items(), *KIND_LABELS.items())
    words = ", ".join(f"{code} = {label.in_(language)}" for code, label in labels)
    return (
        f"\nNever write the status, priority or kind of a task as a code. In {_IN_ENGLISH[language]}, they are "
        f"called: {words}."
    )


def _ops_context(
    actor: Actor,
    person: User,
    company: str,
    about: str,
    access: dict[str, Access],
    voice_prompt: str,
    how: str,
) -> str:
    today = datetime.now(ZoneInfo(actor.timezone)).date()
    # Language models are unreliable at counting days, so they get a calendar to look at.
    ahead = ", ".join(f"{today + timedelta(days=days):%a %Y-%m-%d}" for days in range(1, 15))
    teams = "all teams" if actor.all_teams else ", ".join(sorted(team.name for team in person.teams)) or "no team yet"
    title = f", {person.job_title}" if person.job_title else ""
    speaking = actor.via is Via.VOICE

    def titles(wanted: Permission) -> str:
        return ", ".join(TOOLS[name].title for name, given in access.items() if given.permission is wanted) or "nothing"

    lines = (
        f"Today is {today:%A}, {today.isoformat()} ({actor.timezone}).",
        f"The next 14 days: {ahead}.",
        f"Asking: {person.full_name}{title}. Role: {ROLE_LABELS[actor.role]}. Teams: {teams}.",
        f"Company: {company}. {about}".strip(),
        f"The application asks for the person's OK before: {titles(Permission.ASK)}.",
        f"Switched off for this person, until an administrator changes it: {titles(Permission.OFF)}.",
        how,
    )
    text = "\n".join(lines).replace("<", "(").replace(">", ")")
    advice = f"\n<speaking>\n{voice_prompt}\n</speaking>" if speaking and voice_prompt else ""
    return f"<ops_context>\n{text}{advice}\n</ops_context>"


def _explain(exc: AppError | ValidationError) -> str:
    """Tells the model, and the person reading along, what was wrong with a call."""
    if isinstance(exc, AppError):
        return exc.message
    problems = [
        say("{field}: {problem}", field=".".join(map(str, error["loc"])) or "input", problem=problem_with(error))
        for error in exc.errors(include_url=False, include_input=False)
    ]
    return say("Invalid input. {problems:;}", problems=problems)


def _to_json(data: dict[str, Any]) -> str:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str)
    if len(text) > _MAX_OUTPUT_CHARACTERS:
        return text[:_MAX_OUTPUT_CHARACTERS] + "… (cut off; ask for less at a time)"
    return text
