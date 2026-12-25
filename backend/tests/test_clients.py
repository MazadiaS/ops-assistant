from typing import Any
from uuid import uuid4

import pytest

from app.core.actor import Role
from app.core.db import user_session
from app.core.errors import InvalidInput
from app.models import Client, Team
from app.services import client_service, directory_service
from tests.conftest import Make, Person
from tests.helpers import refusal


async def test_managers_look_after_clients(priya: Person, dana: Person, desk: Team) -> None:
    fields = {"name": "Cedar Row Realty", "team_id": str(desk.id), "plan": "Basic", "monthly_value_cents": 240_000}
    assert (await dana.post("/clients", json=fields)).status_code == 403
    created = await priya.post(
        "/clients", json={**fields, "aliases": ["Cedar", "Cedar"], "website": "https://cedar.example"}
    )
    assert created.status_code == 201, created.text
    client = created.json()
    assert (client["aliases"], client["contract"]["monthly_value_cents"]) == (["Cedar"], 240_000)
    path = f"/clients/{client['id']}"
    assert (await dana.patch(path, json={"plan": "Gold"})).status_code == 403
    assert (await priya.patch(path, json={"plan": "Gold"})).json()["plan"] == "Gold"
    assert refusal(await priya.post("/clients", json=fields)) == (409, "name_taken")
    assert (await priya.patch(path, json={"name": None})).status_code == 422
    assert (await priya.patch(path, json={"website": "javascript:alert(1)"})).status_code == 422


async def test_two_teams_can_have_a_client_of_the_same_name(
    dana: Person, priya: Person, renee: Person, morgan: Person, harbor: Client, bluepeak: Client, field_team: Team
) -> None:
    """Refusing the name would tell a manager which clients the other teams have."""
    path = f"/clients/{harbor.id}"
    assert (await priya.get(f"/clients/{bluepeak.id}")).status_code == 404
    assert (await priya.patch(path, json={"name": "Bluepeak Logistics"})).status_code == 200
    again = {"name": "Bluepeak Logistics", "team_id": str(harbor.team_id)}
    assert refusal(await priya.post("/clients", json=again)) == (409, "name_taken")

    async def meant(person: Person, said: str) -> Client:
        async with user_session(person.actor) as db:
            return await client_service.resolve_client(db, person.actor, said)

    # Everybody still means the one of their own team. Whoever sees both is asked, and has an answer.
    assert (await meant(dana, "Bluepeak")).id == harbor.id
    assert (await meant(renee, "Bluepeak")).id == bluepeak.id
    with pytest.raises(InvalidInput, match=r"Bluepeak Logistics \(Service Desk\)") as problem:
        await meant(morgan, "Bluepeak")
    assert "Bluepeak Logistics (Field Services)" in problem.value.message
    assert (await meant(morgan, "Bluepeak Logistics (Service Desk)")).id == harbor.id
    assert (await meant(morgan, "bluepeak logistics (field services)")).id == bluepeak.id


async def test_only_managers_learn_what_a_client_pays(priya: Person, dana: Person, desk: Team) -> None:
    fields = {"name": "Cedar Row Realty", "team_id": str(desk.id), "monthly_value_cents": 987_654_300}
    client = (await priya.post("/clients", json=fields)).json()
    path = f"/clients/{client['id']}"
    await priya.patch(path, json={"monthly_value_cents": 876_543_200, "renews_on": "2041-03-01"})
    contract = {"monthly_value_cents": 876_543_200, "renews_on": "2041-03-01"}
    assert (await priya.get(path)).json()["contract"] == contract

    seen = await dana.get(path)
    assert (seen.json()["contract"], seen.json()["contract_visible"]) == (None, False)
    everything = [seen.text, (await dana.get("/clients")).text, (await dana.get("/activity")).text]
    secrets = ("9876543", "9,876,543", "8765432", "8,765,432", "2041-03")
    assert not any(secret in text for secret in secrets for text in everything), everything
    assert "Changed Cedar Row Realty: contract" in everything[2]


async def test_a_client_belongs_to_a_team(
    priya: Person, renee: Person, dana: Person, harbor: Client, bluepeak: Client, field_team: Team, make_person: Make
) -> None:
    assert [row["name"] for row in (await dana.get("/clients")).json()["items"]] == ["Harbor Dental Group"]
    assert [row["name"] for row in (await renee.get("/clients")).json()["items"]] == ["Bluepeak Logistics"]
    for response in (
        await renee.get(f"/clients/{harbor.id}"),
        await renee.post(f"/clients/{harbor.id}/notes", json={"note": "Hello"}),
        await renee.post(f"/clients/{harbor.id}/contacts", json={"name": "Somebody"}),
        await dana.get(f"/clients/{uuid4()}"),
    ):
        assert response.status_code == 404
    # A manager gives clients to their own teams only.
    moved = await priya.patch(f"/clients/{harbor.id}", json={"team_id": str(field_team.id)})
    assert refusal(moved) == (422, "other_team")
    dispatcher = await make_person("Dispatch Er", Role.MANAGER, all_teams=True)
    assert (await dispatcher.patch(f"/clients/{harbor.id}", json={"team_id": str(field_team.id)})).status_code == 200
    assert (await dana.get(f"/clients/{harbor.id}")).status_code == 404
    assert (await renee.get(f"/clients/{harbor.id}")).status_code == 200


