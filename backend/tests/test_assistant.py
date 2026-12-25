"""The configuration of the assistant: versions, trying them out, and who may use which tool."""

import asyncio
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import system_session
from app.core.redis import get_redis, user_channel
from app.models import Client, Conversation, Message, Task, ToolCall, UsageEvent
from app.services import activity_service, assistant_service
from app.services.llm.factory import find_provider
from app.tools import TOOLS
from tests.conftest import Person
from tests.helpers import ScriptedModel, last, read_events, refusal, until, uses

PROMPT = "You are the assistant of a small company. Answer in one sentence."


async def opened(person: Person) -> dict[str, Any]:
    """Where the editor begins: with the draft, or else with the version in use."""
    summaries = (await person.get("/admin/assistant")).json()
    [first, *_] = [row for status in ("draft", "published") for row in summaries if row["status"] == status]
    return (await person.get(f"/admin/assistant/{first['version']}")).json()


async def save(person: Person, **values: Any) -> dict[str, Any]:
    body = {"system_prompt": PROMPT, "basis": (await opened(person))["basis"], **values}
    response = await person.put("/admin/assistant/draft", json=body)
    assert response.status_code == 200, response.text
    return response.json()


async def publish(person: Person, **values: Any) -> dict[str, Any]:
    draft = await save(person, **values)
    response = await person.post("/admin/assistant/draft/publish", json={"basis": draft["basis"]})
    assert response.status_code == 200, response.text
    return response.json()


async def versions(person: Person) -> list[tuple[int, str]]:
    return [(row["version"], row["status"]) for row in (await person.get("/admin/assistant")).json()]


async def ask(person: Person, message: str) -> list[tuple[str, dict[str, Any]]]:
    return read_events(await person.post("/chat", json={"message": message}))


async def rows(model: Any) -> int:
    async with system_session("test") as db:
        return await db.scalar(select(func.count()).select_from(model)) or 0


# --- Versions ----------------------------------------------------------------


async def test_from_the_built_in_version_to_a_new_one(morgan: Person, dana: Person, model: ScriptedModel) -> None:
    assert await versions(morgan) == [(0, "published")]
    built_in = (await morgan.get("/admin/assistant/0")).json()
    assert (built_in["max_steps"], built_in["effort"], built_in["voice_effort"]) == (12, "medium", "low")

    draft = await save(morgan, note="Shorter answers", max_steps=3, suggestions=["What is overdue?"])
    assert (draft["version"], draft["status"], draft["created_by"]["full_name"]) == (1, "draft", "Morgan Ellery")
    assert await versions(morgan) == [(1, "draft"), (0, "published")]
    model.will("Old", "New")
    await ask(dana, "Before")
    assert model.requests[-1].system == built_in["system_prompt"], "a draft changes nothing for people"

    # Saved again, it is still the same draft.
    published = await publish(morgan, note="Shorter answers", max_steps=4, effort="low")
    assert (published["version"], published["max_steps"]) == (1, 4)
    assert (published["status"], published["published_by"]["full_name"]) == ("published", "Morgan Ellery")
    assert await versions(morgan) == [(1, "published"), (0, "archived")]
    await ask(dana, "After")
    request = model.requests[-1]
    assert (request.system, request.effort) == (PROMPT, "low")

    log = (await morgan.get("/admin/audit", params={"action": "assistant"})).json()["items"]
    assert [entry["summary"] for entry in log] == [
        "Published version 1 of the assistant: Shorter answers",
        "Edited the draft of version 1",
        "Edited the draft of version 1",
    ]


async def test_an_old_version_comes_back_as_a_new_one(morgan: Person) -> None:
    await publish(morgan, note="First", max_steps=3)
    await publish(morgan, note="Second", max_steps=5, system_prompt="Another text for the assistant to follow.")
    draft = await save(morgan, note="Not finished")
    assert refusal(await morgan.post("/admin/assistant/1/restore")) == (409, "draft")
    assert (await morgan.delete("/admin/assistant/draft", params={"basis": draft["basis"]})).status_code == 204
    restored = (await morgan.post("/admin/assistant/1/restore")).json()
    assert (restored["version"], restored["note"], restored["max_steps"]) == (3, "Back to version 1", 3)
    assert restored["system_prompt"] == PROMPT
    assert await versions(morgan) == [(3, "published"), (2, "archived"), (1, "archived"), (0, "archived")]
    # Also the built-in one.
    built_in = (await morgan.post("/admin/assistant/0/restore")).json()
    assert (built_in["max_steps"], built_in["note"]) == (12, "Back to the built-in version")


