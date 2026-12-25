import asyncio
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.actor import Role
from app.core.db import system_session
from app.models import Client, Task, Team
from app.services import task_service
from tests.conftest import Make, Person
from tests.helpers import refusal


async def create(person: Person, title: str = "Printer is offline", **values: Any) -> dict[str, Any]:
    response = await person.post("/tasks", json={"title": title, **values})
    assert response.status_code == 201, response.text
    return response.json()


async def titles(person: Person, **params: Any) -> list[str]:
    response = await person.get("/tasks", params=params)
    assert response.status_code == 200, response.text
    return [task["title"] for task in response.json()["items"]]


async def bell(person: Person) -> list[str]:
    return [item["title"] for item in (await person.get("/notifications")).json()["items"]]


# --- Creating ----------------------------------------------------------------


async def test_a_task_from_beginning_to_end(dana: Person, priya: Person, harbor: Client) -> None:
    task = await create(dana, client_id=str(harbor.id), assignee_id=str(priya.id), priority="high")
    number = task["number"]
    assert (task["team"]["name"], task["client"]["name"], task["status"]) == (
        "Service Desk",
        "Harbor Dental Group",
        "open",
    )
    assert (task["created_via"], task["created_by"]["full_name"]) == ("app", "Dana Whitfield")
    assert await bell(priya) == [f"Dana Whitfield gave you #{number}"]

    path = f"/tasks/{task['id']}"
    commented = (await priya.post(f"{path}/comments", json={"body": "On my way"})).json()
    assert [comment["body"] for comment in commented["comments"]] == ["On my way"]
    done = (await priya.patch(path, json={"status": "done"})).json()
    assert done["closed_at"] is not None
    assert await bell(dana) == [f"#{number} is done", f"Priya Raman commented on #{number}"]
    reopened = (await dana.patch(path, json={"status": "in_progress"})).json()
    assert reopened["closed_at"] is None
    assert (await dana.get(f"/tasks/by-number/{number}")).json()["status"] == "in_progress"

    log = (await dana.get("/activity", params={"entity_type": "task", "entity_id": task["id"]})).json()
    assert [row["summary"] for row in reversed(log["items"])] == [
        f"Created task #{number} for Harbor Dental Group: Printer is offline",
        f"Commented on task #{number}: On my way",
        f"Closed task #{number} as done: Printer is offline",
        f"Changed task #{number}: status in progress",
    ]


async def test_which_team_a_new_task_belongs_to(
    make_person: Make, desk: Team, field_team: Team, bluepeak: Client
) -> None:
    both = await make_person("Both Teams", Role.SUPPORT, desk, field_team)
    nobody = await make_person("No Team")
    assert (await create(both, client_id=str(bluepeak.id)))["team"]["name"] == "Field Services"
    assert (await create(both, team_id=str(desk.id)))["team"]["name"] == "Service Desk"
    unclear = await both.post("/tasks", json={"title": "For whom?"})
    assert refusal(unclear) == (422, "team_needed")
    assert "Field Services, Service Desk" in unclear.json()["error"]["message"]
    assert refusal(await nobody.post("/tasks", json={"title": "For whom?"})) == (422, "no_team")


async def test_the_first_administrator_learns_that_a_team_comes_first(morgan: Person) -> None:
    refused = await morgan.post("/tasks", json={"title": "Order a new switch"})
    assert refusal(refused) == (422, "no_team")
    assert "Administration → People" in refused.json()["error"]["message"]


async def test_a_task_cannot_reach_into_another_team(
    dana: Person, field_team: Team, bluepeak: Client, make_person: Make
) -> None:
    gone = await make_person("Gone Person", is_active=False)
    for values, code in (
        ({"team_id": str(field_team.id)}, "other_team"),
        ({"client_id": str(bluepeak.id)}, "invalid_input"),
        ({"assignee_id": str(uuid4())}, "invalid_input"),
        ({"assignee_id": str(gone.id)}, "invalid_input"),
        ({"title": "x"}, "invalid_input"),
        ({"number": 1}, "invalid_input"),
    ):
        response = await dana.post("/tasks", json={"title": "Something", **values})
        assert refusal(response) == (422, code), values
    assert await titles(dana) == []