async def test_notes_and_contacts(dana: Person, harbor: Client) -> None:
    path = f"/clients/{harbor.id}"
    assert (await dana.post(f"{path}/notes", json={"note": "Called about the invoice"})).status_code in (200, 201, 204)
    log = (await dana.get("/activity", params={"client_id": str(harbor.id)})).json()["items"]
    assert [(row["action"], row["summary"]) for row in log] == [("note.added", "Called about the invoice")]

    first = {"name": "Lena Ortiz", "email": "lena@harbor.example", "is_primary": True}
    added = (await dana.post(f"{path}/contacts", json=first)).json()["contacts"]
    second = {"name": "Sam Boyd", "phone": "+1 555 0100", "is_primary": True}
    both = (await dana.post(f"{path}/contacts", json=second)).json()["contacts"]
    assert [(contact["name"], contact["is_primary"]) for contact in both] == [("Sam Boyd", True), ("Lena Ortiz", False)]
    changed = await dana.put(f"{path}/contacts/{added[0]['id']}", json={**first, "title": "Office manager"})
    assert [(c["name"], c["is_primary"]) for c in changed.json()["contacts"]] == [
        ("Lena Ortiz", True),
        ("Sam Boyd", False),
    ]
    left = (await dana.delete(f"{path}/contacts/{added[0]['id']}")).json()["contacts"]
    assert [contact["name"] for contact in left] == ["Sam Boyd"]
    assert (await dana.delete(f"{path}/contacts/{added[0]['id']}")).status_code == 404


@pytest.fixture
async def many(make_client: Make, desk: Team) -> None:
    for name, aliases in {
        "Harbor Dental Group": ["Harbor", "HDG"],
        "Harborview Clinics": [],
        "Lindqvist & Marsh Law": ["Lindqvist", "the law firm"],
        "Bluepeak Logistics": [],
        "100% Organic": [],
    }.items():
        await make_client(desk, name, aliases=aliases)


@pytest.mark.parametrize(
    ("said", "meant"),
    [
        ("Harbor Dental Group", ["Harbor Dental Group"]),
        ("harbor dental", ["Harbor Dental Group"]),
        # An alias wins against another name that only begins the same.
        ("harbor", ["Harbor Dental Group"]),
        ("hdg", ["Harbor Dental Group"]),
        ("the law firm", ["Lindqvist & Marsh Law"]),
        # What speech recognition makes of names.
        ("Harbor Dentle", ["Harbor Dental Group"]),
        ("Linquist and Marsh", ["Lindqvist & Marsh Law"]),
        ("Blue Peak", ["Bluepeak Logistics"]),
        ("Harb", ["Harbor Dental Group", "Harborview Clinics"]),
        ("%", ["100% Organic"]),
        ("_", []),
        ("Zebra Airlines", []),
        ("   ", []),
    ],
)
async def test_which_client_somebody_means(many: None, dana: Person, said: str, meant: list[str]) -> None:
    async with user_session(dana.actor) as db:
        found = await client_service.find_by_name(db, dana.actor, said)
    assert [client.name for client in found] == meant


async def test_which_person_somebody_means(
    dana: Person, morgan: Person, renee: Person, make_person: Make, desk: Team
) -> None:
    await make_person("Renée Dubois", email="renee.dubois@fernhollow.example")
    await make_person("Gone Morgan", is_active=False)

    async def names(said: str) -> list[str]:
        async with user_session(dana.actor) as db:
            return [user.full_name for user in await directory_service.find_people(db, dana.actor, said)]

    assert await names("me") == ["Dana Whitfield"]
    assert await names("morgan") == ["Morgan Ellery"]
    assert await names("Castillo") == ["Renee Castillo"]
    assert await names("renee@fernhollow.example") == ["Renee Castillo"]
    assert await names("Dayna Whitfeld") == ["Dana Whitfield"]
    assert await names("Zebediah") == []


async def test_colleagues(dana: Person, renee: Person, morgan: Person, desk: Team, make_person: Make) -> None:
    await make_person("Gone Person", is_active=False)
    everybody = (await dana.get("/colleagues")).json()
    assert [person["full_name"] for person in everybody] == ["Dana Whitfield", "Morgan Ellery", "Renee Castillo"]
    assert "last_login_at" not in everybody[0]
    team = (await renee.get("/colleagues", params={"team_id": str(desk.id)})).json()
    assert [person["full_name"] for person in team] == ["Dana Whitfield"]


async def test_the_list_counts_open_work(dana: Person, harbor: Client) -> None:
    async def task(**values: Any) -> dict[str, Any]:
        return (await dana.post("/tasks", json={"title": "Something", "client_id": str(harbor.id), **values})).json()

    await task(priority="urgent")
    await task()
    closed = await task(priority="urgent")
    await dana.patch(f"/tasks/{closed['id']}", json={"status": "cancelled"})
    row = (await dana.get("/clients", params={"q": "HARBOR"})).json()["items"][0]
    assert (row["open_tasks"], row["urgent_tasks"]) == (2, 1)