async def test_what_is_not_there(morgan: Person) -> None:
    for response in (
        await morgan.get("/admin/assistant/7"),
        await morgan.post("/admin/assistant/7/restore"),
        await morgan.delete("/admin/assistant/draft", params={"basis": ""}),
        await morgan.post("/admin/assistant/draft/publish", json={"basis": ""}),
    ):
        assert refusal(response) == (404, "not_found")


async def test_two_administrators_start_a_draft_at_once(morgan: Person, model: ScriptedModel) -> None:
    basis = (await opened(morgan))["basis"]
    answers = await asyncio.gather(
        *(
            morgan.put("/admin/assistant/draft", json={"system_prompt": PROMPT, "max_steps": steps, "basis": basis})
            for steps in (3, 4, 5, 6)
        )
    )
    [saved] = [answer.json() for answer in answers if answer.status_code == 200]
    assert {refusal(answer) for answer in answers if answer.status_code != 200} == {(409, "overtaken")}
    assert await versions(morgan) == [(1, "draft"), (0, "published")]
    assert (await opened(morgan))["max_steps"] == saved["max_steps"]


async def test_nobody_replaces_a_draft_that_they_have_not_seen(morgan: Person) -> None:
    """Two administrators have opened the same page, and both change something."""
    before = await opened(morgan)
    mine = {"system_prompt": PROMPT, "note": "Mine", "basis": before["basis"]}
    first = (await morgan.put("/admin/assistant/draft", json=mine)).json()
    assert first["basis"] != before["basis"]
    # The same once more, because the answer got lost: it is there already.
    assert (await morgan.put("/admin/assistant/draft", json=mine)).json() == first

    theirs = {**mine, "note": "Theirs", "max_steps": 5}
    assert refusal(await morgan.put("/admin/assistant/draft", json=theirs)) == (409, "overtaken")
    assert (await opened(morgan))["note"] == "Mine"
    # Now they have seen it, and replace it all the same.
    second = await morgan.put("/admin/assistant/draft", json={**theirs, "basis": first["basis"]})
    assert (second.status_code, second.json()["note"]) == (200, "Theirs")

    # Whoever still sees the first draft neither publishes nor discards the second one.
    old = {"basis": first["basis"]}
    assert refusal(await morgan.post("/admin/assistant/draft/publish", json=old)) == (409, "overtaken")
    assert refusal(await morgan.delete("/admin/assistant/draft", params=old)) == (409, "overtaken")
    assert await versions(morgan) == [(1, "draft"), (0, "published")]
    log = (await morgan.get("/admin/audit", params={"action": "assistant"})).json()["items"]
    assert [entry["action"] for entry in log] == ["assistant.draft_saved"] * 2


@pytest.mark.parametrize(
    "changes",
    [
        {"system_prompt": "Too short"},
        {"max_steps": 0},
        {"max_steps": 31},
        {"max_output_tokens": 10},
        {"effort": "extreme"},
        {"model": "rm -rf /"},
        {"suggestions": ["Fine"] * 9},
        {"tool_descriptions": {"delete_everything": "x"}},
        {"unknown_field": 1},
    ],
)
async def test_configurations_that_make_no_sense(morgan: Person, changes: dict[str, Any]) -> None:
    body = {"system_prompt": PROMPT, "basis": (await opened(morgan))["basis"], **changes}
    assert refusal(await morgan.put("/admin/assistant/draft", json=body)) == (422, "invalid_input")
    assert await versions(morgan) == [(0, "published")]


async def test_descriptions_of_tools(morgan: Person, dana: Person, model: ScriptedModel) -> None:
    """Only what differs is stored, so that a better built-in description of the next release arrives."""
    built_in = TOOLS["get_task"].description
    given = {"search_tasks": "Only for urgent questions.", "search_clients": "", "get_task": built_in}
    config = await publish(morgan, tool_descriptions=given)
    assert config["tool_descriptions"] == {"search_tasks": "Only for urgent questions."}
    model.will("Ok")
    await ask(dana, "Hello")
    told = {tool.name: tool.description for tool in model.requests[-1].tools}
    assert told["search_tasks"] == "Only for urgent questions."
    assert told["get_task"] == built_in


