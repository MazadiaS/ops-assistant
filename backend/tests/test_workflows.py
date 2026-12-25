"""Internal workflows: writing them, starting them, and what happens when something goes wrong on the way."""

import asyncio
import datetime as dt
import hashlib
import hmac
import json
import ssl
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.db import system_session
from app.core.network import is_public_address
from app.core.redis import get_redis
from app.models import (
    ActivityLog,
    Client,
    RunStatus,
    StepStatus,
    Team,
    ToolCall,
    Workflow,
    WorkflowRun,
    WorkflowRunStep,
)
from app.services import outbound, workflow_engine
from tests.conftest import Person
from tests.helpers import Receiver, ScriptedModel, last, read_events, refusal, until, uses

RunJobs = Callable[[], Awaitable[int]]

INPUTS = [
    {"key": "client", "label": "Client", "type": "client"},
    {"key": "size", "label": "Number of people", "type": "number", "required": False},
    {"key": "plan", "label": "Plan", "type": "choice", "options": ["Basic", "Complete"], "required": False},
]


@pytest.fixture
def allow_private(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "webhook_allow_private_hosts", True)


@pytest.fixture
async def receiver(allow_private: None) -> AsyncIterator[Receiver]:
    async with Receiver() as receiver:
        yield receiver


def onboarding(**changes: Any) -> dict[str, Any]:
    return {
        "name": "Client onboarding",
        "description": "Everything for a new client",
        "inputs": INPUTS,
        "steps": [
            {
                "type": "create_task",
                "name": "Plan the kickoff",
                "title": "Kickoff with {{inputs.client.name}}",
                "description": "For {{inputs.size}} people. Started by {{run.started_by}}.",
                "client_input": "client",
                "due_in_days": 3,
                "assignee": "starter",
            },
            {
                "type": "create_task",
                "name": "Order the hardware",
                "title": "Hardware for {{inputs.client}}",
                "client_input": "client",
                "only_if": {"input": "plan", "equals": "complete"},
            },
            {
                "type": "add_note",
                "name": "Write it down",
                "client_input": "client",
                "note": "Onboarding begun, see #{{steps.1.number}}.",
            },
            {
                "type": "notify",
                "name": "Tell the starter",
                "title": "{{inputs.client.name}} is under way",
                "message": "First task: {{steps.1.link}}",
            },
        ],
        **changes,
    }


def hook(url: str, **changes: Any) -> dict[str, Any]:
    first = {
        "type": "create_task",
        "name": "Ticket",
        "title": "Set up {{inputs.client.name}}",
        "client_input": "client",
    }
    call = {
        "type": "webhook",
        "name": "Tell the billing system",
        "url": url,
        "data": {"client": "{{inputs.client.name}}", "ticket": "{{steps.1.number}}"},
    }
    after = {"type": "add_note", "name": "Note", "client_input": "client", "note": "Billing: {{steps.2.status}}"}
    return onboarding(name="Billing setup", steps=[first, call, after], **changes)


async def add(morgan: Person, definition: dict[str, Any]) -> dict[str, Any]:
    response = await morgan.post("/admin/workflows", json=definition)
    assert response.status_code == 201, response.text
    return response.json()


async def change(morgan: Person, workflow: dict[str, Any], **changes: Any) -> dict[str, Any]:
    path = f"/admin/workflows/{workflow['id']}"
    basis = (await morgan.get(path)).json()["basis"]
    response = await morgan.put(path, json={**onboarding(**changes), "basis": basis})
    assert response.status_code == 200, response.text
    return response.json()


async def start(person: Person, workflow: dict[str, Any], **inputs: Any) -> dict[str, Any]:
    response = await person.post(f"/workflows/{workflow['id']}/runs", json={"inputs": inputs})
    assert response.status_code == 201, response.text
    return response.json()


async def read(person: Person, run: dict[str, Any]) -> dict[str, Any]:
    response = await person.get(f"/workflows/runs/{run['id']}")
    assert response.status_code == 200, response.text
    return response.json()


async def time_passes(run: dict[str, Any], **by: float) -> None:
    """The next attempt is due that much earlier."""
    async with system_session("test: time passes") as db:
        await db.execute(
            update(WorkflowRun)
            .where(WorkflowRun.id == UUID(run["id"]))
            .values(next_attempt_at=WorkflowRun.next_attempt_at - dt.timedelta(**by))
        )
        await db.commit()


def states(run: dict[str, Any]) -> list[str]:
    return [step["status"] for step in run["steps"]]


# --- Writing one -------------------------------------------------------------


