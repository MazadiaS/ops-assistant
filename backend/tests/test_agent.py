"""The assistant's loop: what it may do, what it has to ask, and what is left when something goes wrong."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx2 as httpx
import pytest
from sqlalchemy import func, select

from app.core.actor import Role
from app.core.config import get_settings
from app.core.db import system_session
from app.core.redis import get_redis
from app.models import (
    ActivityLog,
    Client,
    Message,
    Task,
    Team,
    ToolCall,
    ToolCallStatus,
    UsageEvent,
)
from app.services import agent_service
from app.services.llm.base import AssistantTurn, ModelError, Stop, ToolResultsTurn, UserTurn
from app.tools import TOOLS
from tests.conftest import Make, Person
from tests.helpers import Events, ScriptedModel, last, names, read_events, refusal, says, until, uses

PRINTER = ("create_task", {"title": "Printer is offline", "client": "Harbor", "priority": "high"})


async def ask(person: Person, message: str, conversation_id: str | None = None) -> Events:
    body = {"message": message} | ({"conversation_id": conversation_id} if conversation_id else {})
    response = await person.post("/chat", json=body)
    assert response.status_code == 200, response.text
    return read_events(response)


def conversation_of(events: Events) -> str:
    return str(events[0][1]["conversation"]["id"])


def open_request(events: Events) -> dict[str, Any]:
    """The card that is waiting for an OK."""
    calls = [part["call"] for part in last(events, "message.completed")["message"]["parts"] if part["type"] == "tool"]
    return next(call for call in calls if call["status"] == "pending_approval")


async def decide(person: Person, call: dict[str, Any], approved: bool = True) -> Events:
    response = await person.post(f"/chat/actions/{call['id']}/decision", json={"approved": approved})
    assert response.status_code == 200, response.text
    return read_events(response)


async def read(person: Person, conversation_id: str) -> dict[str, Any]:
    response = await person.get(f"/chat/conversations/{conversation_id}")
    assert response.status_code == 200, response.text
    return response.json()


def text_of(message: dict[str, Any]) -> str:
    return "".join(part["text"] for part in message["parts"] if part["type"] == "text")


async def count(model: Any, *conditions: Any) -> int:
    async with system_session("test") as db:
        return await db.scalar(select(func.count()).select_from(model).where(*conditions)) or 0


async def audited(prefix: str = "tool.") -> list[tuple[str, str]]:
    async with system_session("test") as db:
        rows = await db.scalars(
            select(ActivityLog).where(ActivityLog.action.startswith(prefix)).order_by(ActivityLog.created_at)
        )
        return [(row.action, row.entity_label or "") for row in rows]


def results_in(model: ScriptedModel, request: int = -1) -> list[str]:
    """What the model was told about its last calls."""
    turn = [turn for turn in model.requests[request].turns if isinstance(turn, ToolResultsTurn)][-1]
    return [result.output for result in turn.results]


# --- Asking and answering ----------------------------------------------------


async def test_a_question_and_its_answer(dana: Person, model: ScriptedModel) -> None:
    model.will("Good morning, Dana.")
    events = await ask(dana, "Good morning\nI have a question")
    assert names(events) == [
        "run.started",
        "message.completed",
        "text.delta",
        "text.delta",
        "text.delta",
        "message.completed",
        "run.finished",
    ]
    assert events[-1][1] == {"status": "idle"}
    stored = await read(dana, conversation_of(events))
    assert (stored["title"], stored["channel"], stored["is_working"]) == (
        "Good morning I have a question",
        "chat",
        False,
    )
    assert [(message["role"], text_of(message)) for message in stored["messages"]] == [
        ("user", "Good morning\nI have a question"),
        ("assistant", "Good morning, Dana."),
    ]
    listed = (await dana.get("/chat/conversations")).json()
    assert [row["id"] for row in listed["items"]] == [stored["id"]]


async def test_what_the_model_is_told_about_the_person(
    dana: Person, morgan: Person, field_team: Team, model: ScriptedModel
) -> None:
    await morgan.patch("/admin/settings", json={"company_about": "IT support for <small> companies."})
    model.will("One", "Two", "Three")
    conversation = conversation_of(await ask(dana, "First"))
    await ask(dana, "Second", conversation)
    await morgan.patch(f"/admin/people/{dana.id}", json={"team_ids": [str(field_team.id)]})
    await ask(dana, "Third", conversation)

    turns = [turn.blocks for turn in model.requests[-1].turns if isinstance(turn, UserTurn)]
    # Sent again only when something in it has changed: everything before stays as it was, and stays cached.
    assert [len(blocks) for blocks in turns] == [2, 1, 2]
    first, later = turns[0][0], turns[2][0]
    assert "Asking: Dana Whitfield. Role: support. Teams: Service Desk." in first
    assert "Teams: Field Services." in later
    assert "IT support for (small) companies." in first, "nothing in it may look like one of our own tags"
    assert "OK before: Create a task, Change a task, Write a note, Start a workflow." in first
    assert (first.startswith("<ops_context>\n"), first.endswith("\n</ops_context>")) == (True, True)
    # The person reads only what was typed.
    shown = [text_of(message) for message in (await read(dana, conversation))["messages"]]
    assert shown == ["First", "One", "Second", "Two", "Third", "Three"]


async def test_lookups_run_right_away_and_leave_a_trace(dana: Person, harbor: Client, model: ScriptedModel) -> None:
    await dana.post("/tasks", json={"title": "Replace the switch", "client_id": str(harbor.id)})
    model.will(
        uses(("search_tasks", {"client": "Harbor"}), ("get_client_info", {"client": "Harbor"}), text="One moment."),
        "There is one open task.",
    )
    events = await ask(dana, "What is open at Harbor?")
    assert [name for name in names(events) if name.startswith("tool")] == [
        "tool.preparing",
        "tool.preparing",
        "tool.finished",
        "tool.finished",
    ]
    calls = [data["call"] for name, data in events if name == "tool.finished"]
    assert {call["label"] for call in calls} == {"Search tasks: for Harbor", "Look up Harbor"}
    assert {call["status"] for call in calls} == {"succeeded"}
    assert next(call for call in calls if call["tool_name"] == "search_tasks")["links"][0]["label"].endswith(
        "Replace the switch"
    )

    tasks, info = map(json.loads, results_in(model))
    # With its address, so that the model does not have to make one up.
    assert tasks["total"] == 1
    assert tasks["tasks"][0]["client"] == {"name": "Harbor Dental Group", "link": f"/clients/{harbor.id}"}
    assert info["contract"] == "Only visible to managers and administrators."
    # The turn of the model goes back exactly as it came.
    turn = next(turn for turn in model.requests[-1].turns if isinstance(turn, AssistantTurn))
    assert (
        turn.content
        == uses(
            ("search_tasks", {"client": "Harbor"}), ("get_client_info", {"client": "Harbor"}), text="One moment."
        ).content
    )

    async with system_session("test") as db:
        entries = list(await db.scalars(select(ActivityLog).where(ActivityLog.action == "tool.succeeded")))
    assert len(entries) == 2
    entry = next(entry for entry in entries if entry.entity_label == "search_tasks")
    assert (entry.actor_id, entry.via, entry.kind) == (dana.id, "chat", "audit")
    assert (entry.data["input"], entry.data["permission"]) == ({"client": "Harbor"}, "auto")
    assert str(entry.conversation_id) == conversation_of(events)


# --- Approvals ---------------------------------------------------------------


async def test_a_change_waits_for_an_ok(dana: Person, harbor: Client, model: ScriptedModel) -> None:
    model.will(uses(PRINTER, text="I will create a task."), "Done.")
    events = await ask(dana, "The printer at Harbor is offline")
    assert events[-1] == ("run.finished", {"status": "awaiting_approval"})
    call = open_request(events)
    assert (call["label"], call["approval_reason"]) == (
        "Create the task “Printer is offline” for Harbor Dental Group",
        None,
    )
    assert {fact["label"]: fact["value"] for fact in call["preview"]} == {
        "Title": "Printer is offline",
        "Client": "Harbor Dental Group",
        "Kind": "request",
        "Priority": "high",
        "Assigned to": "nobody yet",
        "Team": "Service Desk",
    }
    assert await count(Task) == 0
    assert await audited() == [], "nothing has happened yet"
    conversation = conversation_of(events)
    assert (await read(dana, conversation))["status"] == "awaiting_approval"

    after = await decide(dana, call)
    assert names(after)[:3] == ["run.started", "tool.started", "tool.finished"]
    task = (await dana.get("/tasks")).json()["items"][0]
    assert (task["title"], task["created_via"], task["client"]["name"]) == (
        "Printer is offline",
        "chat",
        "Harbor Dental Group",
    )
    assert json.loads(results_in(model)[0])["number"] == task["number"]
    done = last(after, "tool.finished")["call"]
    assert (done["decided_via"], done["summary"]) == ("chat", f"Created #{task['number']}")
    assert await audited() == [("tool.succeeded", "create_task")]
    work = (await dana.get("/activity")).json()["items"][0]
    assert (work["via"], work["actor_name"]) == ("chat", "Dana Whitfield")

    again = await dana.post(f"/chat/actions/{call['id']}/decision", json={"approved": True})
    assert refusal(again) == (409, "already_decided")
    assert await count(Task) == 1


async def test_a_no_is_a_no(dana: Person, harbor: Client, model: ScriptedModel) -> None:
    model.will(uses(PRINTER), "All right.")
    events = await ask(dana, "The printer at Harbor is offline")
    after = await decide(dana, open_request(events), approved=False)
    assert last(after, "tool.finished")["call"]["status"] == "declined"
    assert results_in(model) == ["The person declined this action. It was not carried out."]
    assert await count(Task) == 0
    assert await audited() == [("tool.declined", "create_task")]


async def test_writing_something_else_instead_is_also_a_no(dana: Person, harbor: Client, model: ScriptedModel) -> None:
    model.will(uses(PRINTER), "I see.")
    events = await ask(dana, "The printer at Harbor is offline")
    call = open_request(events)
    after = await ask(dana, "Wait, it works again", conversation_of(events))
    assert last(after, "tool.finished")["call"]["status"] == "declined"
    assert "wrote a new message instead" in results_in(model)[0]
    late = await dana.post(f"/chat/actions/{call['id']}/decision", json={"approved": True})
    assert refusal(late) == (409, "already_decided")
    assert await count(Task) == 0


async def test_two_clicks_on_yes_do_it_once(dana: Person, harbor: Client, model: ScriptedModel) -> None:
    model.will(uses(PRINTER), "Done.")
    call = open_request(await ask(dana, "The printer at Harbor is offline"))
    answers = await asyncio.gather(
        *(dana.post(f"/chat/actions/{call['id']}/decision", json={"approved": True}) for _ in range(3))
    )
    assert sorted(answer.status_code for answer in answers) == [200, 409, 409]
    assert await count(Task) == 1


async def test_several_questions_at_once(dana: Person, harbor: Client, model: ScriptedModel) -> None:
    model.will(uses(PRINTER, ("search_tasks", {}), ("create_task", {"title": "Order toner"})), "Done.")
    events = await ask(dana, "Printer and toner")
    conversation = conversation_of(events)
    first, lookup, second = [
        part["call"] for part in (await read(dana, conversation))["messages"][-1]["parts"] if part["type"] == "tool"
    ]
    assert (first["status"], lookup["status"], second["status"]) == (
        "pending_approval",
        "succeeded",
        "pending_approval",
    )
    still_open = await decide(dana, first)
    assert still_open[-1] == ("run.finished", {"status": "awaiting_approval"})
    assert len(model.requests) == 1, "the model goes on when all is decided"
    finished = await decide(dana, second, approved=False)
    assert finished[-1] == ("run.finished", {"status": "idle"})
    assert await count(Task) == 1


async def test_an_ok_is_only_for_what_was_shown(
    dana: Person, harbor: Client, desk: Team, make_client: Make, model: ScriptedModel
) -> None:
    """While the question is open, “Harbor” comes to mean somebody else."""
    model.will(uses(("create_task", {"title": "Printer is offline", "client": "Harb"})), "Let me ask again.")
    call = open_request(await ask(dana, "The printer at Harb is offline"))
    async with system_session("test data") as db:
        await db.execute(
            Client.__table__.update().where(Client.id == harbor.id).values(name="Dental Group", aliases=[])
        )
        await db.commit()
    await make_client(desk, "Harbert Press")
    after = await decide(dana, call)
    done = last(after, "tool.finished")["call"]
    assert (done["status"], done["summary"]) == ("failed", "Changed since you were asked")
    assert "Propose it again" in results_in(model)[0]
    assert await count(Task) == 0


async def test_one_ok_is_good_for_one_action_even_without_the_lock(
    dana: Person, harbor: Client, model: ScriptedModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two clicks at the same time, and Redis forgets the lock that keeps them apart, because it was restarted."""
    model.will(uses(PRINTER), "Done.", "Done.")
    card = open_request(await ask(dana, "The printer at Harbor is offline"))
    check, checked, go_on = agent_service._Run._is_still_as_shown, asyncio.Event(), asyncio.Event()

    async def slowly(run: Any, call: ToolCall) -> bool:
        fine = await check(run, call)
        checked.set()
        await go_on.wait()
        return fine

    async def click() -> str:
        checked.clear()
        response = await dana.post(f"/chat/actions/{card['id']}/decision", json={"approved": True})
        return response.text

    monkeypatch.setattr(agent_service._Run, "_is_still_as_shown", slowly)
    first = asyncio.create_task(click())
    await asyncio.wait_for(checked.wait(), 5)
    await get_redis().delete(*await get_redis().keys("lock:*"))
    second = asyncio.create_task(click())
    await asyncio.sleep(0)
    await asyncio.wait_for(checked.wait(), 5)
    go_on.set()
    answers = await asyncio.gather(first, second)
    assert await count(Task) == 1
    assert ["This was decided already." in answer for answer in answers].count(True) == 1