async def test_suggestions_reach_the_people(morgan: Person, dana: Person, model: ScriptedModel) -> None:
    assert (await dana.get("/chat/status")).json()["suggestions"] == list(assistant_service.SUGGESTIONS)
    await publish(morgan, suggestions=["What did we do last week?"])
    assert (await dana.get("/chat/status")).json()["suggestions"] == ["What did we do last week?"]


async def test_nothing_is_suggested_that_would_be_refused(morgan: Person, dana: Person, model: ScriptedModel) -> None:
    path = "/admin/tools/create_task/roles/support"
    assert (await morgan.put(path, json={"permission": "off"})).status_code == 204
    assert (await dana.get("/chat/status")).json()["suggestions"] == [
        text for text, tool in assistant_service.SUGGESTIONS.items() if tool != "create_task"
    ]
    assert len((await morgan.get("/chat/status")).json()["suggestions"]) == len(assistant_service.SUGGESTIONS)
    assert set(assistant_service.SUGGESTIONS.values()) <= set(TOOLS)


async def test_another_model_for_talking(morgan: Person, dana: Person, model: ScriptedModel) -> None:
    await publish(morgan, model="scripted-2", voice_model="scripted-fast", voice_effort="medium")
    model.will("Typed", "Spoken")
    await ask(dana, "Hello")
    assert model.requests[-1].model == "scripted-2"
    body = {"message": "Hello", "version": 1, "speaking": True}
    read_events(await morgan.post("/admin/assistant/try", json=body))
    assert (model.requests[-1].model, model.requests[-1].effort) == ("scripted-fast", "medium")
    # A name that the connected provider does not know: the assistant goes on with the default.
    await publish(morgan, model="claude-opus-5-6")
    model.will("Still here")
    await ask(dana, "Hello")
    assert model.requests[-1].model == "scripted-1"


# --- Trying one out ----------------------------------------------------------


async def test_a_test_run_leaves_nothing_behind_but_its_cost(
    morgan: Person, harbor: Client, model: ScriptedModel
) -> None:
    await save(morgan, max_steps=5)
    model.will(
        uses(("search_clients", {"query": "Harbor"})),
        uses(("create_task", {"title": "Printer is offline", "client": "Harbor"})),
        "Done.",
    )
    body = {"message": "Create a ticket", "version": 1}
    events = read_events(await morgan.post("/admin/assistant/try", json=body))
    assert last(events, "run.finished") == {"status": "idle"}
    # What reads is real. What would change something only says what it would have done, and asks nobody.
    messages = [data["message"] for name, data in events if name == "message.completed"]
    calls = [part["call"] for message in messages for part in message["parts"] if part["type"] == "tool"]
    lookup, change = calls
    assert (lookup["tool_name"], change["tool_name"]) == ("search_clients", "create_task")
    assert (change["status"], change["summary"]) == ("succeeded", "Test run, nothing changed")
    # The administrator knows that it is a test. The model does not, or it would answer differently.
    [result] = model.requests[-1].turns[-1].results
    assert "Printer is offline" in result.output and "test" not in result.output.lower()
    assert [data["call"]["tool_name"] for name, data in events if name == "tool.finished"] == ["search_clients"]
    assert PROMPT in model.requests[0].system
    assert [await rows(table) for table in (Task, Conversation, Message, ToolCall)] == [0, 0, 0, 0]
    async with system_session("test") as db:
        spent = (await db.scalars(select(UsageEvent))).all()
        assert {(event.purpose, event.config_version, event.user_id) for event in spent} == {("sandbox", 1, morgan.id)}


async def test_only_administrators_try(dana: Person, priya: Person, morgan: Person, model: ScriptedModel) -> None:
    body = {"message": "Hello", "version": 0}
    for person in (dana, priya):
        assert refusal(await person.post("/admin/assistant/try", json=body)) == (403, "forbidden")
    assert refusal(await morgan.post("/admin/assistant/try", json={**body, "version": 9})) == (404, "not_found")


# --- What it is connected to -------------------------------------------------


