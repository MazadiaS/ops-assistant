"""The stand-in for a language model: the first thing that people see who try the assistant without a key."""

import re
from argparse import Namespace
from typing import Any

import asyncpg
import pytest
from sqlalchemy import select

from app import cli
from app.core.db import system_session
from app.models import User
from app.services.llm import demo_provider
from app.services.llm.base import ToolCall
from app.tools import TOOLS
from tests.conftest import Person
from tests.helpers import Events, last, read_events
from tests.test_agent import ask, conversation_of, decide, open_request, text_of
from tests.test_cli import given_password, keep_connections  # noqa: F401 (fixtures)

ALL = {tool.name for tool in TOOLS.values()}

SAID: list[tuple[str, str | None, dict[str, Any]]] = [
    ("What is overdue?", "search_tasks", {"due": "overdue"}),
    ("Which of my tasks are due today?", "search_tasks", {"due": "today", "assignee": "me"}),
    ("Urgent tickets for Bluepeak", "search_tasks", {"priority": ["urgent"], "client": "bluepeak"}),
    (
        "Create a ticket for Harbor Dental: front desk printer offline",
        "create_task",
        {"client": "Harbor Dental", "title": "front desk printer offline"},
    ),
    # Speech recognition writes full stops where people would type a colon.
    (
        "Create a ticket for Harbor Dental. Front desk printer offline.",
        "create_task",
        {"client": "Harbor Dental", "title": "Front desk printer offline"},
    ),
    (
        "Add an urgent task to call the electrician",
        "create_task",
        {"title": "call the electrician", "priority": "urgent"},
    ),
    (
        "Create a high-priority task for Harbor Dental: scanner offline",
        "create_task",
        {"client": "Harbor Dental", "title": "scanner offline", "priority": "high"},
    ),
    ("Close task 1022", "update_task", {"number": 1022, "status": "done"}),
    ("Please cancel task 1017", "update_task", {"number": 1017, "status": "cancelled"}),
    ("Assign ticket #1022 to Owen", "update_task", {"number": 1022, "assignee": "owen"}),
    ("Set task 1022 to high", "update_task", {"number": 1022, "priority": "high"}),
    ("Comment on task 1022: The part is here", "update_task", {"number": 1022, "comment": "The part is here"}),
    ("What about task 1022?", "get_task", {"number": 1022}),
    (
        "Log that I called Harbor Dental about the invoice",
        "log_activity",
        {"note": "I called Harbor Dental about the invoice", "client": "Harbor Dental"},
    ),
    (
        "Start the workflow New client onboarding for Harbor Dental",
        "trigger_internal_workflow",
        {"workflow": "New client onboarding", "inputs": {"client": "Harbor Dental"}},
    ),
    ("Which workflows are there?", "list_internal_workflows", {}),
    ("Who is in the Field Services team?", "look_up_colleagues", {"team": "field services"}),
    ("Catch me up on Harbor Dental", "summarize_recent_activity", {"client": "Harbor Dental"}),
    ("Tell me about Harbor Dental", "get_client_info", {"client": "Harbor Dental"}),
    ("How do we unlock an account?", "search_knowledge_base", {"query": "How do we unlock an account"}),
    # The suggestions on the start page, in the language of the reader.
    ("Что просрочено в моей команде?", "search_tasks", {"due": "overdue"}),
    ("Расскажите, что нового у Harbor Dental", "summarize_recent_activity", {"client": "Harbor Dental"}),
    ("Hisobni qanday blokdan chiqaramiz?", "search_knowledge_base", {"query": "How do we unlock an account"}),
    (
        "Vazifa yarating: Harbor Dental: printer ishlamayapti",
        "create_task",
        {"client": "Harbor Dental", "title": "printer ishlamayapti"},
    ),
    ("Thanks!", None, {}),
]


@pytest.mark.parametrize(
    ("added", "details"),
    [
        (", high priority", {"priority": "high"}),
        (", urgent", {"priority": "urgent"}),
        (", due Friday, for me", {"due_on": "2026-12-25", "assignee": "me"}),
        (", assigned to Owen and due tomorrow", {}),
        (", assigned to Owen, due tomorrow", {"assignee": "owen", "due_on": "2026-12-24"}),
        (", due today", {"due_on": "2026-12-23"}),
        (", due Wednesday.", {"due_on": "2026-12-30"}),
        (", low, high, normal toner", {}),
    ],
)
def test_details_at_the_end_of_a_new_task(added: str, details: dict[str, str]) -> None:
    context = (
        "Today is Wednesday, 2026-12-23 (America/New_York).\n"
        "The next two weeks: Thu 2026-12-24, Fri 2026-12-25, Sat 2026-12-26, Wed 2026-12-30, Thu 2026-12-31."
    )
    call = demo_provider._understand(f"Create a ticket for Harbor Dental: scanner offline{added}", ALL, context)
    assert call
    title = "scanner offline" if details else f"scanner offline{added}"
    assert call.input == {"client": "Harbor Dental", "title": title, **details}


@pytest.mark.parametrize(("said", "tool", "values"), SAID, ids=[said for said, _, _ in SAID])
def test_what_it_understands(said: str, tool: str | None, values: dict[str, Any]) -> None:
    call = demo_provider._understand(said, ALL)
    assert (call and call.name, call.input if call else {}) == (tool, values)
    if tool:
        assert demo_provider._understand(said, ALL - {tool}) != call, "it cannot use what is switched off"


