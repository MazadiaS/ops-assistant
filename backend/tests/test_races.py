"""Two people, or two tabs, busy with the same thing at the same moment."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from app.core.actor import Role
from app.core.config import get_settings
from app.models import Client, Team
from tests.conftest import Make, Person
from tests.helpers import ScriptedModel, last, read_events, refusal, says

ROUNDS = 10
Create = Callable[[Person, Any], Awaitable[str]]


async def add_task(person: Person, client: Client) -> str:
    answer = await person.post("/tasks", json={"title": "Short life", "client_id": str(client.id)})
    assert answer.status_code == 201, answer.text
    return f"/tasks/{answer.json()['id']}"


async def add_contact(person: Person, client: Client) -> str:
    answer = await person.post(f"/clients/{client.id}/contacts", json={"name": "Ana Ruiz"})
    assert answer.status_code == 201, answer.text
    return f"/clients/{client.id}/contacts/{answer.json()['contacts'][-1]['id']}"


async def add_document(person: Person, _: Client) -> str:
    file = ("notes.txt", b"Backups run every night.", "text/plain")
    answer = await person.post("/knowledge", files={"file": file})
    assert answer.status_code == 202, answer.text
    return f"/knowledge/{answer.json()['id']}"


async def add_workflow(person: Person, _: Client) -> str:
    step = {"type": "notify", "name": "Tell them", "title": "Done", "message": "All is done."}
    body = {"name": "Short life", "description": "Nothing much happens.", "steps": [step]}
    answer = await person.post("/admin/workflows", json=body)
    assert answer.status_code == 201, answer.text
    return f"/admin/workflows/{answer.json()['id']}"


async def add_conversation(person: Person, _: Client) -> str:
    events = read_events(await person.post("/chat", json={"message": "Hello"}))
    return f"/chat/conversations/{events[0][1]['conversation']['id']}"


USES: dict[Create, list[tuple[str, str, Any]]] = {
    add_contact: [("PUT", "", {"name": "Ana Ruiz-Lopez"})],
    add_document: [("GET", "", None), ("PATCH", "", {"title": "New title"}), ("POST", "/reprocess", None)],
    add_workflow: [("GET", "", None)],
    add_conversation: [("GET", "", None), ("PATCH", "", {"title": "Greeting"}), ("POST", "/retry", None)],
}


@pytest.fixture(autouse=True)
def short_answers(monkeypatch: pytest.MonkeyPatch, model: ScriptedModel) -> None:
    monkeypatch.setattr(get_settings(), "messages_per_minute", 1_000)
    model.will(*["Hello!"] * 100)


@pytest.mark.parametrize("create", USES, ids=lambda create: create.__name__)
async def test_something_is_deleted_while_others_use_it(morgan: Person, harbor: Client, create: Create) -> None:
    everything = [*USES[create], ("DELETE", "", None), ("DELETE", "", None), *USES[create]]
    for _ in range(ROUNDS):
        url = await create(morgan, harbor)
        answers = await asyncio.gather(
            *(morgan.request(verb, url + path, json=body) for verb, path, body in everything)
        )
        for (verb, path, _body), answer in zip(everything, answers, strict=True):
            assert answer.status_code < 500 and answer.status_code != 422, f"{verb} {path}: {answer.text}"
        deletions = [answer.status_code for answer in answers if answer.request.method == "DELETE"]
        assert sorted(deletions) in ([204, 404], [200, 404])
    log = (await morgan.get("/admin/audit", params={"limit": 100})).json()["items"]
    assert len([entry for entry in log if re.search("deleted|removed", entry["summary"], re.IGNORECASE)]) == ROUNDS


async def test_a_task_goes_to_another_team_while_people_work_on_it(
    dana: Person, priya: Person, morgan: Person, desk: Team, field_team: Team, harbor: Client
) -> None:
    for number in range(ROUNDS):
        task = await add_task(dana, harbor)
        answers = await asyncio.gather(
            dana.patch(task, json={"title": f"Title {number}"}),
            priya.post(f"{task}/comments", json={"body": "On it"}),
            morgan.patch(task, json={"team_id": str(field_team.id), "client_id": None}),
            dana.patch(task, json={"priority": "high"}),
            priya.patch(task, json={"assignee_id": str(dana.id)}),
        )
        assert [answer.text for answer in answers if answer.status_code >= 500] == []
        assert answers[2].status_code in (200, 422), answers[2].text


async def test_somebody_works_while_an_administrator_changes_their_rights(
    morgan: Person, make_person: Make, desk: Team, field_team: Team, harbor: Client
) -> None:
    colleague = await make_person("Carla Mendes", Role.MANAGER, desk)
    task = await add_task(morgan, harbor)
    for number in range(ROUNDS):
        team, role = ((desk, "manager"), (field_team, "support"))[number % 2]
        answers = await asyncio.gather(
            colleague.patch(task, json={"title": f"Title {number}"}),
            colleague.post(f"{task}/comments", json={"body": "On it"}),
            morgan.patch(f"/admin/people/{colleague.id}", json={"team_ids": [str(team.id)], "role": role}),
            morgan.patch(task, json={"assignee_id": str(colleague.id)}),
            colleague.get("/tasks"),
        )
        assert [answer.text for answer in answers if answer.status_code >= 500] == []
        assert answers[2].status_code == 200


async def test_tickets_get_different_numbers(dana: Person, renee: Person) -> None:
    people = [dana, renee] * 10
    answers = await asyncio.gather(*(person.post("/tasks", json={"title": "Printer"}) for person in people))
    numbers = [answer.json()["number"] for answer in answers]
    assert len(set(numbers)) == 20


async def test_a_conversation_is_deleted_while_the_assistant_answers(dana: Person, model: ScriptedModel) -> None:
    conversation = await add_conversation(dana, None)

    async def too_late() -> Any:
        assert (await dana.delete(conversation)).status_code == 204
        return says("Here is what I found.")

    model.will(too_late)
    body = {"message": "What is overdue?", "conversation_id": conversation.rsplit("/", 1)[1]}
    events = read_events(await dana.post("/chat", json=body))
    assert last(events, "error")["message"] == "This conversation has been deleted."
    assert refusal(await dana.get(conversation)) == (404, "not_found")