async def test_only_administrators_write_workflows(dana: Person, priya: Person, morgan: Person) -> None:
    for person in (dana, priya):
        assert (await person.post("/admin/workflows", json=onboarding())).status_code == 403
    saved = await add(morgan, onboarding())
    assert saved["signing_secret"].startswith("whsec_")
    path = f"/admin/workflows/{saved['id']}"
    # Shown once. In the database, it is encrypted.
    assert "whsec_" not in (await morgan.get(path)).text + (await morgan.get("/admin/workflows")).text
    async with system_session("test") as db:
        stored = await db.get_one(Workflow, UUID(saved["id"]))
    assert saved["signing_secret"] not in stored.signing_secret_encrypted
    replaced = (await morgan.post(f"{path}/secret")).json()["signing_secret"]
    assert replaced.startswith("whsec_") and replaced != saved["signing_secret"]

    assert refusal(await morgan.post("/admin/workflows", json=onboarding())) == (409, "name_taken")
    # The version is about what happens, not about how it is described.
    changed = await change(morgan, saved, description="New words")
    assert (changed["version"], changed["description"]) == (1, "New words")
    assert (await change(morgan, saved, steps=onboarding()["steps"][:1]))["version"] == 2
    async with system_session("test") as db:
        actions = await db.scalars(select(ActivityLog.action).where(ActivityLog.kind == "audit"))
        assert sorted(actions) == [
            "workflow.created",
            "workflow.secret_replaced",
            "workflow.updated",
            "workflow.updated",
        ]


async def test_nobody_replaces_a_workflow_that_they_have_not_seen(morgan: Person) -> None:
    """Two administrators have it open, and both save something."""
    saved = await add(morgan, onboarding())
    path = f"/admin/workflows/{saved['id']}"
    mine = {**onboarding(name="Mine"), "basis": saved["basis"]}
    first = await morgan.put(path, json=mine)
    assert (first.status_code, first.json()["name"]) == (200, "Mine")
    # The same once more, because the answer got lost: it is there already.
    assert (await morgan.put(path, json=mine)).json() == first.json()

    theirs = {**mine, "name": "Theirs"}
    assert refusal(await morgan.put(path, json=theirs)) == (409, "overtaken")
    # A new secret is no other definition. Whoever is writing one goes on.
    await morgan.post(f"{path}/secret")
    now = (await morgan.get(path)).json()
    assert (now["name"], now["basis"]) == ("Mine", first.json()["basis"])
    assert (await morgan.put(path, json={**theirs, "basis": now["basis"]})).json()["name"] == "Theirs"
    assert (await morgan.put(path, json=onboarding())).status_code == 422, "without saying what they have seen"


STEP = {"type": "create_task", "name": "One", "title": "Fine"}


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"steps": []}, "at least 1 item"),
        ({"inputs": [INPUTS[0], INPUTS[0]]}, "Two inputs have the same name."),
        ({"inputs": [{"key": "a", "label": "A", "type": "choice", "options": ["One"]}]}, "at least two options"),
        ({"steps": [STEP | {"title": "{{inputs.nothing}}"}]}, "there is no input “nothing”"),
        ({"steps": [STEP | {"title": "{{inputs.client.phone}}"}]}, "“client” has no “phone”"),
        ({"steps": [STEP | {"title": "{{steps.1.number}}"}]}, "only the results of earlier steps"),
        ({"steps": [STEP, STEP | {"title": "{{steps.1.colour}}"}]}, "step 1 has no result “colour”"),
        ({"steps": [STEP, STEP | {"title": "{{steps.removed.number}}"}]}, "this step has been removed"),
        ({"steps": [STEP | {"title": "{{ something }}"}]}, "not known here"),
        ({"steps": [STEP | {"client_input": "size"}]}, "needs a client, and “size” is not one"),
        ({"steps": [STEP | {"only_if": {"input": "x", "equals": "1"}}]}, "which is not an input"),
        ({"steps": [{"type": "notify", "name": "N", "to": "team", "title": "T"}]}, "needs a team to notify"),
        ({"steps": [{"type": "notify", "name": "N", "to": "account_manager", "title": "T"}]}, "needs to know which"),
        ({"steps": [{"type": "explode", "name": "N"}]}, "does not match"),
        ({"steps": [STEP | {"team_id": "00000000-0000-4000-8000-000000000000"}]}, "does not exist anymore"),
    ],
)
async def test_mistakes_are_found_when_it_is_saved(morgan: Person, changes: dict[str, Any], problem: str) -> None:
    response = await morgan.post("/admin/workflows", json=onboarding(**changes))
    assert response.status_code == 422
    assert problem in response.text


@pytest.mark.parametrize(
    "url",
    [
        "http://hooks.example/x",
        "https://user:pw@hooks.example/",
        "ftp://hooks.example",
        "hooks.example",
        "https://localhost/x",
        "https://127.0.0.1/x",
        "https://10.0.0.5:8443/x",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/x",
        "https://[::ffff:10.0.0.5]/x",
        "https://hooks..example/x",
        f"https://{'a' * 64}.example/x",
        "https://😀.example/x",
    ],
)
async def test_addresses_that_cannot_be_used(morgan: Person, url: str) -> None:
    assert (await morgan.post("/admin/workflows", json=hook(url))).status_code == 422


# --- Who can start one -------------------------------------------------------