# --- Who sees and changes what -----------------------------------------------


async def test_other_teams_do_not_even_learn_that_it_exists(dana: Person, renee: Person, morgan: Person) -> None:
    task = await create(dana)
    path = f"/tasks/{task['id']}"
    for response in (
        await renee.get(f"/tasks/by-number/{task['number']}"),
        await renee.patch(path, json={"status": "done"}),
        await renee.post(f"{path}/comments", json={"body": "Hello"}),
        await renee.get("/tasks/by-number/999999"),
    ):
        assert response.status_code == 404
    assert await titles(renee) == []
    log = (await renee.get("/activity", params={"entity_type": "task", "entity_id": task["id"]})).json()
    assert log["total"] == 0
    assert await titles(morgan) == ["Printer is offline"]


async def test_somebody_from_another_team_helps_out(dana: Person, renee: Person, harbor: Client) -> None:
    task = await create(dana, client_id=str(harbor.id), assignee_id=str(renee.id))
    seen = (await renee.get(f"/tasks/by-number/{task['number']}")).json()
    assert seen["client"]["name"] == "Harbor Dental Group", "whoever does the work has to know for whom"
    assert (await renee.get(f"/clients/{harbor.id}")).status_code == 404, "but not everything about them"

    assert (await renee.get("/tasks")).json()["items"][0]["client"]["name"] == "Harbor Dental Group"

    # Handing it over takes it out of their own sight. That is allowed, and the answer still shows the result.
    handed_over = await renee.patch(f"/tasks/{task['id']}", json={"assignee_id": str(dana.id), "status": "waiting"})
    assert handed_over.status_code == 200, handed_over.text
    assert (handed_over.json()["assignee"]["full_name"], handed_over.json()["status"]) == ("Dana Whitfield", "waiting")
    assert (await renee.get(f"/tasks/by-number/{task['number']}")).status_code == 404
    assert (await dana.get(f"/tasks/by-number/{task['number']}")).json()["status"] == "waiting"


async def test_moving_a_task(dana: Person, desk: Team, field_team: Team, make_person: Make) -> None:
    both = await make_person("Both Teams", Role.SUPPORT, desk, field_team)
    task = await create(dana)
    path = f"/tasks/{task['id']}"
    assert refusal(await dana.patch(path, json={"team_id": str(field_team.id)})) == (422, "other_team")
    moved = await both.patch(path, json={"team_id": str(field_team.id)})
    assert moved.json()["team"]["name"] == "Field Services"
    # Dana created it, and may still see what became of it.
    assert (await dana.get(f"/tasks/by-number/{task['number']}")).status_code == 200
    # Both teams find out: the one that has it now, and the one that no longer has it.
    number = task["number"]
    for person, entry in (
        (await make_person("Desk Only", Role.SUPPORT, desk), f"Gave task #{number} to Field Services: {task['title']}"),
        (await make_person("Field Only", Role.SUPPORT, field_team), f"Changed task #{number}: team Field Services"),
    ):
        assert (await person.get("/activity")).json()["items"][0]["summary"] == entry


async def test_helping_out_does_not_make_it_ones_own(
    dana: Person, priya: Person, renee: Person, harbor: Client, bluepeak: Client, field_team: Team, make_person: Make
) -> None:
    """Whoever is assigned to a task of another team works on it, but cannot take it away from there."""
    task = await create(priya, "A complaint", client_id=str(harbor.id), assignee_id=str(renee.id))
    path = f"/tasks/{task['id']}"
    for move in ({"team_id": str(field_team.id)}, {"client_id": str(bluepeak.id)}, {"client_id": None}):
        assert refusal(await renee.patch(path, json={**move, "status": "done"})) == (422, "other_team"), move
    assert (await dana.get(f"/tasks/by-number/{task['number']}")).json()["status"] == "open"
    assert (await renee.patch(path, json={"status": "done"})).status_code == 200
    # Somebody who sees every team can, whichever it is.
    dispatcher = await make_person("Dispatch Er", Role.SUPPORT, all_teams=True)
    assert (await dispatcher.patch(path, json={"team_id": str(field_team.id)})).status_code == 200