@pytest.mark.parametrize("spoken", [True, False])
@pytest.mark.parametrize(
    ("tool", "nothing"),
    [
        ("look_up_colleagues", {"colleagues": []}),
        ("list_internal_workflows", {"workflows": []}),
        ("search_tasks", {"total": 0, "tasks": []}),
        ("search_knowledge_base", {"passages": []}),
        ("get_client_info", {"matches": []}),
    ],
)
def test_finding_nothing_is_an_answer_too(tool: str, nothing: dict[str, Any], spoken: bool) -> None:
    assert demo_provider._sentence(tool, nothing, spoken).endswith("."), "silence would look like a fault"


@pytest.fixture
async def company(
    app: Any,
    given_password: None,  # noqa: F811
    keep_connections: None,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    owner: asyncpg.Connection,
) -> dict[str, Person]:
    """The invented company, with somebody from the service desk and the administrator."""
    monkeypatch.setattr(demo_provider, "_WORD_DELAY_SECONDS", 0)
    # What the script suggests has numbers in it. They would be others after the tests that ran before.
    await owner.execute("ALTER SEQUENCE task_number_seq RESTART")
    await cli.seed_demo(Namespace(no_history=False, even_in_production=False))
    from app.services import auth_service

    people = {}
    async with system_session("test data") as db:
        for name in ("Dana Whitfield", "Morgan Ellery"):
            user = await db.scalar(select(User).where(User.full_name == name))
            assert user is not None
            await db.refresh(user, ["teams"])
            session = auth_service._issue(db, user)
            people[name.split()[0]] = Person(app_client(app), user, {"Authorization": f"Bearer {session.access_token}"})
        await db.commit()
    return people


def app_client(app: Any) -> Any:
    from tests.conftest import http_client

    return http_client(app)


def suggested() -> list[str]:
    phrases = re.findall(r"^- (.+)$", demo_provider._HELP, re.MULTILINE)
    assert len(phrases) >= 7
    return phrases


def answer_of(events: Events) -> str:
    return text_of(last(events, "message.completed")["message"])


async def test_everything_it_suggests_works_in_the_invented_company(company: dict[str, Person]) -> None:
    dana = company["Dana"]
    for phrase in suggested():
        events = await ask(dana, phrase)
        if last(events, "run.finished")["status"] == "awaiting_approval":
            events = await decide(dana, open_request(events))
        text = answer_of(events)
        assert text and text != demo_provider._HELP, phrase
        assert not re.search(r"There is no |could be: |not found|did not", text), (phrase, text)


async def test_it_speaks_to_the_person_and_not_about_them(company: dict[str, Person]) -> None:
    dana = company["Dana"]
    events = await ask(dana, "Create a ticket for Harbor Dental: front desk printer offline")
    refused = await decide(dana, open_request(events), approved=False)
    assert answer_of(refused) == "All right, I did not create the task."


async def test_a_typed_yes_or_no_is_not_a_new_question(company: dict[str, Person]) -> None:
    dana = company["Dana"]
    for typed, said in (("Yes, please", "Done. I created"), ("no", "All right, I did not create the task.")):
        events = await ask(dana, "Create a ticket for Harbor Dental: front desk printer offline")
        assert answer_of(await ask(dana, typed, conversation_of(events))).startswith(said)
    # Without a card, the script still does not know what it means.
    assert answer_of(await ask(dana, "yes")) == demo_provider._HELP


@pytest.mark.parametrize(
    ("tool", "given", "said"),
    [
        ("create_task", {"title": "Printer"}, "create the task"),
        ("update_task", {"number": 1061, "status": "done"}, "close #1061"),
        ("update_task", {"number": 1061, "status": "cancelled"}, "cancel #1061"),
        ("update_task", {"number": 1061, "comment": "Done?"}, "comment on #1061"),
        ("update_task", {"number": 1061, "priority": "high", "comment": "Now"}, "change #1061"),
        ("log_activity", {"note": "They called"}, "write the note"),
        ("trigger_internal_workflow", {"workflow": "Outage"}, "start “Outage”"),
    ],
)
def test_it_repeats_what_was_declined(tool: str, given: dict[str, Any], said: str) -> None:
    assert demo_provider._what(ToolCall("1", tool, given), spoken=False) == said


def test_steps_stay_steps_when_they_are_quoted() -> None:
    passage = {"document": "Printers", "link": "http://ops.example/knowledge/1", "text": "Do this:\n\n1. Look\n2. Ask"}
    shown = demo_provider._passages({"passages": [passage]}, spoken=False)
    assert shown.endswith("\n\n> Do this:\n>\n> 1. Look\n> 2. Ask")
    far = demo_provider._passages({"note": "None is close.", "passages": [passage]}, spoken=False)
    assert far.startswith("The knowledge base says nothing about this. The closest passage is from [Printers](")
    long = demo_provider._passages({"passages": [{**passage, "text": "A line of text.\n" * 200}]}, spoken=False)
    assert len(long) < 1_300 and long.endswith("> A line of text.\n>\n> …")


async def test_an_administrator_can_try_all_of_it(company: dict[str, Person]) -> None:
    for phrase in suggested():
        body = {"message": phrase, "version": 0, "speaking": False}
        text = answer_of(read_events(await company["Morgan"].post("/admin/assistant/try", json=body)))
        assert text and text != demo_provider._HELP, phrase
        if phrase == "Close task 1022":
            assert text.startswith("Done: Close #1022 “")


async def test_what_it_says_aloud_can_be_read_out(company: dict[str, Person]) -> None:
    for phrase in [*suggested(), "Who is in the Field Services team?", "What about task 1041?", "Good morning"]:
        body = {"message": phrase, "version": 0, "speaking": True}
        text = answer_of(read_events(await company["Morgan"].post("/admin/assistant/try", json=body)))
        assert 0 < len(text) <= 450, (phrase, text)
        assert not re.search(r"[*_`|\[\]]|\]\(|/tasks/|^#|\n", text), (phrase, text)