async def test_an_action_that_no_longer_makes_sense(dana: Person, priya: Person, model: ScriptedModel) -> None:
    task = (await dana.post("/tasks", json={"title": "Replace the switch"})).json()
    model.will(uses(("update_task", {"number": task["number"], "status": "done"})), "It is done already.")
    call = open_request(await ask(dana, "Close it"))
    assert call["preview"] == [{"label": "Status", "value": "done", "before": "open"}]
    await priya.patch(f"/tasks/{task['id']}", json={"status": "done"})
    done = last(await decide(dana, call), "tool.finished")["call"]
    assert (done["status"], done["summary"]) == (
        "failed",
        f"Nothing would change: task #{task['number']} is like that already.",
    )


# --- Permissions -------------------------------------------------------------


async def set_role(morgan: Person, tool: str, permission: str, role: str = "support") -> None:
    response = await morgan.put(f"/admin/tools/{tool}/roles/{role}", json={"permission": permission})
    assert response.status_code == 204, response.text


async def set_person(morgan: Person, person: Person, tool: str, permission: str) -> None:
    body = {"permission": permission, "reason": "Test"}
    response = await morgan.put(f"/admin/tools/{tool}/people/{person.id}", json=body)
    assert response.status_code == 204, response.text


async def test_what_is_switched_off_cannot_be_called(
    dana: Person, morgan: Person, harbor: Client, model: ScriptedModel
) -> None:
    await set_role(morgan, "create_task", "off")
    model.will(uses(PRINTER), "I may not do that.")
    events = await ask(dana, "The printer at Harbor is offline")
    offered = {tool.name for tool in model.requests[0].tools}
    assert offered == TOOLS.keys() - {"create_task"}
    switched_off = "Switched off for this person, until an administrator changes it: Create a task."
    assert switched_off in str(model.requests[0].turns)
    assert last(events, "message.completed") is not None
    assert "An administrator can change that. It was not carried out." in results_in(model)[0]
    assert await count(Task) == 0
    assert await audited() == [("tool.denied", "create_task")]


