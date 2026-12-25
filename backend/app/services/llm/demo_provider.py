"""A scripted stand-in for a language model, for trying the application without an API key.

It recognizes some phrases, calls the real tools with the real permissions, and puts the
results into fixed sentences. It understands nothing. The interface marks it as a demo, and
production never picks it on its own.
"""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Callable
from datetime import date
from typing import Any
from uuid import uuid4

from app.core.language import LANGUAGES
from app.services.assistant_service import SUGGESTIONS
from app.services.llm.base import (
    AssistantTurn,
    Completed,
    ModelEvent,
    ModelRequest,
    ModelResponse,
    Started,
    Stop,
    TextDelta,
    ToolCall,
    ToolCallStarted,
    ToolResultsTurn,
    Usage,
    UserTurn,
)
from app.services.speech.text import read_decision

_WORD_DELAY_SECONDS = 0.012
_HELP = (
    "I am a script that stands in for the AI model, so I only know some phrases. Try one of these:\n\n"
    "- What is overdue?\n"
    "- Tell me about Harbor Dental\n"
    "- Catch me up on Harbor Dental\n"
    "- How do we reset a locked account?\n"
    "- Create a task for Harbor Dental: front desk printer offline, high priority, due tomorrow\n"
    "- Close task 1022\n"
    "- Which workflows are there?"
)
_HELP_SPOKEN = (
    "I am a script that stands in for the AI model, and I only know some phrases. "
    "Try: what is overdue, or: tell me about Harbor Dental."
)


class DemoProvider:
    name = "demo"
    default_model = "demo-script"

    def offers(self, model: str) -> bool:
        return model == self.default_model

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelEvent]:
        yield Started(Usage())
        spoken = _is_spoken(request)
        last = request.turns[-1]
        question = last.blocks[-1] if isinstance(last, UserTurn) else ""
        # Somebody answered the card in words: the results are there, and then “yes, please”.
        before = request.turns[-2] if read_decision(question, "uz") is not None and len(request.turns) > 1 else None
        calls: list[ToolCall] = []
        if results := next((turn for turn in (last, before) if isinstance(turn, ToolResultsTurn)), None):
            text = _report(request, results, spoken)
        else:
            available = {tool.name for tool in request.tools} if request.allow_tools else set()
            call = _understand(question, available, _context(request))
            text = "" if call else (_HELP_SPOKEN if spoken else _HELP)
            calls = [call] if call else []

        for word in re.findall(r"\S+\s*", text):
            yield TextDelta(word)
            await asyncio.sleep(_WORD_DELAY_SECONDS)
        for call in calls:
            yield ToolCallStarted(call.name)
            await asyncio.sleep(0.3)
        content: list[dict[str, Any]] = [{"type": "text", "text": text}] if text else []
        content += [{"type": "tool_use", "id": call.id, "name": call.name, "input": call.input} for call in calls]
        yield Completed(
            ModelResponse(
                content=content,
                text=text,
                tool_calls=tuple(calls),
                stop=Stop.TOOL_USE if calls else Stop.END,
                usage=Usage(),
                model=self.default_model,
            )
        )


def _context(request: ModelRequest) -> str:
    """The latest note about who is asking, how, and on which day."""
    blocks = [block for turn in request.turns if isinstance(turn, UserTurn) for block in turn.blocks]
    return next((block for block in reversed(blocks) if "<ops_context>" in block), "")


def _is_spoken(request: ModelRequest) -> bool:
    return "They are speaking" in _context(request)


# --- Recognizing phrases -----------------------------------------------------

_NUMBER = r"(?:#|task |ticket |number )\s*(\d{1,9})"


# What people like to add to a new task: "…, high priority, due Friday, for me".
_ADDED = re.compile(
    r"(?i)\s*[,;.]\s*(?:and )?(?:(?P<priority>urgent|high|normal|low)(?: priority)?"
    r"|due (?:on )?(?P<due>today|tomorrow|(?:mon|tues|wednes|thurs|fri|satur|sun)day)"
    r"|for (?P<me>me)|assign(?:ed)?(?: it)? to (?P<assignee>\w+))$"
)


def _in_english(question: str) -> str:
    """The suggestions on the start page come in the language of the reader. The script knows only their originals."""
    for suggestion in SUGGESTIONS:
        original = str(suggestion).rstrip("…")
        for language in LANGUAGES:
            said = suggestion.in_(language).rstrip("…")
            if question.startswith(said):
                return original + question[len(said) :]
    return question