async def test_comments_reach_only_those_who_may_still_read_them(
    dana: Person, priya: Person, morgan: Person, desk: Team, field_team: Team, harbor: Client, make_person: Make
) -> None:
    former = await make_person("Former Colleague", Role.SUPPORT, desk)
    dispatcher = await make_person("Dispatch Er", Role.SUPPORT, all_teams=True)
    task = await create(dana, client_id=str(harbor.id))
    path = f"/tasks/{task['id']}/comments"
    for person in (former, dispatcher, morgan, priya):
        assert (await person.post(path, json={"body": "I will have a look"})).status_code in (200, 201)
    changed = await morgan.patch(f"/admin/people/{former.id}", json={"team_ids": [str(field_team.id)]})
    assert changed.status_code == 200
    for person in (former, dispatcher, morgan, priya, dana):
        await person.post("/notifications/read", json={})

    await priya.post(path, json={"body": "The alarm code has changed to 4711"})
    told = [
        person.user.full_name
        for person in (former, dispatcher, morgan, priya, dana)
        if (await person.get("/notifications")).json()["unread"]
    ]
    assert told == ["Dispatch Er", "Morgan Ellery", "Dana Whitfield"]


async def test_correcting_ones_own_comment(dana: Person, priya: Person, renee: Person) -> None:
    task = await create(dana)
    path = f"/tasks/{task['id']}/comments"
    [comment] = (await dana.post(path, json={"body": "The code is 4711"})).json()["comments"]
    assert comment["edited_at"] is None
    mine = f"{path}/{comment['id']}"

    [same] = (await dana.put(mine, json={"body": "The code is 4711"})).json()["comments"]
    assert same["edited_at"] is None, "nothing has changed"
    [changed] = (await dana.put(mine, json={"body": "The code is **in the vault**"})).json()["comments"]
    assert (changed["body"], changed["created_at"]) == ("The code is **in the vault**", comment["created_at"])
    assert changed["edited_at"] is not None

    # Not even a manager puts words into the mouth of somebody else.
    assert refusal(await priya.put(mine, json={"body": "Ha"})) == (403, "forbidden")
    assert (await renee.put(mine, json={"body": "Ha"})).status_code == 404, "she cannot see the task"
    assert (await dana.put(f"{path}/{uuid4()}", json={"body": "Ha"})).status_code == 404
    other = await create(dana, "Another one")
    assert (await dana.put(f"/tasks/{other['id']}/comments/{comment['id']}", json={"body": "Ha"})).status_code == 404
    assert (await dana.put(mine, json={"body": " "})).status_code == 422

    log = [entry["summary"] for entry in (await dana.get("/activity")).json()["items"]]
    assert log[1] == f"Corrected a comment on task #{task['number']}: The code is in the vault"
    assert len([summary for summary in log if "Corrected" in summary]) == 1


async def test_only_what_is_sent_changes(dana: Person, harbor: Client) -> None:
    task = await create(dana, description="Second floor", client_id=str(harbor.id), due_on="2026-12-24")
    path = f"/tasks/{task['id']}"
    changed = (await dana.patch(path, json={"priority": "urgent"})).json()
    kept = ("title", "description", "client", "due_on", "status", "assignee")
    assert {name: changed[name] for name in kept} == {name: task[name] for name in kept}
    cleared = (await dana.patch(path, json={"due_on": None, "client_id": None})).json()
    assert (cleared["due_on"], cleared["client"]) == (None, None)
    for name in ("title", "status", "priority", "team_id"):
        assert (await dana.patch(path, json={name: None})).status_code == 422, name
    # Saving a form without having changed anything leaves no trace.
    before = (await dana.get("/activity")).json()["total"]
    assert (await dana.patch(path, json={"priority": "urgent", "title": task["title"]})).status_code == 200
    assert (await dana.get("/activity")).json()["total"] == before