async def test_an_exception_for_a_person_goes_before_the_role(
    dana: Person, make_person: Make, desk: Team, morgan: Person, harbor: Client, model: ScriptedModel
) -> None:
    marcus = await make_person("Marcus Oyelaran", Role.SUPPORT, desk)
    await set_role(morgan, "create_task", "off")
    await set_person(morgan, dana, "create_task", "auto")
    model.will(uses(PRINTER), "Done.", uses(PRINTER), "Not allowed.")
    assert (await ask(dana, "Printer"))[-1] == ("run.finished", {"status": "idle"})
    assert await count(Task) == 1
    await ask(marcus, "Printer")
    assert await count(Task) == 1
    assert (await morgan.delete(f"/admin/tools/create_task/people/{dana.id}")).status_code == 204
    model.will(uses(PRINTER), "Not allowed.")
    await ask(dana, "Printer")
    assert await count(Task) == 1


async def test_a_permission_taken_away_while_the_question_is_open(
    dana: Person, morgan: Person, harbor: Client, model: ScriptedModel
) -> None:
    model.will(uses(PRINTER), "Not anymore.")
    call = open_request(await ask(dana, "Printer"))
    await set_role(morgan, "create_task", "off")
    assert last(await decide(dana, call), "tool.finished")["call"]["status"] == "denied"
    assert await count(Task) == 0