async def test_who_can_start_what(
    dana: Person, renee: Person, priya: Person, morgan: Person, desk: Team, harbor: Client, bluepeak: Client
) -> None:
    everybody = await add(morgan, onboarding(name="For everybody"))
    of_the_desk = await add(morgan, onboarding(name="For the desk", team_id=str(desk.id)))
    of_managers = await add(morgan, onboarding(name="For managers", min_role="manager"))
    off = await add(morgan, onboarding(name="Switched off", is_active=False))

    async def offered(person: Person) -> list[str]:
        return [workflow["name"] for workflow in (await person.get("/workflows")).json()]

    assert await offered(dana) == ["For everybody", "For the desk"]
    assert await offered(renee) == ["For everybody"]
    assert await offered(priya) == ["For everybody", "For managers", "For the desk"]
    for person, workflow in ((dana, of_managers), (renee, of_the_desk), (dana, off), (morgan, off)):
        response = await person.post(f"/workflows/{workflow['id']}/runs", json={"inputs": {"client": str(harbor.id)}})
        assert response.status_code == 404, (person.user.full_name, workflow["name"])
    # A client of another team cannot be chosen.
    response = await dana.post(f"/workflows/{everybody['id']}/runs", json={"inputs": {"client": str(bluepeak.id)}})
    assert response.status_code == 404
    response = await dana.post(f"/workflows/{everybody['id']}/runs", json={"inputs": {"client": "Bluepeak"}})
    assert (response.status_code, "no client called" in response.text) == (404, True)


@pytest.mark.parametrize(
    ("inputs", "problem"),
    [
        ({}, "still needs: “Client”"),
        ({"client": "  "}, "still needs: “Client”"),
        ({"client": "Harbor", "colour": "red"}, "has no input colour"),
        ({"client": "Harbor", "size": "many"}, "“many” is not a number"),
        ({"client": "Harbor", "size": "nan"}, "this number cannot be used"),
        ({"client": "Harbor", "size": 1e300}, "this number cannot be used"),
        ({"client": "Harbor", "plan": "Gold"}, "choose one of Basic, Complete"),
    ],
)
async def test_what_people_fill_in_is_checked(
    dana: Person, morgan: Person, harbor: Client, inputs: dict[str, Any], problem: str
) -> None:
    workflow = await add(morgan, onboarding())
    response = await dana.post(f"/workflows/{workflow['id']}/runs", json={"inputs": inputs})
    assert response.status_code == 422
    assert problem in response.json()["error"]["message"]


# --- Running -----------------------------------------------------------------


async def test_a_whole_run(dana: Person, morgan: Person, harbor: Client, run_jobs: RunJobs) -> None:
    workflow = await add(morgan, onboarding())
    run = await start(dana, workflow, client="harbor", size="12", plan="basic")
    assert (run["status"], states(run)) == ("queued", ["pending"] * 4)
    assert run["inputs"]["plan"]["value"] == "Basic"
    # The client has a place of its own, so this is what tells two runs for the same client apart.
    [listed] = (await dana.get("/workflows/runs")).json()["items"]
    assert (listed["client"]["name"], listed["about"]) == ("Harbor Dental Group", "Number of people: 12")
    assert list((await read(dana, run))["inputs"]) == [field["key"] for field in INPUTS], "in the order of the form"
    await run_jobs()

    done = await read(dana, run)
    assert (done["status"], states(done)) == ("succeeded", ["succeeded", "skipped", "succeeded", "succeeded"])
    [task] = (await dana.get("/tasks")).json()["items"]
    assert (task["title"], task["assignee"]["full_name"], task["created_via"]) == (
        "Kickoff with Harbor Dental Group",
        "Dana Whitfield",
        "workflow",
    )
    detail = (await dana.get(f"/tasks/by-number/{task['number']}")).json()
    assert detail["description"] == "For 12 people. Started by Dana Whitfield."
    assert done["steps"][0]["link"] == f"/tasks/{task['number']}"

    log = [entry["summary"] for entry in (await dana.get("/activity")).json()["items"]]
    assert any(f"see #{task['number']}." in summary for summary in log), log
    assert log[0] == "The workflow “Client onboarding” is finished"
    messages = {row["title"]: row for row in (await dana.get("/notifications")).json()["items"]}
    told = messages["Harbor Dental Group is under way"]
    assert told["body"] == f"First task: http://ops.example/tasks/{task['number']}"
    assert "“Client onboarding” is finished" in messages
    listed = (await morgan.get("/admin/workflows")).json()[0]
    assert (listed["runs_last_30_days"], listed["failed_last_30_days"]) == (1, 0)


