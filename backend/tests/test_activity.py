"""What happened lately, as a list that people read."""

import pytest

from app.models import Client, Team
from app.services.activity_service import excerpt
from tests.conftest import Person
from tests.test_tasks import create


async def test_one_kind_of_entry_at_a_time(dana: Person, priya: Person, desk: Team, harbor: Client) -> None:
    await create(dana, "Replace the switch")
    await dana.post(f"/clients/{harbor.id}/notes", json={"note": "They close early on Friday"})
    await priya.patch(f"/clients/{harbor.id}", json={"industry": "Dentistry"})
    article = {"title": "Guest Wi-Fi", "text": "Ask at the front desk.", "team_id": str(desk.id)}
    await priya.post("/knowledge/articles", json=article)

    async def seen(**params: str) -> list[str]:
        return [entry["action"] for entry in (await dana.get("/activity", params=params)).json()["items"]]

    assert await seen() == ["document.uploaded", "client.updated", "note.added", "task.created"]
    assert await seen(about="notes") == ["note.added"]
    assert await seen(about="tasks") == ["task.created"]
    assert await seen(about="clients") == ["client.updated"]
    assert await seen(about="documents") == ["document.uploaded"]
    assert await seen(about="workflows") == []
    assert await seen(about="notes", client_id=str(harbor.id)) == ["note.added"]
    assert (await dana.get("/activity", params={"about": "secrets"})).status_code == 422


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("**Done.** The part is in `storage 2`.", "Done. The part is in storage 2."),
        ("## Steps\n\n1. Call them\n- [ ] Write it down\n> quoted", "Steps 1. Call them Write it down quoted"),
        ("See [the runbook](/knowledge/42) for #1062", "See the runbook for #1062"),
        # These are no signs, but what somebody wants to say.
        ("snake_case and 3 * 4 = 12", "snake_case and 3 * 4 = 12"),
        ("The file is C:\\temp\\_old", "The file is C:\\temp\\_old"),
        ("a" * 141, "a" * 139 + "…"),
        ("a" * 140, "a" * 140),
    ],
)
def test_an_excerpt_is_one_plain_line(text: str, line: str) -> None:
    assert excerpt(text) == line