def _understand(question: str, available: set[str], context: str = "") -> ToolCall | None:
    text = _in_english(" ".join(question.split()))
    lowered = text.lower().rstrip("?!. ")
    for name, recognize in _PHRASES:
        if name in available and (values := recognize(text, lowered)) is not None:
            if name == "create_task":
                _take_details(values, context)
            return ToolCall(f"demo_{uuid4().hex[:12]}", name, values)
    return None


def _take_details(values: dict[str, Any], context: str) -> None:
    # The context names today and the next two weeks.
    days = re.findall(r"(\w{3})\w*,? (\d{4}-\d\d-\d\d)", context)
    while added := _ADDED.search(values["title"]):
        priority, due, me, assignee = (part and part.lower() for part in added.groups())
        if due:
            wanted = {"today": 0, "tomorrow": 1}.get(due)
            # A weekday is the next one, never today.
            matching = [day for at, (name, day) in enumerate(days) if at == wanted or (at and name.lower() == due[:3])]
            if not matching:
                return
            values["due_on"] = matching[0]
        elif priority:
            values["priority"] = priority
        else:
            values["assignee"] = me or assignee
        values["title"] = values["title"][: added.start()]


def _create_task(text: str, lowered: str) -> dict[str, Any] | None:
    if not re.search(r"\b(create|open|add|make|new)\b.*\b(task|ticket)\b", lowered):
        return None
    rest = re.sub(r"(?i)^.*?\b(?:task|ticket)\b\s*", "", text, count=1)
    # Speech recognition writes a full stop where people would type a colon.
    match = re.match(r"(?i)for (?P<client>[^:,.]+?)\s*[:,.]\s*(?P<title>.+)$", rest)
    values: dict[str, Any] = {}
    if match:
        values["client"], title = match["client"], match["title"]
    else:
        title = re.sub(r"(?i)^(?:to|for|about|called|:)\s*", "", rest)
    values["title"] = (title.strip(" .!") or "New task")[:200]
    if "urgent" in lowered:
        values["priority"] = "urgent"
    elif wanted := re.search(r"\b(high|low)[ -]priority (?:task|ticket)\b", lowered):
        values["priority"] = wanted[1]
    return values


def _update_task(text: str, lowered: str) -> dict[str, Any] | None:
    number = re.search(_NUMBER, lowered)
    if not number:
        return None
    values: dict[str, Any] = {"number": int(number[1])}
    comment = re.search(r"(?i)\bcomment\b[^:]*:\s*(.+)$", text)
    if comment:
        values["comment"] = comment[1]
    elif re.search(r"\b(close|done|finish|finished|complete|resolve)\b", lowered):
        values["status"] = "done"
    elif re.search(r"\bcancel\b", lowered):
        values["status"] = "cancelled"
    elif match := re.search(r"\b(urgent|high|normal|low)\b", lowered):
        values["priority"] = match[1]
    elif match := re.search(r"\bassign\b.*\bto (.+)$", lowered):
        values["assignee"] = match[1]
    return values if len(values) > 1 else None


def _get_task(_: str, lowered: str) -> dict[str, Any] | None:
    number = re.search(_NUMBER, lowered)
    return {"number": int(number[1])} if number else None


def _search_tasks(_: str, lowered: str) -> dict[str, Any] | None:
    if not re.search(r"\b(tasks?|tickets?|overdue|due|open|to do)\b", lowered):
        return None
    values: dict[str, Any] = {}
    if "overdue" in lowered:
        values["due"] = "overdue"
    elif "today" in lowered:
        values["due"] = "today"
    if re.search(r"\b(my|mine|i have|do i)\b", lowered) and "team" not in lowered:
        values["assignee"] = "me"
    if "urgent" in lowered:
        values["priority"] = ["urgent"]
    if match := re.search(r"\bfor (?!me\b|my\b)(.+)$", lowered):
        values["client"] = match[1]
    return values


def _after(pattern: str, key: str) -> Callable[[str, str], dict[str, Any] | None]:
    def recognize(text: str, _: str) -> dict[str, Any] | None:
        match = re.search(pattern, text, re.IGNORECASE)
        return {key: match[1].strip(" ?.!")} if match else None

    return recognize