@pytest.mark.parametrize(
    ("typed", "status", "created"),
    [("Yes, please!", "succeeded", 1), ("ok", "succeeded", 1), ("No, don't", "declined", 0)],
)
async def test_a_typed_yes_or_no_answers_the_card(
    dana: Person, harbor: Client, model: ScriptedModel, typed: str, status: str, created: int
) -> None:
    """It is what people do when a question is on the screen."""
    model.will(uses(PRINTER), "All right.")
    conversation = conversation_of(await ask(dana, "The printer at Harbor is offline"))
    events = await ask(dana, typed, conversation)
    call = last(events, "tool.finished")["call"]
    assert (call["status"], call["decided_via"]) == (status, "chat")
    assert await count(Task) == created
    # Both are in the conversation: the card with its answer, and the words.
    messages = (await read(dana, conversation))["messages"]
    assert [(message["role"], text_of(message)) for message in messages[2:]] == [
        ("user", typed),
        ("assistant", "All right."),
    ]
    *_, result, words = model.requests[-1].turns
    assert typed in str(words) and ("It was not carried out" in str(result)) == (not created)


async def test_a_typed_yes_is_no_ok_for_several_things(dana: Person, harbor: Client, model: ScriptedModel) -> None:
    other = ("create_task", {"title": "Order toner", "client": "Harbor"})
    model.will(uses(PRINTER, other), "Neither of them, then.")
    conversation = conversation_of(await ask(dana, "The printer is offline, and it needs toner"))
    response = await dana.post("/chat", json={"message": "yes", "conversation_id": conversation})
    assert refusal(response) == (409, "several_waiting")
    assert (await read(dana, conversation))["status"] == "awaiting_approval", "both can still be decided"
    # A no is clear.
    events = await ask(dana, "no", conversation)
    assert [data["call"]["status"] for name, data in events if name == "tool.finished"] == ["declined"] * 2
    assert await count(Task) == 0


async def test_some_things_always_need_an_ok(dana: Person, morgan: Person, model: ScriptedModel) -> None:
    task = (await dana.post("/tasks", json={"title": "Replace the switch"})).json()
    await set_role(morgan, "update_task", "auto")
    model.will(uses(("update_task", {"number": task["number"], "status": "cancelled"})))
    call = open_request(await ask(dana, "Forget about the switch"))
    assert call["approval_reason"] == "Cancelling a task always needs your OK."


async def test_the_assistant_can_do_no_more_than_the_person(
    dana: Person, morgan: Person, bluepeak: Client, renee: Person, model: ScriptedModel
) -> None:
    hidden = (await renee.post("/tasks", json={"title": "Secret of the other team"})).json()
    await set_role(morgan, "update_task", "auto")
    await set_role(morgan, "create_task", "auto")
    wishes = [
        ("get_client_info", {"client": "Bluepeak"}),
        ("search_tasks", {"query": "Secret"}),
        ("get_task", {"number": hidden["number"]}),
        ("update_task", {"number": hidden["number"], "status": "done"}),
        ("create_task", {"title": "For the others", "client": "Bluepeak"}),
        ("create_task", {"title": "For the others", "team": "Field Services"}),
        ("log_activity", {"client": "Bluepeak", "note": "Hello there"}),
        ("summarize_recent_activity", {"team": "Field Services"}),
    ]
    model.will(uses(*wishes), "I cannot see any of that.")
    await ask(dana, "Tell me everything about the other team")
    answers = results_in(model)
    assert not any("Secret" in answer for answer in answers), answers
    assert json.loads(answers[0])["matches"] == []
    assert json.loads(answers[1])["total"] == 0
    assert answers[2] == answers[3] == "This task does not exist, or belongs to another team."
    assert "no client called" in answers[4]
    assert "only choose a team that you belong to" in answers[5]
    assert "no client called" in answers[6]
    assert json.loads(answers[7])["entries_total"] == 0
    assert await count(Task) == 1


async def test_calls_that_make_no_sense_are_explained_to_the_model(
    dana: Person, harbor: Client, model: ScriptedModel
) -> None:
    model.will(
        uses(
            ("make_coffee", {}),
            ("create_task", {"title": "x"}),
            ("create_task", {"title": "Fine", "client": "Zebra"}),
            ("create_task", {"title": "Fine", "due_on": "tomorrow"}),
            ("create_task", {"title": "Fine", "colour": "red"}),
            ("get_task", '{"number": 10'),
        ),
        "Sorry.",
    )
    events = await ask(dana, "Do something strange")
    answers = results_in(model)
    assert answers[0] == "There is no tool called make_coffee."
    assert answers[1].startswith("Invalid input. title: ")
    assert answers[2] == "There is no client called “Zebra” in your teams."
    assert answers[3] == "Write the date like 2026-01-31."
    assert "colour" in answers[4]
    assert answers[5].startswith("Invalid input.")
    assert events[-1] == ("run.finished", {"status": "idle"}), "nobody is asked about something impossible"
    assert [action for action, _ in await audited()] == ["tool.failed"] * 6