async def test_who_sees_a_run(
    dana: Person, renee: Person, priya: Person, morgan: Person, harbor: Client, run_jobs: RunJobs
) -> None:
    run = await start(dana, await add(morgan, onboarding()), client="Harbor")
    path = f"/workflows/runs/{run['id']}"
    assert (await read(priya, run))["can_cancel"] is False
    assert (await renee.get(path)).status_code == 404
    assert (await renee.get("/workflows/runs")).json()["total"] == 0
    assert (await priya.post(f"{path}/cancel")).status_code == 403
    assert (await renee.post(f"{path}/cancel")).status_code == 404
    cancelled = (await morgan.post(f"{path}/cancel")).json()
    assert (cancelled["status"], states(cancelled)) == ("cancelled", ["skipped"] * 4)
    await run_jobs()
    assert (await dana.get("/tasks")).json()["total"] == 0
    assert refusal(await dana.post(f"{path}/cancel")) == (409, "finished")
    assert refusal(await dana.post(f"{path}/retry")) == (409, "not_failed")


async def test_who_sees_the_runs_of_a_workflow_that_is_not_for_everybody(
    dana: Person, priya: Person, renee: Person, morgan: Person, harbor: Client
) -> None:
    """What was filled in can be as private as the workflow itself."""
    inputs = [*INPUTS, {"key": "reason", "label": "Reason", "type": "text"}]
    workflow = await add(morgan, onboarding(name="Termination for cause", min_role="manager", inputs=inputs))
    by_priya = await start(priya, workflow, client="Harbor", reason="Has not paid for a year")
    by_morgan = await start(morgan, workflow, client="Harbor", reason="Has not paid for a year")
    for run in (by_priya, by_morgan):
        assert (await dana.get(f"/workflows/runs/{run['id']}")).status_code == 404
        assert (await read(priya, run))["inputs"]["reason"]["value"] == "Has not paid for a year"
    assert (await dana.get("/workflows/runs")).json()["total"] == 0
    assert (await renee.get("/workflows/runs")).json()["total"] == 0
    assert (await priya.get("/workflows/runs")).json()["total"] == 2
    assert "Termination" not in (await dana.get("/activity")).text
    assert "Termination" in (await priya.get("/activity")).text

    # Somebody who was a manager when they started it still sees what became of it.
    assert (await morgan.patch(f"/admin/people/{priya.id}", json={"role": "support"})).status_code == 200
    assert [row["id"] for row in (await priya.get("/workflows/runs")).json()["items"]] == [by_priya["id"]]


async def test_trying_again_needs_the_right_to_start_it(dana: Person, morgan: Person, harbor: Client) -> None:
    workflow = await add(morgan, onboarding())
    run = await start(dana, workflow, client="Harbor")
    async with system_session("test: it failed") as db:
        await db.execute(update(WorkflowRun).values(status=RunStatus.FAILED))
        await db.execute(update(WorkflowRunStep).values(status=StepStatus.FAILED))
        await db.commit()
    assert (await read(dana, run))["can_retry"] is True
    for difference in ({"min_role": "manager"}, {"is_active": False}):
        await change(morgan, workflow, **difference)
        assert (await read(dana, run))["can_retry"] is False
        assert refusal(await dana.post(f"/workflows/runs/{run['id']}/retry")) == (409, "not_available")
    await change(morgan, workflow)
    assert (await dana.post(f"/workflows/runs/{run['id']}/retry")).status_code == 200


async def test_today_is_the_day_of_whoever_starts_it(dana: Person, morgan: Person, run_jobs: RunJobs) -> None:
    """At any hour, one of these two places has another date than the server."""
    zone = "Pacific/Kiritimati" if dt.datetime.now(dt.UTC).hour >= 10 else "Pacific/Pago_Pago"
    assert (await dana.patch("/auth/me", json={"timezone": zone})).status_code == 200
    step = {"type": "create_task", "name": "Count", "title": "Stock on {{run.date}}", "due_in_days": 0}
    today = dt.datetime.now(ZoneInfo(zone)).date().isoformat()
    await start(dana, await add(morgan, onboarding(inputs=[], steps=[step])))
    await run_jobs()
    [task] = (await dana.get("/tasks")).json()["items"]
    assert (task["title"], task["due_on"]) == (f"Stock on {today}", today)


async def test_tasks_for_another_team(
    dana: Person, renee: Person, morgan: Person, field_team: Team, harbor: Client, run_jobs: RunJobs
) -> None:
    """Whoever wrote the workflow decided that, so the starter need not belong to that team."""
    step = {"type": "create_task", "name": "Site visit", "title": "Visit", "team_id": str(field_team.id)}
    tell = {"type": "notify", "name": "Tell them", "to": "team", "team_id": str(field_team.id), "title": "New visit"}
    run = await start(dana, await add(morgan, onboarding(inputs=[], steps=[step, tell])))
    await run_jobs()
    assert (await read(dana, run))["status"] == "succeeded"
    [task] = (await renee.get("/tasks")).json()["items"]
    assert (task["title"], task["team"]["name"]) == ("Visit", "Field Services")
    assert [row["title"] for row in (await renee.get("/notifications")).json()["items"]] == ["New visit"]