def _log_activity(text: str, _: str) -> dict[str, Any] | None:
    match = re.search(r"(?i)\b(?:log|note)\b(?: that| for)?\s+(.+)$", text)
    if not match:
        return None
    # Case matters here: a client is what is written with capital letters after one of these words.
    client = re.search(r"\b(?:called|visited|met|spoke to|with|for|at)\s+((?:[A-Z][\w&'-]*\s?){1,4})", text)
    return {"note": match[1], **({"client": client[1].strip()} if client else {})}


def _workflows(_: str, lowered: str) -> dict[str, Any] | None:
    return {} if re.search(r"\b(workflows?|automations?)\b", lowered) else None


def _start_workflow(text: str, _: str) -> dict[str, Any] | None:
    match = re.search(
        r"(?i)\b(?:start|run|trigger)\b (?:the )?(?:workflow )?[“\"]?(.+?)[”\"]?(?: for (.+?))?[?.!]*$", text
    )
    if not match:
        return None
    return {"workflow": match[1], "inputs": {"client": match[2]} if match[2] else {}}


def _colleagues(_: str, lowered: str) -> dict[str, Any] | None:
    if match := re.search(r"\bwho(?:'s| is| are)? (?:in|on) (?:the )?(.+?)(?: team)?$", lowered):
        return {"team": match[1]}
    return {} if "colleagues" in lowered else None


# The first one that fits and is allowed is used.
_PHRASES: tuple[tuple[str, Callable[[str, str], dict[str, Any] | None]], ...] = (
    ("create_task", _create_task),
    ("update_task", _update_task),
    ("get_task", _get_task),
    ("log_activity", _log_activity),
    ("trigger_internal_workflow", _start_workflow),
    ("list_internal_workflows", _workflows),
    ("look_up_colleagues", _colleagues),
    (
        "summarize_recent_activity",
        _after(
            r"(?:catch me up on|happened (?:with|at)|news (?:from|about)) (.+?)(?: this week| lately)?[?.!]*$", "client"
        ),
    ),
    ("get_client_info", _after(r"(?:tell me about|who is|what do we know about|look up|call) ([A-Z].+)$", "client")),
    ("search_tasks", _search_tasks),
    ("search_knowledge_base", _after(r"^((?:how|what|where|when|why|can|do|does|is|are|which)\b.+)$", "query")),
)


# --- Putting results into sentences ------------------------------------------


def _report(request: ModelRequest, turn: ToolResultsTurn, spoken: bool) -> str:
    calls = {
        call.id: call
        for previous in request.turns
        if isinstance(previous, AssistantTurn)
        for call in previous.tool_calls
    }
    parts = []
    for result in turn.results:
        call = calls.get(result.call_id)
        try:
            data = json.loads(result.output)
        except ValueError:
            data = None
        if call and "declined this action" in result.output:
            parts.append(f"All right, I did not {_what(call, spoken)}.")
        elif result.is_error or not isinstance(data, dict):
            # Written for a model, which would say it to the person in its own words.
            parts.append(re.sub(r"\b(The|This) person\b", "You", result.output))
        elif "done" in data:
            # A test run of an administrator. Nothing has happened, so there is no task with a number either.
            parts.append(f"Done: {data['done']}.")
        else:
            parts.append(_sentence(call.name if call else "", data, spoken))
    return "\n\n".join(parts)


def _what(call: ToolCall, spoken: bool) -> str:
    """What was proposed, as the end of a sentence."""
    given = call.input
    task = f"{'task ' if spoken else '#'}{given.get('number')}"
    match call.name:
        case "create_task":
            return "create the task"
        case "update_task" if given.get("status") == "done":
            return f"close {task}"
        case "update_task" if given.get("status") == "cancelled":
            return f"cancel {task}"
        case "update_task" if given.keys() <= {"number", "comment"}:
            return f"comment on {task}"
        case "update_task":
            return f"change {task}"
        case "log_activity":
            return "write the note"
        case "trigger_internal_workflow":
            return f"start “{given.get('workflow')}”"
        case _:
            return "do it"