async def test_two_people_change_the_same_task(dana: Person, priya: Person) -> None:
    task = await create(dana)
    path = f"/tasks/{task['id']}"
    answers = await asyncio.gather(
        dana.patch(path, json={"priority": "urgent"}),
        priya.patch(path, json={"status": "in_progress"}),
        dana.post(f"{path}/comments", json={"body": "one"}),
        priya.post(f"{path}/comments", json={"body": "two"}),
    )
    assert {answer.status_code for answer in answers} <= {200, 201}
    final = (await dana.get(f"/tasks/by-number/{task['number']}")).json()
    assert (final["priority"], final["status"], len(final["comments"])) == ("urgent", "in_progress", 2)


# --- Finding -----------------------------------------------------------------


async def test_filters_order_and_counts(dana: Person, priya: Person, harbor: Client) -> None:
    today = task_service.today(dana.actor)
    await create(dana, "Late", due_on=str(today - timedelta(days=2)), client_id=str(harbor.id))
    await create(dana, "Late but done", due_on=str(today - timedelta(days=2)))
    await create(dana, "Today", due_on=str(today), priority="low", kind="incident")
    await create(dana, "Next week", due_on=str(today + timedelta(days=6)), assignee_id=str(priya.id))
    await create(dana, "Someday", priority="urgent", description="replace 100% of the_old cables")
    done = (await dana.get("/tasks", params={"q": "but done"})).json()["items"][0]
    await dana.patch(f"/tasks/{done['id']}", json={"status": "done"})

    everything = (await dana.get("/tasks")).json()
    assert [task["title"] for task in everything["items"]][:2] == ["Someday", "Late but done"]
    assert everything["counts"] == {"open": 4, "in_progress": 0, "waiting": 0, "done": 1, "cancelled": 0}
    assert await titles(dana, order="newest") == ["Someday", "Next week", "Today", "Late but done", "Late"]
    assert (await titles(dana, order="updated"))[0] == "Late but done"
    assert await titles(dana, due="overdue") == ["Late"]
    assert await titles(dana, due="today") == ["Today"]
    assert await titles(dana, due="week") == ["Next week", "Today"]
    assert await titles(dana, due="none") == ["Someday"]
    assert await titles(dana, status=["done", "cancelled"]) == ["Late but done"]
    assert await titles(dana, kind="incident", priority=["low", "high"]) == ["Today"]
    assert await titles(dana, assignee_id=str(priya.id)) == ["Next week"]
    assert len(await titles(dana, unassigned=True)) == 4
    assert await titles(dana, client_id=str(harbor.id)) == ["Late"]
    # What people type is text and not a pattern.
    assert await titles(dana, q="100%") == ["Someday"]
    assert await titles(dana, q="the_old") == ["Someday"]
    assert await titles(dana, q="the-old") == []
    assert await titles(dana, q=f"#{done['number']}") == ["Late but done"]
    page = (await dana.get("/tasks", params={"limit": 2, "offset": 4})).json()
    assert (len(page["items"]), page["total"]) == (1, 5)


async def test_a_task_is_found_by_what_people_remember_of_it(
    dana: Person, priya: Person, harbor: Client, bluepeak: Client, morgan: Person
) -> None:
    printer = await create(dana, "Front desk printer offline", client_id=str(harbor.id), assignee_id=str(priya.id))
    await create(dana, "Offline copies of the runbooks", description="For the front desk")
    await create(morgan, "Printer for the warehouse", client_id=str(bluepeak.id))

    assert await titles(dana, q="offline printer") == ["Front desk printer offline"]
    assert await titles(dana, q="printer harbor") == ["Front desk printer offline"]
    assert await titles(dana, q="raman  PRINTER") == ["Front desk printer offline"]
    assert await titles(dana, q=f"#{printer['number']} harbor") == ["Front desk printer offline"]
    assert await titles(dana, q=f"#{printer['number']} bluepeak") == []
    assert set(await titles(dana, q="offline desk")) == {"Front desk printer offline", "Offline copies of the runbooks"}
    # Every word has to be somewhere, and nothing of another team is found this way.
    assert await titles(dana, q="printer warehouse") == []
    assert await titles(dana, q="bluepeak") == []
    assert await titles(morgan, q="bluepeak") == ["Printer for the warehouse"]