async def test_the_rights_of_the_starter_count_until_the_end(
    dana: Person, morgan: Person, harbor: Client, run_jobs: RunJobs
) -> None:
    run = await start(dana, await add(morgan, onboarding()), client="Harbor")
    await morgan.patch(f"/admin/people/{dana.id}", json={"is_active": False})
    await run_jobs()
    failed = await read(morgan, run)
    assert (failed["status"], states(failed)) == ("failed", ["failed", "pending", "pending", "pending"])
    assert failed["error"] == "Plan the kickoff: The person who started this workflow no longer has an account."
    assert (await morgan.get("/tasks")).json()["total"] == 0


async def test_somebody_who_changed_teams_in_the_meantime(
    dana: Person, morgan: Person, field_team: Team, harbor: Client, run_jobs: RunJobs
) -> None:
    run = await start(dana, await add(morgan, onboarding()), client="Harbor")
    await morgan.patch(f"/admin/people/{dana.id}", json={"team_ids": [str(field_team.id)]})
    await run_jobs()
    failed = await read(dana, run)
    assert failed["status"] == "failed"
    assert (await morgan.get("/tasks")).json()["total"] == 0


async def test_a_workflow_that_is_running_cannot_be_deleted(
    dana: Person, morgan: Person, harbor: Client, run_jobs: RunJobs
) -> None:
    workflow = await add(morgan, onboarding())
    await start(dana, workflow, client="Harbor")
    path = f"/admin/workflows/{workflow['id']}"
    assert refusal(await morgan.delete(path)) == (409, "running")
    await run_jobs()
    assert (await morgan.delete(path)).status_code == 204
    assert (await dana.get("/workflows/runs")).json()["total"] == 0
    assert (await dana.get("/tasks")).json()["total"] == 1, "what it has done stays"


async def test_a_run_keeps_the_steps_it_began_with(
    dana: Person, morgan: Person, harbor: Client, run_jobs: RunJobs
) -> None:
    workflow = await add(morgan, onboarding())
    run = await start(dana, workflow, client="Harbor")
    await change(morgan, workflow, steps=[STEP | {"title": "Something else"}])
    await run_jobs()
    assert len((await read(dana, run))["steps"]) == 4
    assert (await dana.get("/tasks")).json()["items"][0]["title"] == "Kickoff with Harbor Dental Group"


# --- Started by the assistant ------------------------------------------------


async def test_the_assistant_starts_a_workflow(
    dana: Person, morgan: Person, harbor: Client, model: ScriptedModel, run_jobs: RunJobs
) -> None:
    await add(morgan, onboarding())
    call = ("trigger_internal_workflow", {"workflow": "onboarding", "inputs": {"client": "Harbor", "size": 5}})
    model.will(uses(("list_internal_workflows", {})), uses(call), "It is on its way.")
    events = read_events(await dana.post("/chat", json={"message": "Start the onboarding of Harbor"}))
    parts = last(events, "message.completed")["message"]["parts"]
    question = next(part["call"] for part in parts if part["type"] == "tool")
    assert question["label"] == "Start the workflow “Client onboarding” for Harbor Dental Group"
    facts = {fact["label"]: fact["value"] for fact in question["preview"]}
    assert facts == {
        "Client": "Harbor Dental Group",
        "Number of people": "5",
        "What will happen": "1. Plan the kickoff\n2. Order the hardware\n3. Write it down\n4. Tell the starter",
    }
    events = read_events(await dana.post(f"/chat/actions/{question['id']}/decision", json={"approved": True}))
    link = last(events, "tool.finished")["call"]["links"][0]["href"]
    run = (await dana.get("/workflows/runs")).json()["items"][0]
    assert link == f"/workflows/runs/{run['id']}"
    assert run["via"] == "chat"
    await run_jobs()
    done = await read(dana, run)
    assert (done["status"], done["conversation_id"]) == ("succeeded", events[0][1]["conversation"]["id"])


async def test_a_workflow_that_was_edited_while_the_question_was_open(
    dana: Person, morgan: Person, harbor: Client, model: ScriptedModel
) -> None:
    """The person agreed to four steps, and not to whatever it is now."""
    workflow = await add(morgan, onboarding())
    call = ("trigger_internal_workflow", {"workflow": "Client onboarding", "inputs": {"client": "Harbor"}})
    model.will(uses(call), "It has changed.")
    events = read_events(await dana.post("/chat", json={"message": "Start the onboarding of Harbor"}))
    parts = last(events, "message.completed")["message"]["parts"]
    question = next(part["call"] for part in parts if part["type"] == "tool")
    await change(morgan, workflow, steps=[*onboarding()["steps"], STEP | {"name": "Delete everything"}])
    events = read_events(await dana.post(f"/chat/actions/{question['id']}/decision", json={"approved": True}))
    assert last(events, "tool.finished")["call"]["status"] == "failed"
    assert (await dana.get("/workflows/runs")).json()["total"] == 0