def _sentence(tool: str, data: dict[str, Any], spoken: bool) -> str:
    match tool:
        case "search_tasks":
            return _tasks(data, spoken)
        case "get_client_info" if "matches" in data:
            names = [match["name"] for match in data["matches"]]
            if names:
                return f"Several clients match: {', '.join(names)}. Which one do you mean?"
            return "I found no client with this name in your teams."
        case "get_client_info":
            return _client(data, spoken)
        case "summarize_recent_activity":
            entries = [entry["what"] for entry in data["entries"][: 2 if spoken else 6]]
            head = f"There are {data['entries_total']} entries since {data['since']}."
            return (
                f"{head} {'. '.join(entries)}" if spoken else "\n".join([head, "", *(f"- {what}" for what in entries)])
            )
        case "search_knowledge_base":
            return _passages(data, spoken)
        case "create_task":
            return f"Done. I created {_task(data, spoken)}."
        case "update_task":
            return (
                f"Done. {_task(data, spoken)} is now {data['status'].replace('_', ' ')}, priority {data['priority']}."
            )
        case "get_task":
            due = f", due {_day(data['due_on'])}" if data["due_on"] else ""
            return f"{_task(data, spoken)} is {data['status'].replace('_', ' ')}{due}. {data['description']}".strip()
        case "list_internal_workflows":
            if not data["workflows"]:
                return "There is no workflow that you can start."
            if spoken:
                return "You can start: " + ", ".join(row["name"] for row in data["workflows"]) + "."
            rows = [f"- **{row['name']}**: {row['description']}" for row in data["workflows"]]
            return "\n".join(["You can start these workflows:", "", *rows])
        case "trigger_internal_workflow":
            return f"I started “{data['workflow']}”. It runs in the background." + (
                "" if spoken else f" [Follow it here]({data['link']})."
            )
        case "look_up_colleagues":
            rows = [f"{row['name']}, {row['job_title']}" for row in data["colleagues"]]
            if not rows:
                return "I found nobody."
            return ". ".join(rows[:3]) + "." if spoken else "\n".join(f"- {row}" for row in rows)
        case _:
            return "Done."


def _task(task: dict[str, Any], spoken: bool) -> str:
    return f"task {task['number']}" if spoken else f"[#{task['number']} {task['title']}]({task['link']})"


def _day(value: str) -> str:
    # "2026-12-22 (2 days ago)"
    day = date.fromisoformat(value.split()[0])
    return f"{day:%b} {day.day}"


def _tasks(data: dict[str, Any], spoken: bool) -> str:
    total, tasks = data["total"], data["tasks"]
    if not total:
        return "There are no such tasks."
    head = "There is one task" if total == 1 else f"There are {total} tasks"
    if spoken:
        titles = ". ".join(task["title"] for task in tasks[:2])
        return f"{head}. The most urgent: {titles}."
    rows = [
        f"- {_task(task, False)}, {task['priority']}" + (f", due {_day(task['due_on'])}" if task["due_on"] else "")
        for task in tasks[:10]
    ]
    return "\n".join([f"{head}:", "", *rows])


def _client(data: dict[str, Any], spoken: bool) -> str:
    main = next((contact for contact in data["contacts"] if contact["main_contact"]), None)
    tasks = data["open_tasks"]["count"]
    plan = f"is on the plan {data['plan']}" if data["plan"] else "has no plan"
    facts = f"{plan} and has {tasks} unfinished {'task' if tasks == 1 else 'tasks'}."
    lines = [f"{data['name']} {facts}"]
    if main:
        lines.append(
            f"The main contact is {main['name']}, {main['title']}" + ("." if spoken else f", {main['phone']}.")
        )
    if spoken:
        return " ".join(lines)
    lines[0] = f"[{data['name']}]({data['link']}) {facts}"
    rows = [f"- {_task(task, False)}, {task['priority']}" for task in data["open_tasks"]["most_urgent"][:5]]
    return "\n".join([" ".join(lines), "", *rows])


_LONGEST_QUOTE = 900


def _passages(data: dict[str, Any], spoken: bool) -> str:
    nothing = "The knowledge base says nothing about this."
    if not data["passages"]:
        return nothing
    best = data["passages"][0]
    if spoken:
        text = " ".join(re.sub(r"[#*_`>|]", " ", best["text"]).split())
        first = re.split(r"(?<=[.!?])\s", text)[:2]
        return nothing if "note" in data else f"The document {best['document']} says: {' '.join(first)}"[:400]
    head = f"{nothing} The closest passage is" if "note" in data else "This is"
    # With its lines: the steps of a runbook are of no use in one long row.
    text = best["text"].strip()
    if len(text) > _LONGEST_QUOTE:
        text = text[:_LONGEST_QUOTE].rsplit("\n", 1)[0].rstrip() + "\n\n…"
    quote = "\n".join(f"> {line}".rstrip() for line in text.splitlines())
    return f"{head} from [{best['document']}]({best['link']}):\n\n{quote}"
