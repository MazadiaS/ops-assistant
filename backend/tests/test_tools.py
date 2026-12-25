"""What the tools make of what a model gives them: names that are not quite right, dates, and changes of every kind."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from app.core.actor import Role
from app.models import Client, Team
from app.services import task_service
from tests.conftest import Make, Person
from tests.helpers import ScriptedModel, last, uses
from tests.test_agent import ask, decide, open_request, results_in


async def look_up(person: Person, model: ScriptedModel, tool: str, **values: Any) -> dict[str, Any]:
    """What the model gets to see."""
    model.will(uses((tool, values)), "Here you are.")
    await ask(person, "Please look it up")
    result = results_in(model)[0]
    try:
        return dict(json.loads(result))
    except ValueError:
        return {"error": result}


async def add_task(person: Person, title: str, **values: Any) -> dict[str, Any]:
    response = await person.post("/tasks", json={"title": title, **values})
    assert response.status_code == 201, response.text
    return dict(response.json())


# --- Colleagues --------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ({"name": "Renee"}, ["Renee Castillo"]),
        ({"name": "rene castilo"}, ["Renee Castillo"]),
        ({"name": "me"}, ["Dana Whitfield"]),
        ({"name": "Zebediah"}, []),
        ({"team": "the Field Services team"}, ["Renee Castillo"]),
        ({"team": "field"}, ["Renee Castillo"]),
        ({}, ["Dana Whitfield", "Morgan Ellery", "Priya Raman", "Renee Castillo"]),
    ],
    ids=str,
)
async def test_colleagues_are_found_by_what_people_call_them(
    values: dict[str, Any],
    expected: list[str],
    dana: Person,
    renee: Person,
    priya: Person,
    morgan: Person,
    model: ScriptedModel,
) -> None:
    found = await look_up(dana, model, "look_up_colleagues", **values)
    assert [row["name"].split()[0] for row in found["colleagues"]] == [name.split()[0] for name in expected]


async def test_who_has_time(dana: Person, renee: Person, model: ScriptedModel) -> None:
    for title in ("Renew the certificate", "Order toner"):
        await add_task(dana, title, assignee_id=str(dana.id))
    found = await look_up(dana, model, "look_up_colleagues")
    assert {row["name"]: row["unfinished_tasks"] for row in found["colleagues"]} == {
        dana.user.full_name: 2,
        renee.user.full_name: 0,
    }
    assert all("password" not in key for row in found["colleagues"] for key in row)


async def test_a_name_that_fits_several_people_is_a_question(
    dana: Person, desk: Team, make_person: Make, model: ScriptedModel
) -> None:
    await make_person("Chris Adler", Role.SUPPORT, desk, job_title="Technician")
    await make_person("Christine Bauer", Role.SUPPORT, desk, job_title="Dispatcher", email="cb@fernhollow.example")
    answer = await look_up(dana, model, "search_tasks", assignee="Chris")
    assert "Chris Adler (Technician, chris@fernhollow.example)" in answer["error"]
    assert "Christine Bauer (Dispatcher, cb@fernhollow.example)" in answer["error"]
    answer = await look_up(dana, model, "search_tasks", assignee="Bartholomew")
    assert "no colleague called “Bartholomew”" in answer["error"]
    answer = await look_up(dana, model, "search_tasks", team="Marketing")
    assert "no team called “Marketing”" in answer["error"] and "Service Desk" in answer["error"]


# --- Tasks -------------------------------------------------------------------


async def test_changing_everything_about_a_task_at_once(dana: Person, desk: Team, model: ScriptedModel) -> None:
    task = await add_task(dana, "Printer is offline", description="Since this morning")
    wanted = {
        "number": task["number"],
        "status": "in_progress",
        "priority": "urgent",
        "assignee": "me",
        "due_on": "2031-03-04",
        "title": "Both printers are offline",
        "description": "Since noon",
        "comment": "Called the front desk.",
    }
    model.will(uses(("update_task", wanted)), "Changed.")
    card = open_request(await ask(dana, "Update the printer task"))
    # Nobody should have to guess what they agree to: every change is on the card, with what it was before.
    assert [(fact["label"], fact["value"], fact["before"]) for fact in card["preview"]] == [
        ("Status", "in progress", "open"),
        ("Priority", "urgent", "normal"),
        ("Assigned to", "Dana Whitfield (you)", "nobody"),
        ("Due", "Tue, Mar 4, 2031", "none"),
        ("Title", "Both printers are offline", "Printer is offline"),
        ("Description", "Since noon", "Since this morning"),
        ("Comment", "Called the front desk.", None),
    ]
    await decide(dana, card)
    changed = (await dana.get(f"/tasks/by-number/{task['number']}")).json()
    assert {key: changed[key] for key in ("status", "priority", "due_on", "title", "description")} == {
        key: wanted[key] for key in ("status", "priority", "due_on", "title", "description")
    }
    assert changed["assignee"]["id"] == str(dana.id)
    assert [comment["body"] for comment in changed["comments"]] == ["Called the front desk."]

    # The same once more, without the comment: nobody is asked about a change that is none.
    same = {key: value for key, value in wanted.items() if key != "comment"}
    assert "Nothing would change" in (await look_up(dana, model, "update_task", **same))["error"]


async def test_the_card_says_which_colleague_is_meant(
    dana: Person, renee: Person, morgan: Person, desk: Team, model: ScriptedModel
) -> None:
    """A name is only a name. Somebody else could have a similar one, but not be in the same team."""
    for who, shown in (
        ("Renee", "Renee Castillo (Field Services)"),
        ("Morgan", "Morgan Ellery (all teams)"),
        ("me", "Dana Whitfield (you)"),
    ):
        model.will(uses(("create_task", {"title": "Order toner", "assignee": who})))
        card = open_request(await ask(dana, f"A ticket for {who}"))
        assert {fact["label"]: fact["value"] for fact in card["preview"]}["Assigned to"] == shown


async def test_taking_something_away_from_a_task(dana: Person, model: ScriptedModel) -> None:
    task = await add_task(dana, "Order toner", assignee_id=str(dana.id), due_on="2031-03-04")
    model.will(uses(("update_task", {"number": task["number"], "assignee": "nobody", "due_on": "none"})), "Done.")
    await decide(dana, open_request(await ask(dana, "Nobody has to do it by then")))
    changed = (await dana.get(f"/tasks/by-number/{task['number']}")).json()
    assert (changed["assignee"], changed["due_on"]) == (None, None)


async def test_dates_have_to_be_dates(dana: Person, model: ScriptedModel) -> None:
    answer = await look_up(dana, model, "create_task", title="Order toner", due_on="tomorrow")
    assert "2026-01-31" in answer["error"], "the model learns how to write it"


async def test_filters_for_tasks(dana: Person, harbor: Client, model: ScriptedModel) -> None:
    await add_task(dana, "Printer is offline", client_id=str(harbor.id), priority="urgent", assignee_id=str(dana.id))
    await add_task(dana, "Order toner", due_on="2020-01-02")
    await add_task(dana, "Renew the certificate", due_on=datetime.now(UTC).date().isoformat(), priority="low")

    async def titles(**values: Any) -> list[str]:
        found = await look_up(dana, model, "search_tasks", **values)
        assert found["total"] == len(found["tasks"])
        return [task["title"] for task in found["tasks"]]

    assert await titles() == ["Printer is offline", "Order toner", "Renew the certificate"]
    assert await titles(client="harbor") == ["Printer is offline"]
    assert await titles(assignee="nobody", order="newest") == ["Renew the certificate", "Order toner"]
    assert await titles(assignee="me") == ["Printer is offline"]
    assert await titles(due="overdue") == ["Order toner"]
    assert await titles(priority=["urgent", "low"]) == ["Printer is offline", "Renew the certificate"]
    assert await titles(query="toner") == ["Order toner"]
    assert await titles(status=["done"]) == []


async def test_dates_say_how_far_away_they_are(dana: Person, model: ScriptedModel) -> None:
    """Models are bad at counting days. One of them took a date eleven months ago for one in the next January."""
    today = task_service.today(dana.actor)
    ahead = {"344 days ago": -344, "yesterday": -1, "today": 0, "tomorrow": 1, "in 30 days": 30}
    for words, days in ahead.items():
        await add_task(dana, words, due_on=(today + timedelta(days=days)).isoformat())
    await add_task(dana, "Without a date")
    found = await look_up(dana, model, "search_tasks")
    assert {task["title"]: task["due_on"] for task in found["tasks"]} == {
        **{words: f"{today + timedelta(days=days)} ({words})" for words, days in ahead.items()},
        "Without a date": None,
    }


# Whatever the time is in Greenwich, one of these two has another date.
@pytest.mark.parametrize("zone", ["Pacific/Kiritimati", "Pacific/Pago_Pago"])
async def test_what_just_happened_is_not_yesterday(
    zone: str, dana: Person, harbor: Client, model: ScriptedModel
) -> None:
    assert (await dana.patch("/auth/me", json={"timezone": zone})).status_code == 200
    task = await add_task(dana, "Order toner", client_id=str(harbor.id))
    now = datetime.now(ZoneInfo(zone))
    created = datetime.fromisoformat((await look_up(dana, model, "get_task", number=task["number"]))["created_at"])
    assert (created.date(), created.utcoffset()) == (now.date(), now.utcoffset())
    client = await look_up(dana, model, "get_client_info", client="Harbor")
    assert client["recent_activity"][0]["when"] == now.date().isoformat()
    news = await look_up(dana, model, "summarize_recent_activity", client="Harbor")
    assert datetime.fromisoformat(news["entries"][0]["at"]).date() == now.date()


# --- Notes -------------------------------------------------------------------


async def test_a_note_needs_a_place(dana: Person, morgan: Person, harbor: Client, model: ScriptedModel) -> None:
    async def write(**note: str) -> str:
        """Others read it and nobody can take it back, so it is shown to the person first."""
        model.will(uses(("log_activity", note)), "Noted.")
        card = open_request(await ask(dana, "Write that down"))
        assert card["preview"][-1]["value"] == note["note"]
        finished = last(await decide(dana, card), "tool.finished")["call"]
        assert finished["status"] == "succeeded", finished
        return str(finished["summary"])

    assert await write(note="Called about the invoice.", client="Harbor") == "Noted for Harbor Dental Group"
    assert await write(note="We tidied up the store room.") == "Noted for the team"
    # An administrator belongs to no team, so there is no place for a note without a client.
    assert "which client" in (await look_up(morgan, model, "log_activity", note="We tidied up."))["error"]
    entries = (await dana.get("/activity")).json()["items"]
    assert ["Called about the invoice." in entry["summary"] for entry in entries].count(True) == 1