async def test_an_ok_is_for_this_version_of_the_workflow(
    dana: Person, morgan: Person, harbor: Client, model: ScriptedModel
) -> None:
    """The names of the steps are the same, but what is sent is not."""
    workflow = await add(morgan, hook("https://billing.example/hook"))
    call = ("trigger_internal_workflow", {"workflow": "Billing setup", "inputs": {"client": "Harbor"}})
    model.will(uses(call), "It has changed.")
    events = read_events(await dana.post("/chat", json={"message": "Set up billing for Harbor"}))
    parts = last(events, "message.completed")["message"]["parts"]
    question = next(part["call"] for part in parts if part["type"] == "tool")
    changed = hook("https://billing.example/hook")
    changed["steps"][1]["data"]["everything"] = "{{steps.1.link}}"
    await change(morgan, workflow, **changed)
    events = read_events(await dana.post(f"/chat/actions/{question['id']}/decision", json={"approved": True}))
    assert last(events, "tool.finished")["call"]["summary"] == "Changed since you were asked"
    assert (await dana.get("/workflows/runs")).json()["total"] == 0


async def test_data_only_leaves_the_company_with_an_ok(
    dana: Person, morgan: Person, harbor: Client, model: ScriptedModel
) -> None:
    await add(morgan, hook("https://billing.example/hook"))
    await morgan.put("/admin/tools/trigger_internal_workflow/roles/support", json={"permission": "auto"})
    model.will(uses(("trigger_internal_workflow", {"workflow": "Billing setup", "inputs": {"client": "Harbor"}})))
    events = read_events(await dana.post("/chat", json={"message": "Set up billing for Harbor"}))
    assert events[-1] == ("run.finished", {"status": "awaiting_approval"})
    async with system_session("test") as db:
        call = (await db.scalars(select(ToolCall))).one()
    # And whoever gives it knows where the data goes.
    assert call.approval_reason == "This workflow sends data to another system: billing.example."
    steps = {fact["label"]: fact["value"] for fact in call.preview}["What will happen"]
    assert steps == "1. Ticket\n2. Tell the billing system (sends data to billing.example)\n3. Note"


# --- Other systems -----------------------------------------------------------


async def test_a_signed_call_reaches_the_other_system(
    dana: Person, morgan: Person, harbor: Client, receiver: Receiver, run_jobs: RunJobs
) -> None:
    async with system_session("test data") as db:
        await db.execute(update(Client).values(name="Zahnärzte “Größe”", aliases=["Harbor"]))
        await db.commit()
    workflow = await add(morgan, hook(receiver.url + "?key=1"))
    run = await start(dana, workflow, client="Harbor")
    assert receiver.requests == [], "nobody waits for another system in a request"
    await run_jobs()
    done = await read(dana, run)
    assert done["status"] == "succeeded"
    assert done["steps"][1]["summary"] == "127.0.0.1 accepted it (200)"

    [(headers, body)] = receiver.requests
    payload = json.loads(body)
    number = (await dana.get("/tasks")).json()["items"][0]["number"]
    assert payload == {
        "id": headers["x-ops-delivery"],
        "workflow": "Billing setup",
        "run_id": run["id"],
        "step": "Tell the billing system",
        "started_by": "Dana Whitfield",
        "data": {"client": "Zahnärzte “Größe”", "ticket": str(number)},
    }
    parts = dict(part.split("=", 1) for part in headers["x-ops-signature"].split(","))
    signed = f"{parts['t']}.".encode() + body
    assert parts["v1"] == hmac.new(workflow["signing_secret"].encode(), signed, hashlib.sha256).hexdigest()
    assert abs(int(parts["t"]) - dt.datetime.now(dt.UTC).timestamp()) < 60
    log = (await dana.get("/activity", params={"limit": 50})).json()["items"]
    assert any("Billing: 200" in entry["summary"] for entry in log)


async def test_another_system_that_is_down(
    dana: Person, morgan: Person, harbor: Client, receiver: Receiver, run_jobs: RunJobs
) -> None:
    receiver.status = 503
    run = await start(dana, await add(morgan, hook(receiver.url)), client="Harbor")
    waits = []
    for attempt in range(1, 5):
        await workflow_engine.run(UUID(run["id"]))
        # Too early, or a second worker: nothing happens.
        await workflow_engine.run(UUID(run["id"]))
        assert len(receiver.requests) == attempt
        current = await read(dana, run)
        assert current["steps"][1]["attempts"] == attempt
        if attempt < 4:
            assert (current["status"], current["steps"][1]["status"]) == ("running", "pending")
            assert current["steps"][1]["error"].endswith("answered with status 503. Trying again soon.")
            async with system_session("test") as db:
                due = await db.scalar(select(WorkflowRun.next_attempt_at))
            assert due is not None
            waits.append(round((due - dt.datetime.now(dt.UTC)).total_seconds()))
            await time_passes(run, minutes=5)
    assert waits == [5, 30, 120]
    assert (current["status"], current["error"]) == (
        "failed",
        "Tell the billing system: 127.0.0.1 answered with status 503.",
    )
    ids = {headers["x-ops-delivery"] for headers, _ in receiver.requests}
    assert len(ids) == 1, "the receiver can tell that it is the same call"
    messages = [row["title"] for row in (await dana.get("/notifications")).json()["items"]]
    assert messages[0] == "“Billing setup” stopped"

    # The other system is back. What was done before is not done again.
    receiver.status = 200
    await get_redis().flushdb()  # the jobs for the attempts above, which would be due in some minutes
    again = (await dana.post(f"/workflows/runs/{run['id']}/retry")).json()
    assert (again["status"], states(again)) == ("queued", ["succeeded", "pending", "pending"])
    await run_jobs()
    assert (await read(dana, run))["status"] == "succeeded"
    assert (await dana.get("/tasks")).json()["total"] == 1