async def test_a_date_in_another_year_says_so(dana: Person) -> None:
    task = await create(dana)
    year = task_service.today(dana.actor).year
    for due, shown in ((date(year, 7, 4), "due Jul 4"), (date(year + 1, 1, 6), f"due Jan 6, {year + 1}")):
        await dana.patch(f"/tasks/{task['id']}", json={"due_on": str(due)})
        [latest, *_] = (await dana.get("/activity")).json()["items"]
        assert latest["summary"] == f"Changed task #{task['number']}: {shown}"


async def test_the_day_is_the_one_where_the_person_lives(
    make_person: Make, desk: Team, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, datetime

    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return datetime(2026, 12, 24, 3, 30, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(task_service, "datetime", Clock)
    chicago = await make_person("Chicago Person", Role.SUPPORT, desk, timezone="America/Chicago")
    tashkent = await make_person("Tashkent Person", Role.SUPPORT, desk, timezone="Asia/Tashkent")
    await create(chicago, "Before Christmas Eve", due_on="2026-12-23")
    # In Chicago it is still the evening of the 23rd.
    assert await titles(chicago, due="overdue") == []
    assert await titles(chicago, due="today") == ["Before Christmas Eve"]
    assert await titles(tashkent, due="overdue") == ["Before Christmas Eve"]


# --- Notifications -----------------------------------------------------------


async def test_nobody_is_told_what_they_did_themselves_or_do_not_want_to_know(dana: Person, priya: Person) -> None:
    await create(dana, assignee_id=str(dana.id))
    assert await bell(dana) == []
    await priya.patch("/auth/me", json={"notify_task_assigned": False})
    task = await create(dana, assignee_id=str(priya.id))
    assert await bell(priya) == []
    await dana.post(f"/tasks/{task['id']}/comments", json={"body": "Hi"})
    assert await bell(priya) == [f"Dana Whitfield commented on #{task['number']}"]


async def test_reading_notifications(dana: Person, priya: Person) -> None:
    for title in ("First one", "Second one"):
        await create(dana, title, assignee_id=str(priya.id))
    listed = (await priya.get("/notifications")).json()
    assert (listed["unread"], [item["body"] for item in listed["items"]]) == (2, ["Second one", "First one"])
    first = listed["items"][1]
    assert first["link"].startswith("/tasks/")
    # Nobody marks those of somebody else.
    await dana.post("/notifications/read", json={"notification_id": first["id"]})
    assert (await priya.get("/notifications")).json()["unread"] == 2
    await priya.post("/notifications/read", json={"notification_id": first["id"]})
    assert (await priya.get("/notifications")).json()["unread"] == 1
    await priya.post("/notifications/read", json={})
    assert (await priya.get("/notifications")).json()["unread"] == 0


# --- What the database could not store or count ------------------------------


async def test_strange_input_is_refused_and_not_an_error_of_ours(dana: Person, morgan: Person) -> None:
    task = await create(dana)
    refused = [
        await dana.post("/tasks", json={"title": "a\x00b"}),
        await dana.patch(f"/tasks/{task['id']}", json={"description": "a\x00b"}),
        await dana.post(f"/tasks/{task['id']}/comments", json={"body": "a\x00b"}),
        await dana.post("/chat", json={"message": "a\x00b"}),
        await dana.patch("/auth/me", json={"full_name": "a\x00b"}),
        await dana.get("/tasks", params={"q": "a\x00b"}),
        await dana.get("/tasks/by-number/a%00b"),
        await dana.get("/tasks/by-number/99999999999999999999"),
        *[
            await dana.get(path, params={"offset": 10**30})
            for path in ("/tasks", "/clients", "/knowledge", "/activity", "/workflows/runs", "/chat/conversations")
        ],
        *[await morgan.get(path, params={"offset": 10**30}) for path in ("/admin/audit", "/admin/conversations")],
        await dana.post("/tasks", content=b"{", headers={"Content-Type": "application/json"}),
        await dana.post("/tasks", json=[1, 2]),
        await dana.post("/tasks", json={"title": "Fine", "due_on": "2026-02-30"}),
    ]
    assert [answer.status_code for answer in refused] == [422] * len(refused)
    async with system_session("test") as db:
        assert len(list(await db.scalars(select(Task)))) == 1