async def test_the_connection(morgan: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    demo = (await morgan.get("/admin/assistant/connection")).json()
    assert (demo["provider"], demo["stt"], demo["tts"]) == ("demo", "browser", "browser")
    monkeypatch.setattr(get_settings(), "llm_provider", "anthropic")
    monkeypatch.setattr(get_settings(), "anthropic_api_key", SecretStr("sk-secret"))
    find_provider.cache_clear()
    try:
        response = await morgan.get("/admin/assistant/connection")
    finally:
        find_provider.cache_clear()
    claude = response.json()
    assert (claude["provider"], claude["default_model"]) == ("anthropic", "claude-opus-5-6")
    prices = {option["name"]: (option["input_price"], option["output_price"]) for option in claude["models"]}
    assert prices["claude-opus-5-6"] == (4, 20)
    assert "sk-secret" not in response.text


# --- Tools and permissions ---------------------------------------------------


async def test_permissions_by_role_and_person(morgan: Person, dana: Person, priya: Person) -> None:
    def of(access: list[dict[str, Any]], tool: str) -> tuple[str, str]:
        return next((row["permission"], row["source"]) for row in access if row["name"] == tool)

    assert of((await dana.get("/tools")).json(), "create_task") == ("ask", "default")
    path = "/admin/tools/create_task"
    assert (await morgan.put(f"{path}/roles/support", json={"permission": "off"})).status_code == 204
    body = {"permission": "auto", "reason": "Closes hundreds of tickets a day"}
    assert (await morgan.put(f"{path}/people/{dana.id}", json=body)).status_code == 204
    assert of((await dana.get("/tools")).json(), "create_task") == ("auto", "person")
    assert of((await priya.get("/tools")).json(), "create_task") == ("ask", "default")

    matrix = (await morgan.get("/admin/tools")).json()
    tool = next(tool for tool in matrix["tools"] if tool["name"] == "create_task")
    assert tool["permissions"] == {"support": "off", "manager": "ask", "admin": "ask"}
    [exception] = matrix["exceptions"]
    assert (exception["user"]["full_name"], exception["role"], exception["reason"]) == (
        "Dana Whitfield",
        "support",
        "Closes hundreds of tickets a day",
    )

    # Set twice, there is still one.
    await morgan.put(f"{path}/people/{dana.id}", json={"permission": "ask"})
    [exception] = (await morgan.get("/admin/tools")).json()["exceptions"]
    assert (exception["permission"], exception["reason"]) == ("ask", "")
    assert (await morgan.delete(f"{path}/people/{dana.id}")).status_code == 204
    assert refusal(await morgan.delete(f"{path}/people/{dana.id}")) == (404, "not_found")
    assert of((await dana.get("/tools")).json(), "create_task") == ("off", "role")

    log = (await morgan.get("/admin/audit", params={"action": "permission"})).json()["items"]
    title = TOOLS["create_task"].title
    assert [entry["summary"] for entry in reversed(log)] == [
        f"“{title}” for support: off",
        f"“{title}” only for Dana Whitfield: on its own (Closes hundreds of tickets a day)",
        f"“{title}” only for Dana Whitfield: asks first",
        f"“{title}” for Dana Whitfield: the exception was removed",
    ]


async def test_what_a_tool_does_is_said_for_people(morgan: Person) -> None:
    for tool in (await morgan.get("/admin/tools")).json()["tools"]:
        about = tool["about"]
        assert 20 < len(about) <= 120 and about.endswith("."), tool["name"]
        assert about != tool["description"], "that one is written for the model"


async def test_permissions_that_make_no_sense(morgan: Person, dana: Person) -> None:
    nobody = "00000000-0000-0000-0000-000000000001"
    ask_first = {"permission": "ask"}
    wrong = [
        (await morgan.put("/admin/tools/no_such_tool/roles/support", json=ask_first), 404),
        (await morgan.put(f"/admin/tools/create_task/people/{nobody}", json=ask_first), 404),
        (await morgan.put("/admin/tools/create_task/roles/owner", json=ask_first), 422),
        (await morgan.put("/admin/tools/create_task/roles/support", json={"permission": "maybe"}), 422),
        (await dana.put("/admin/tools/create_task/roles/support", json={"permission": "auto"}), 403),
    ]
    assert [response.status_code for response, _ in wrong] == [code for _, code in wrong]


# --- Settings ----------------------------------------------------------------


async def test_settings(morgan: Person) -> None:
    before = (await morgan.get("/admin/settings")).json()
    changes = {"monthly_budget": 250.5, "keep_conversations_days": 90, "company_about": "IT support."}
    after = (await morgan.patch("/admin/settings", json=changes)).json()
    assert after == {**before, **changes}
    # Nothing new: nothing in the log.
    await morgan.patch("/admin/settings", json={"keep_conversations_days": 90})
    await morgan.patch("/admin/settings", json={"monthly_budget": None})
    log = (await morgan.get("/admin/audit", params={"action": "settings"})).json()["items"]
    assert [entry["summary"] for entry in reversed(log)] == [
        'Changed the settings: company description "IT support.", monthly budget "250.5", '
        'days that conversations are kept "90"',
        "Changed the settings: monthly budget removed",
    ]
    for wrong in ({"company_name": None}, {"monthly_budget": -1}, {"keep_conversations_days": 0}, {"x": 1}):
        assert refusal(await morgan.patch("/admin/settings", json=wrong)) == (422, "invalid_input")


# --- Conversations of others -------------------------------------------------


async def test_administrators_find_and_read_conversations(
    morgan: Person, dana: Person, renee: Person, harbor: Client, model: ScriptedModel
) -> None:
    model.will(uses(("search_tasks", {"query": "printer"})), "No printers today.", "Good morning.")
    first = await ask(dana, "Is a printer broken?")
    await ask(renee, "Good morning")
    answer = last(first, "message.completed")["message"]
    await dana.put(f"/chat/messages/{answer['id']}/rating", json={"rating": -1, "note": "There were two."})

    async def found(**filters: Any) -> list[str]:
        listed = (await morgan.get("/admin/conversations", params=filters)).json()
        assert listed["total"] == len(listed["items"])
        return [row["user"]["full_name"] for row in listed["items"]]

    assert await found() == ["Renee Castillo", "Dana Whitfield"]
    assert await found(q="PRINTER") == ["Dana Whitfield"]
    assert await found(user_id=str(renee.id)) == ["Renee Castillo"]
    assert await found(tool="search_tasks") == await found(badly_rated=True) == ["Dana Whitfield"]
    assert await found(channel="voice") == []

    conversation = first[0][1]["conversation"]["id"]
    detail = (await morgan.get(f"/admin/conversations/{conversation}")).json()
    assert (detail["question_count"], detail["tool_call_count"], detail["bad_ratings"]) == (1, 1, 1)
    said = detail["messages"][-1]
    assert (said["rating_note"], said["config_version"], said["provider"]) == ("There were two.", 0, "scripted")
    assert said["timings"]["run_ms"] >= 0
    # Reading what somebody else said leaves a trace.
    log = (await morgan.get("/admin/audit", params={"conversation_id": conversation})).json()["items"]
    assert (log[0]["summary"], log[0]["entity_label"]) == (
        "Read a conversation of Dana Whitfield",
        "Is a printer broken?",
    )
    assert "There were two." not in str(log)


async def test_open_pages_learn_about_changes(morgan: Person, dana: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    # All databases of a Redis server share its channels, so the other test processes would be heard as well.
    everyone = f"live:everyone:{dana.id}"
    monkeypatch.setattr(activity_service, "EVERYONE", everyone)
    async with get_redis().pubsub(ignore_subscribe_messages=True) as pubsub:
        await pubsub.subscribe(everyone, user_channel(dana.id))
        await publish(morgan)
        await morgan.put("/admin/tools/create_task/roles/support", json={"permission": "off"})
        await morgan.put(f"/admin/tools/create_task/people/{dana.id}", json={"permission": "ask"})
        await morgan.patch("/admin/settings", json={"company_name": "Another name"})
        heard: list[str] = []

        async def everything() -> bool:
            if message := await pubsub.get_message(timeout=0.05):
                heard.append(message["data"])
            return len(heard) >= 5

        await until(everything)
    kinds = [text.split('"')[3] for text in heard]
    assert kinds == ["draft.changed", "assistant.changed", "tools.changed", "tools.changed", "settings.changed"]