@pytest.mark.parametrize("status", [302, 400, 404, 410])
async def test_answers_that_would_be_the_same_again(
    dana: Person, morgan: Person, harbor: Client, receiver: Receiver, run_jobs: RunJobs, status: int
) -> None:
    receiver.status = status
    receiver.extra_headers = f"Location: http://127.0.0.1:{receiver.port}/internal\r\n"
    run = await start(dana, await add(morgan, hook(receiver.url)), client="Harbor")
    await run_jobs()
    failed = await read(dana, run)
    assert (failed["status"], failed["steps"][1]["attempts"]) == ("failed", 1)
    assert len(receiver.requests) == 1, "redirects are not followed"


async def test_another_system_that_does_not_answer(
    dana: Person, morgan: Person, harbor: Client, receiver: Receiver, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "webhook_timeout_seconds", 0.1)
    monkeypatch.setattr(get_settings(), "workflow_step_attempts", 1)
    receiver.may_answer.clear()
    run = await start(dana, await add(morgan, hook(receiver.url)), client="Harbor")
    await workflow_engine.run(UUID(run["id"]))
    assert (await read(dana, run))["error"] == "Tell the billing system: 127.0.0.1 did not answer in time."


async def test_another_system_that_keeps_us_waiting(monkeypatch: pytest.MonkeyPatch, allow_private: None) -> None:
    """A little of the answer now and then, so that no single wait is too long."""
    monkeypatch.setattr(get_settings(), "webhook_timeout_seconds", 0.4)

    async def drip(_: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        with suppress(ConnectionError):
            writer.write(b"HTTP/1.1 200 OK\r\n")
            while True:
                writer.write(b"X-Wait: a moment\r\n")
                await writer.drain()
                await asyncio.sleep(0.05)

    async with await asyncio.start_server(drip, "127.0.0.1", 0) as server:
        port = server.sockets[0].getsockname()[1]
        began = time.monotonic()
        with pytest.raises(TimeoutError):
            await outbound.post(f"http://127.0.0.1:{port}/", b"{}", {})
        assert time.monotonic() - began < 2


async def test_cancelled_while_the_other_system_was_being_called(
    dana: Person, morgan: Person, harbor: Client, receiver: Receiver
) -> None:
    receiver.may_answer.clear()
    run = await start(dana, await add(morgan, hook(receiver.url)), client="Harbor")
    working = asyncio.create_task(workflow_engine.run(UUID(run["id"])))

    async def called() -> bool:
        return bool(receiver.requests)

    await until(called)
    assert (await dana.post(f"/workflows/runs/{run['id']}/cancel")).status_code == 200
    receiver.may_answer.set()
    await working
    final = await read(dana, run)
    assert (final["status"], states(final)) == ("cancelled", ["succeeded", "skipped", "skipped"])


async def test_a_worker_that_is_stopped_hands_over(
    dana: Person, morgan: Person, harbor: Client, receiver: Receiver, run_jobs: RunJobs
) -> None:
    receiver.may_answer.clear()
    run = await start(dana, await add(morgan, hook(receiver.url)), client="Harbor")
    working = asyncio.create_task(workflow_engine.run(UUID(run["id"])))

    async def called() -> bool:
        return bool(receiver.requests)

    await until(called)
    working.cancel()
    with pytest.raises(asyncio.CancelledError):
        await working
    receiver.may_answer.set()
    # At once, without waiting for the claim to run out.
    await workflow_engine.run(UUID(run["id"]))
    assert (await read(dana, run))["status"] == "succeeded"
    assert (await dana.get("/tasks")).json()["total"] == 1
    assert len({headers["x-ops-delivery"] for headers, _ in receiver.requests}) == 1


async def test_a_job_that_got_lost(dana: Person, morgan: Person, harbor: Client, run_jobs: RunJobs) -> None:
    run = await start(dana, await add(morgan, onboarding()), client="Harbor")
    await get_redis().flushdb()
    await workflow_engine.queue_lost_runs()
    assert await run_jobs() == 0, "it is not overdue yet"
    await time_passes(run, minutes=1)
    await workflow_engine.queue_lost_runs()
    await workflow_engine.queue_lost_runs()
    assert await run_jobs() == 1, "found twice, but queued once"
    assert (await read(dana, run))["status"] == "succeeded"
    assert (await dana.get("/tasks")).json()["total"] == 1


async def test_two_workers_share_no_run(dana: Person, morgan: Person, harbor: Client) -> None:
    run = await start(dana, await add(morgan, onboarding()), client="Harbor")
    await asyncio.gather(*(workflow_engine.run(UUID(run["id"])) for _ in range(5)))
    assert (await read(dana, run))["status"] == "succeeded"
    assert (await dana.get("/tasks")).json()["total"] == 1


async def test_something_nobody_thought_of(
    dana: Person, morgan: Person, harbor: Client, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def broken(*_: Any, **__: Any) -> int:
        raise ValueError("token=hunter2")

    monkeypatch.setattr(outbound, "post", broken)
    run = await start(dana, await add(morgan, hook("https://billing.example/")), client="Harbor")
    await workflow_engine.run(UUID(run["id"]))
    current = await read(dana, run)
    assert current["steps"][1]["error"] == "Something unexpected went wrong. Trying again soon."
    assert "workflow step failed" in caplog.text


async def test_a_secret_from_another_key_is_explained(dana: Person, morgan: Person, harbor: Client) -> None:
    run = await start(dana, await add(morgan, hook("https://billing.example/")), client="Harbor")
    foreign = Fernet(Fernet.generate_key()).encrypt(b"whsec_x").decode()
    async with system_session("test: SECRET_KEY has changed") as db:
        await db.execute(update(Workflow).values(signing_secret_encrypted=foreign))
        await db.commit()
    await workflow_engine.run(UUID(run["id"]))
    assert "Create a new one." in (await read(dana, run))["error"]


async def test_private_addresses_are_blocked_when_something_is_sent(
    dana: Person, morgan: Person, harbor: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The name looks harmless when it is saved. What counts is where it points to in the end."""

    async def resolve(host: str, port: int) -> list[str]:
        return ["93.184.215.14", "127.0.0.1"]

    monkeypatch.setattr(outbound, "_resolve", resolve)
    async with Receiver() as inside:
        workflow = await add(morgan, hook(f"https://billing.example:{inside.port}/"))
        run = await start(dana, workflow, client="Harbor")
        await workflow_engine.run(UUID(run["id"]))
        assert inside.requests == []
    assert (await read(dana, run))["error"].endswith("The address points into a private network.")


async def test_names_in_other_alphabets(monkeypatch: pytest.MonkeyPatch, receiver: Receiver) -> None:
    asked = []

    async def resolve(host: str, port: int) -> list[str]:
        asked.append(host)
        return ["127.0.0.1"]

    monkeypatch.setattr(outbound, "_resolve", resolve)
    assert await outbound.post(f"http://Bücher.example:{receiver.port}/ü?q=ü", b"{}", {}) == 200
    assert asked == ["xn--bcher-kva.example"]
    assert receiver.requests[0][0]["host"] == f"xn--bcher-kva.example:{receiver.port}"


async def test_the_certificate_is_checked_for_the_real_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, allow_private: None
) -> None:
    """The connection goes to an address that was checked before, and TLS still has to prove the name."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "hooks.example")])
    now = dt.datetime.now(dt.UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("hooks.example")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    pem = tmp_path / "server.pem"
    pem.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        + certificate.public_bytes(serialization.Encoding.PEM)
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem)

    async def resolve(host: str, _port: int) -> list[str]:
        return ["127.0.0.1"]

    monkeypatch.setattr(outbound, "_resolve", resolve)
    trust = ssl.create_default_context(cadata=certificate.public_bytes(serialization.Encoding.PEM).decode())
    async with Receiver(context) as receiver:
        assert await outbound.post(f"https://hooks.example:{receiver.port}/a", b"{}", {}, verify=trust) == 200
        with pytest.raises(Exception, match=r"certificate|CERTIFICATE"):
            await outbound.post(f"https://other.example:{receiver.port}/a", b"{}", {}, verify=trust)
        assert [headers["host"] for headers, _ in receiver.requests] == [f"hooks.example:{receiver.port}"]


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("93.184.215.14", True),
        ("2606:2800:21f:cb07:6820:80da:af6b:8b2c", True),
        ("127.0.0.1", False),
        ("10.0.0.5", False),
        ("172.16.0.1", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),
        ("224.0.0.1", False),
        ("::1", False),
        ("fd00::1", False),
        ("fe80::1", False),
        ("::ffff:127.0.0.1", False),
        # Older ways of writing an IPv4 address, and of having a private network.
        ("::127.0.0.1", False),
        ("::ffff:0:127.0.0.1", False),
        ("fec0::1", False),
        ("2606:4700:4700::1111", True),
        ("64:ff9b::5db8:d70e", True),
        ("::ffff:93.184.215.14", True),
        ("64:ff9b::7f00:1", False),
        ("2002:7f00:1::", False),
    ],
)
def test_which_addresses_belong_to_the_internet(address: str, public: bool) -> None:
    assert is_public_address(address) is public