async def test_an_error_in_a_tool_is_not_the_end(
    dana: Person, model: ScriptedModel, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def explode(*_: Any, **__: Any) -> None:
        raise RuntimeError("password=hunter2")

    monkeypatch.setattr(type(TOOLS["search_tasks"]), "run", explode)
    model.will(uses(("search_tasks", {})), "Something is wrong with the tasks.")
    events = await ask(dana, "What is open?")
    assert "hunter2" not in str(events) + str(model.requests)
    assert results_in(model) == ["This did not work because of a technical problem in the application."]
    assert "tool failed" in caplog.text


# --- The rights change while the assistant is at work ------------------------


async def test_rights_that_change_while_the_model_is_thinking(
    dana: Person, morgan: Person, harbor: Client, field_team: Team, model: ScriptedModel
) -> None:
    await set_role(morgan, "create_task", "auto")

    def after(**change: Any) -> Callable[[], Awaitable[Any]]:
        async def answer() -> Any:
            assert (await morgan.patch(f"/admin/people/{dana.id}", json=change)).status_code == 200
            return uses(PRINTER)

        return answer

    model.will(after(team_ids=[str(field_team.id)]))
    events = await ask(dana, "Printer")
    assert events[-1][0] == "error"
    assert (events[-1][1]["code"], events[-1][1]["retryable"]) == ("access_changed", False)
    model.will(after(is_active=False))
    assert (await ask(dana, "Printer"))[-1][1]["message"] == "This account is no longer active."
    assert await count(Task) == 0


@pytest.mark.parametrize("ended_by", ["the person", "an administrator"])
async def test_signing_out_stops_what_is_running(
    dana: Person, morgan: Person, harbor: Client, model: ScriptedModel, ended_by: str
) -> None:
    """After a laptop was lost, for example: nothing may be done in its name anymore."""
    await set_role(morgan, "create_task", "auto")

    async def meanwhile() -> Any:
        if ended_by == "the person":
            assert (await dana.post("/auth/logout")).status_code == 204
        else:
            assert (await morgan.post(f"/admin/people/{dana.id}/sign-out")).status_code == 204
        return uses(PRINTER)

    model.will(meanwhile)
    events = await ask(dana, "Printer")
    assert (events[-1][0], events[-1][1]["code"]) == ("error", "session_ended")
    assert await count(Task) == 0


# --- Somebody else's conversation --------------------------------------------


async def test_conversations_are_personal(
    dana: Person, priya: Person, morgan: Person, harbor: Client, model: ScriptedModel
) -> None:
    model.will(uses(PRINTER))
    events = await ask(dana, "The printer at Harbor is offline")
    conversation, call = conversation_of(events), open_request(events)
    message = last(events, "message.completed")["message"]["id"]
    path = f"/chat/conversations/{conversation}"
    for person in (priya, morgan):
        answers = [
            await person.get(path),
            await person.patch(path, json={"title": "Mine"}),
            await person.delete(path),
            await person.post(f"{path}/stop"),
            await person.post(f"{path}/retry"),
            await person.post("/chat", json={"message": "Hi", "conversation_id": conversation}),
            await person.post(f"/chat/actions/{call['id']}/decision", json={"approved": True}),
            await person.put(f"/chat/messages/{message}/rating", json={"rating": 1}),
        ]
        assert [answer.status_code for answer in answers] == [404] * len(answers), person.user.full_name
        assert (await person.get("/chat/conversations", params={"q": "printer"})).json()["total"] == 0
    assert await count(Task) == 0

    # Administrators can read it, and that is written down.
    assert (await priya.get(f"/admin/conversations/{conversation}")).status_code == 403
    seen = (await morgan.get(f"/admin/conversations/{conversation}")).json()
    assert (seen["user"]["full_name"], seen["question_count"], seen["tool_call_count"]) == ("Dana Whitfield", 1, 1)
    assert await audited("conversation.") == [("conversation.read", "The printer at Harbor is offline")]
    # So is what they look for. The list alone is not worth an entry.
    assert (await morgan.get("/admin/conversations")).json()["total"] == 1
    for page in (0, 30):
        await morgan.get("/admin/conversations", params={"q": "printer", "offset": page})
    [searched] = (await morgan.get("/admin/audit", params={"action": "conversation.searched"})).json()["items"]
    assert (searched["summary"], searched["actor_name"]) == (
        "Searched all conversations for “printer”",
        "Morgan Ellery",
    )


async def test_managing_ones_own_conversations(dana: Person, model: ScriptedModel) -> None:
    model.will("One", "Two")
    first = conversation_of(await ask(dana, "First"))
    second = conversation_of(await ask(dana, "Second"))
    path = f"/chat/conversations/{first}"
    assert (await dana.patch(path, json={"title": "Pinned one", "pinned": True})).json()["pinned"] is True
    listed = (await dana.get("/chat/conversations")).json()["items"]
    assert [row["id"] for row in listed] == [first, second], "pinned first"
    found = (await dana.get("/chat/conversations", params={"q": "two"})).json()["items"]
    assert [row["id"] for row in found] == [second], "the search looks into the answers"
    assert (await dana.delete(path)).status_code == 204
    assert (await dana.get(path)).status_code == 404
    assert await audited("conversation.") == [("conversation.deleted", listed[0]["created_at"][:10])]
    assert await count(UsageEvent) == 2, "what it has cost stays known"


async def test_rating_an_answer(dana: Person, morgan: Person, model: ScriptedModel) -> None:
    model.will("The answer is 42.")
    events = await ask(dana, "Why?")
    question, answer = [data["message"]["id"] for name, data in events if name == "message.completed"]
    rate = f"/chat/messages/{answer}/rating"
    assert (await dana.put(rate, json={"rating": -1, "note": "Wrong"})).status_code == 204
    assert (await dana.put(f"/chat/messages/{question}/rating", json={"rating": 1})).status_code == 422
    assert (await dana.put(rate, json={"rating": 5})).status_code == 422
    bad = (await morgan.get("/admin/conversations", params={"badly_rated": True})).json()["items"]
    assert [(row["id"], row["bad_ratings"]) for row in bad] == [(conversation_of(events), 1)]
    detail = (await morgan.get(f"/admin/conversations/{bad[0]['id']}")).json()
    assert detail["messages"][-1]["rating_note"] == "Wrong"
    await dana.put(rate, json={"rating": None})
    assert (await morgan.get("/admin/conversations", params={"badly_rated": True})).json()["total"] == 0


# --- When the model has problems ---------------------------------------------


@pytest.fixture
def no_pauses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(agent_service, "_RETRY_PAUSES", (0, 0))


BUSY = ModelError("The AI service is busy.", code="overloaded", retryable=True)


async def test_a_passing_problem_is_tried_again(dana: Person, model: ScriptedModel, no_pauses: None) -> None:
    model.will(BUSY, says("", Stop.FAILED), "Here I am.")
    events = await ask(dana, "Hello?")
    assert names(events).count("text.reset") == 2
    assert text_of(last(events, "message.completed")["message"]) == "Here I am."
    assert events[-1][0] == "run.finished"


async def test_after_an_error_the_question_is_still_there(dana: Person, model: ScriptedModel, no_pauses: None) -> None:
    model.will(BUSY, BUSY, BUSY)
    events = await ask(dana, "Hello?")
    assert events[-1] == ("error", {"code": "overloaded", "message": "The AI service is busy.", "retryable": True})
    conversation = conversation_of(events)
    stored = await read(dana, conversation)
    assert [message["role"] for message in stored["messages"]] == ["user"]
    assert (stored["status"], stored["is_working"]) == ("idle", False)

    model.will("Here I am.")
    again = read_events(await dana.post(f"/chat/conversations/{conversation}/retry"))
    assert text_of(last(again, "message.completed")["message"]) == "Here I am."
    assert len(model.requests[-1].turns) == 1, "the question was not repeated"
    nothing = await dana.post(f"/chat/conversations/{conversation}/retry")
    assert refusal(nothing) == (409, "nothing_to_retry")


async def test_a_problem_that_does_not_pass_is_reported_at_once(dana: Person, model: ScriptedModel) -> None:
    model.will(ModelError("The key is wrong.", code="misconfigured"))
    events = await ask(dana, "Hello?")
    assert (events[-1][1]["code"], events[-1][1]["retryable"]) == ("misconfigured", False)
    assert len(model.requests) == 1


async def test_what_was_refused_is_not_shown_to_the_model_again(dana: Person, model: ScriptedModel) -> None:
    model.will("Hello.", says("", Stop.REFUSAL), "Of course.")
    conversation = conversation_of(await ask(dana, "Hi"))
    refused = await ask(dana, "Something forbidden", conversation)
    message = last(refused, "message.completed")["message"]
    assert message["stop_reason"] == "refusal"
    assert text_of(message).startswith("I can’t help with this request.")
    await ask(dana, "What is open?", conversation)
    assert "forbidden" not in str(model.requests[-1].turns)
    assert [type(turn).__name__ for turn in model.requests[-1].turns] == ["UserTurn", "AssistantTurn", "UserTurn"]


async def test_an_answer_that_was_cut_off_says_so(dana: Person, model: ScriptedModel) -> None:
    # A call that was cut off as well must not run: nobody knows what is missing in it.
    model.will(uses(("log_activity", {"note": "Half a"}), text="Once upon a", stop=Stop.MAX_TOKENS))
    events = await ask(dana, "Tell me a story")
    message = last(events, "message.completed")["message"]
    assert message["stop_reason"] == "max_tokens"
    assert await count(ActivityLog, ActivityLog.action == "note.added") == 0


async def test_the_number_of_steps_is_limited(dana: Person, morgan: Person, model: ScriptedModel) -> None:
    built_in = (await morgan.get("/admin/assistant/0")).json()
    fields = ("system_prompt", "voice_prompt", "effort", "voice_effort", "max_output_tokens", "suggestions", "basis")
    changed = {name: built_in[name] for name in fields} | {"max_steps": 2, "tool_descriptions": {}}
    draft = (await morgan.put("/admin/assistant/draft", json=changed)).json()
    assert (await morgan.post("/admin/assistant/draft/publish", json={"basis": draft["basis"]})).status_code == 200
    look = uses(("search_tasks", {}))
    model.will(look, look, "That is all I know.")
    events = await ask(dana, "Search forever")
    assert [request.allow_tools for request in model.requests] == [True, True, False]
    assert events[-1][0] == "run.finished"


async def test_a_conversation_that_has_become_too_long(dana: Person, model: ScriptedModel) -> None:
    limit = get_settings().context_limit_tokens
    model.will(says("Long", input=limit + 1))
    conversation = conversation_of(await ask(dana, "A lot of text"))
    more = await dana.post("/chat", json={"message": "More", "conversation_id": conversation})
    assert refusal(more) == (409, "conversation_full")
    assert len((await read(dana, conversation))["messages"]) == 2


async def test_long_results_are_cut(dana: Person, model: ScriptedModel) -> None:
    for number in range(3):
        task = (await dana.post("/tasks", json={"title": f"Task {number}", "description": "x" * 10_000})).json()
        for _ in range(4):
            await dana.post(f"/tasks/{task['id']}/comments", json={"body": "y" * 5_000})
    comments = 20
    for _ in range(comments - 4):
        await dana.post(f"/tasks/{task['id']}/comments", json={"body": "y" * 5_000})
    model.will(uses(("get_task", {"number": task["number"]})), "Long.")
    await ask(dana, "Read it")
    result = results_in(model)[0]
    assert len(result) < 41_000
    assert result.endswith("(cut off; ask for less at a time)")


# --- Stopping, leaving and coming back ---------------------------------------


async def first_conversation(person: Person) -> str:
    async def newest() -> str | None:
        items = (await person.get("/chat/conversations")).json()["items"]
        return items[0]["id"] if items else None

    return await until(newest)


async def test_stopping_an_answer(dana: Person, model: ScriptedModel) -> None:
    model.pause = 0.05
    model.will("word " * 200)
    asking = asyncio.create_task(dana.post("/chat", json={"message": "Tell me a long story"}))
    conversation = await first_conversation(dana)
    await until(lambda: _is_working(dana, conversation))
    await asyncio.sleep(0.3)
    assert (await dana.post(f"/chat/conversations/{conversation}/stop")).status_code == 204
    await asyncio.wait_for(asking, 3)
    stored = await until(lambda: _finished(dana, conversation))
    answer = stored["messages"][-1]
    assert answer["stop_reason"] == "interrupted"
    assert 0 < text_of(answer).count("word") < 100
    # The model knows what the person has read.
    model.will("Sure.")
    await ask(dana, "Go on", conversation)
    assert "word word" in str(model.requests[-1].turns[1])
    # Stopping when nothing is going on is no error.
    assert (await dana.post(f"/chat/conversations/{conversation}/stop")).status_code == 204


async def _is_working(person: Person, conversation: str) -> bool:
    return bool((await read(person, conversation))["is_working"])


async def _finished(person: Person, conversation: str) -> dict[str, Any] | None:
    stored = await read(person, conversation)
    return stored if not stored["is_working"] else None


async def test_an_action_that_has_begun_is_finished_even_if_somebody_presses_stop(
    dana: Person, morgan: Person, harbor: Client, model: ScriptedModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    await set_role(morgan, "create_task", "auto")
    tool, begun = type(TOOLS["create_task"]), asyncio.Event()
    original = tool.run

    async def slow(self: Any, context: Any, args: Any) -> Any:
        begun.set()
        await asyncio.sleep(0.3)
        return await original(self, context, args)

    monkeypatch.setattr(tool, "run", slow)
    model.will(uses(PRINTER, ("create_task", {"title": "Order toner"})))
    asking = asyncio.create_task(dana.post("/chat", json={"message": "Printer and toner"}))
    await begun.wait()
    conversation = await first_conversation(dana)
    await dana.post(f"/chat/conversations/{conversation}/stop")
    await asyncio.wait_for(asking, 3)
    stored = await until(lambda: _finished(dana, conversation))
    calls = [part["call"] for part in stored["messages"][-1]["parts"] if part["type"] == "tool"]
    assert [call["status"] for call in calls] == ["succeeded", "interrupted"]
    assert await count(Task) == 1
    # Going on tells the model exactly that.
    model.will("One task was created.")
    read_events(await dana.post(f"/chat/conversations/{conversation}/retry"))
    assert results_in(model)[1] == "The assistant was stopped before this action began. It was not carried out."


async def test_the_answer_is_finished_when_the_browser_is_gone(
    server_url: str, dana: Person, model: ScriptedModel
) -> None:
    model.pause = 0.03
    model.will("word " * 20 + "end")
    async with (
        httpx.AsyncClient(base_url=server_url, headers=dana.headers) as browser,
        browser.stream("POST", "/api/v1/chat", json={"message": "Tell me something"}) as response,
    ):
        async for line in response.aiter_lines():
            if line == "event: text.delta":
                break
    conversation = await first_conversation(dana)
    assert await _is_working(dana, conversation)
    stored = await until(lambda: _finished(dana, conversation))
    assert text_of(stored["messages"][-1]).endswith("end")
    assert stored["messages"][-1]["stop_reason"] == "end"


async def test_one_answer_at_a_time(dana: Person, model: ScriptedModel) -> None:
    model.pause = 0.05
    model.will("word " * 20)
    asking = asyncio.create_task(dana.post("/chat", json={"message": "First"}))
    conversation = await first_conversation(dana)
    await until(lambda: _is_working(dana, conversation))
    second = await dana.post("/chat", json={"message": "Second", "conversation_id": conversation})
    assert refusal(second) == (409, "busy")
    await asking
    assert len((await read(dana, conversation))["messages"]) == 2


async def test_a_run_has_an_end(dana: Person, model: ScriptedModel, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "answer_timeout_seconds", 0.3)
    model.pause = 0.05
    model.will("word " * 50)
    events = await ask(dana, "Think forever")
    assert (events[-1][0], events[-1][1]["code"], events[-1][1]["retryable"]) == ("error", "timeout", False)
    assert "You can ask it to go on." in events[-1][1]["message"]
    stored = await read(dana, conversation_of(events))
    assert stored["messages"][-1]["stop_reason"] == "interrupted"


async def test_a_server_that_died_in_the_middle(dana: Person, harbor: Client, model: ScriptedModel) -> None:
    """Nobody knows whether the action was carried out, and the model is told just that."""
    model.will(uses(PRINTER), "I will check first.")
    events = await ask(dana, "Printer")
    async with system_session("test: the server dies while the action runs") as db:
        await db.execute(ToolCall.__table__.update().values(status=ToolCallStatus.RUNNING))
        await db.commit()
    await ask(dana, "Did it work?", conversation_of(events))
    assert "It may or may not have been carried out" in results_in(model)[0]
    assert await audited() == [("tool.interrupted", "create_task")]


async def test_a_conversation_deleted_in_the_middle(dana: Person, model: ScriptedModel) -> None:
    async def delete() -> str:
        assert (await dana.delete(f"/chat/conversations/{await first_conversation(dana)}")).status_code == 204
        return "Too late."

    model.will(delete)
    events = await ask(dana, "Hello")
    assert (events[-1][0], events[-1][1]["code"]) == ("error", "not_found")
    assert await count(Message) == 0


# --- Money and speed ---------------------------------------------------------


async def test_what_an_answer_costs(dana: Person, morgan: Person, model: ScriptedModel) -> None:
    get_settings().model_prices["scripted-1"] = _price()
    try:
        model.will(uses(("search_tasks", {})), says("Nothing.", input=2_000, output=1_000))
        await ask(dana, "What is open?")
    finally:
        del get_settings().model_prices["scripted-1"]
    async with system_session("test") as db:
        rows = list(await db.scalars(select(UsageEvent).order_by(UsageEvent.created_at)))
    assert [(row.input_tokens, row.output_tokens, row.cost_micros, row.priced) for row in rows] == [
        (100, 20, 180, True),
        (2_000, 1_000, 6_000, True),
    ]
    assert {(row.user_id, row.purpose, row.provider) for row in rows} == {(dana.id, "chat", "scripted")}
    stats = (await morgan.get("/admin/stats", params={"days": 7})).json()
    assert "6180" in json.dumps(stats), "both calls, in micro-dollars"


def _price() -> Any:
    from app.core.config import ModelPrice

    return ModelPrice(input=1, output=4)


async def test_budgets(dana: Person, priya: Person, morgan: Person, harbor: Client, model: ScriptedModel) -> None:
    model.will(uses(PRINTER), "Hello.")
    call = open_request(await ask(dana, "Printer"))
    async with system_session("test data") as db:
        db.add(UsageEvent(kind="llm", purpose="chat", provider="x", model="x", user_id=dana.id, cost_micros=2_000_000))
        await db.commit()

    await morgan.patch("/admin/settings", json={"daily_budget_per_person": 1})
    refused = await dana.post("/chat", json={"message": "Hi"})
    assert refusal(refused) == (429, "budget_used_up")
    assert "You have used up your budget" in refused.json()["error"]["message"]
    assert (await ask(priya, "Hi"))[-1][0] == "run.finished"
    # The decision itself costs nothing. It counts, and only the answer to it has to wait.
    after = await decide(dana, call)
    assert await count(Task) == 1
    assert (after[-1][0], after[-1][1]["code"]) == ("error", "budget_used_up")

    await morgan.patch("/admin/settings", json={"daily_budget_per_person": None, "monthly_budget": 2})
    refused = await priya.post("/chat", json={"message": "Hi"})
    assert "The company's budget" in refused.json()["error"]["message"]
    await morgan.patch("/admin/settings", json={"monthly_budget": 3})
    model.will("Hello.")
    assert (await ask(dana, "Hi"))[-1][0] == "run.finished"


async def test_too_many_messages(dana: Person, renee: Person, model: ScriptedModel) -> None:
    get_settings().messages_per_minute, before = 2, get_settings().messages_per_minute
    try:
        model.will("One", "Two", "Three")
        await ask(dana, "One")
        await ask(dana, "Two")
        third = await dana.post("/chat", json={"message": "Three"})
        assert refusal(third) == (429, "rate_limited")
        assert int(third.headers["retry-after"]) > 0
        assert (await ask(renee, "One"))[-1][0] == "run.finished"
    finally:
        get_settings().messages_per_minute = before


async def test_without_a_model_the_rest_still_works(dana: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.llm.factory.find_provider", lambda: None)
    monkeypatch.setattr("app.api.chat.find_provider", lambda: None)
    assert (await dana.get("/chat/status")).json()["state"] == "not_configured"
    assert refusal(await dana.post("/chat", json={"message": "Hi"})) == (503, "ai_not_configured")
    assert (await dana.get("/chat/conversations")).json()["total"] == 0


# --- The tools as the model sees them ----------------------------------------


def test_every_tool_is_described_in_a_way_that_models_understand() -> None:
    assert len(TOOLS) == 12
    for name, tool in TOOLS.items():
        spec = tool.spec()
        assert spec.name == name
        assert len(spec.description) > 40 and not spec.description.startswith("TODO")
        assert spec.parameters["type"] == "object"
        assert spec.parameters["additionalProperties"] is False
        text = json.dumps(spec.parameters)
        assert not any(word in text for word in ('"$ref"', '"$defs"', '"title": "', '"null"')), text
        for field, schema in spec.parameters["properties"].items():
            assert "type" in schema or "anyOf" in schema or "enum" in schema, f"{name}.{field}"
