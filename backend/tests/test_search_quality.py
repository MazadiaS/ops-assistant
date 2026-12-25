"""Does the search find what people ask for? Measured with the documents of the invented company and the real model.

Every question comes with words from the passage that answers it. The questions are written the way
people ask, not the way the documents are written. The numbers appear in the output of the test.

And does it notice when the documents say nothing about something? For that there are questions that no
document answers. The two groups overlap, so the limit in app/services/embeddings.py can only be a good
guess: people and the assistant always get to see the passages, with a word of warning.
"""

import re
import sys
from pathlib import Path

import pytest

from app.core.db import user_session
from app.demo import data
from app.models import DocumentKind
from app.schemas.knowledge import Audience
from app.services import knowledge_service, rag_service
from app.services.storage import get_storage
from tests.conftest import Person

pytestmark = pytest.mark.model

QUESTIONS = {
    # Accounts
    "How do we unlock an account?": "Unlock the account and ask the person to sign in",
    "Somebody is locked out, what do I do?": "Unlock the account and ask the person to sign in",
    "Can I send a new password by email?": "Never send a password by email",
    "How do I know that the caller is who they say?": "call back on the number we have on file",
    "How long does a temporary password have to be?": "at least 14 characters",
    "The account locks again after an hour": "an old device or phone still uses the previous password",
    "She lost her phone and cannot confirm the sign-in": "A lost phone needs a new enrollment",
    # Printers
    "The printer says offline": "Is the printer on, without a paper jam",
    "Nobody in the office can print": "Restart the printer and wait two minutes",
    "How do I clear a stuck print queue?": "stop the print spooler",
    "When do we send a technician for a printer?": "Send field services when the network page does not print",
    # VPN
    "VPN connects but there are no files": "The drive was mapped before the VPN was up",
    "VPN says certificate expired": "The client was not updated for months",
    "VPN drops every few minutes in a hotel": "Weak Wi-Fi or a hotel network",
    # Priorities
    "What makes a ticket urgent?": "a whole site or a central system is down",
    "How fast do we have to answer a high ticket on Managed Core?": "| Managed Core | 2 hours | 8 hours",
    "Who may lower a priority?": "Lowering one needs the agreement of the client",
    "Does the automatic confirmation count as a response?": "The automatic confirmation does not count",
    # After hours
    "When is the service desk open?": "Monday to Friday from 7:00 to 19:00",
    "What do we charge for a call at night?": "$185 per started hour",
    "Can I swap my on-call week?": "Swaps are fine if both agree",
    "I worked until 3 in the morning, when do I start tomorrow?": "eleven hours after the last call",
    # Onboarding and offboarding
    "What do we do before a new client starts?": "Kick-off call: contacts, opening hours",
    "Where do we store credentials from the old provider?": "store them in the password vault",
    "Somebody quits, what happens to their mailbox?": "Keep the mailbox for 12 months",
    "An employee was fired today": "If somebody was dismissed, do step 1 and 2 at once",
    "Who collects the laptop when an employee leaves?": "Collect the laptop, phone and keys",
    # Phishing
    "A user clicked on a link in a strange email": "Reset the password and end all sessions",
    "Someone got a suspicious mail but did not open it": "forward the email as an attachment",
    "They paid a fake invoice": "Call the client's bank within the hour",
    # Backups
    "How long do we keep backups?": "kept for 30 days",
    "Are laptops backed up?": "Laptops: not backed up",
    "The backup failed two nights in a row": "Two in a row are **high**",
    "How do I get a deleted file back?": "Restore next to the original",
    # Laptops
    "What gets installed on a new laptop?": "Install monitoring, antivirus, office apps",
    "How much notice do we need for a new laptop?": "less than three business days' notice",
    "Where does the disk encryption key go?": "Store the recovery key in the vault",
    # One client
    "When may I restart the server at Harbor Dental?": "No restarts during opening hours",
    "Who has the key to the server room at Harbor Dental?": "Carla Nunes has the key",
    "Where can I park at Harbor Dental?": "behind the building",
}
FOR_MANAGERS = {
    "When do contracts renew?": "Contracts run for 12 months",
    "How much can we raise prices?": "Prices rise by at most 5 percent",
    "What discount is there for three years?": "3 percent for two years, 5 percent for three",
}

NOT_COVERED = (
    "pizza",
    "What is the weather like tomorrow?",
    "How do I bake bread?",
    "What is our parental leave policy?",
    "How do I file my taxes?",
    "Kubernetes ingress controller",
    "SAP transaction code for goods receipt",
    "Can I get a company car?",
    "How is my salary calculated?",
    "Who won the football game?",
    "marketing plan for the next quarter",
    "The coffee machine is broken",
    "gym membership discount",
    "What is blockchain?",
    "xyzzy",
    "train schedule to Boston",
    "How do I submit an expense report?",
    "pension plan",
    "health insurance for my family",
    "How do I book a meeting room?",
    "recipe for pancakes",
    "Is there a holiday party?",
    "dress code",
    "How many vacation days do I have?",
    "Where can I find the company logo?",
    "How do I write a unit test in Java?",
    "What is the capital of France?",
    "parking permit for the garage in the city",
    "How do I hire an intern?",
    "quarterly tax return deadline",
    "Salesforce integration",
    "How do I descale the espresso machine?",
    "business cards",
    "translation services",
    "Zoom webinar settings",
    "How do I change my bank account for payroll?",
    "fire drill",
    "bicycle repair",
    "What is the meaning of life?",
    "stock options",
)


async def fill(boss: Person) -> None:
    folder = Path(data.__file__).parent / "documents"
    for file_name, title, kind, audience in data.DOCUMENTS:
        wanted = Audience(min_role=audience.get("min_role", "support"))
        content = (folder / file_name).read_bytes()
        async with user_session(boss.actor) as db:
            document = await knowledge_service.upload(
                db, boss.actor, file_name, content, title, DocumentKind(kind), wanted
            )
        await knowledge_service.process(document.id)


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", text)


async def ranks(person: Person, questions: dict[str, str]) -> dict[str, int | None]:
    """At which place the passage with the answer comes, counted from 1."""
    found: dict[str, int | None] = {}
    async with user_session(person.actor) as db:
        for question, expected in questions.items():
            hits = await rag_service.search(db, person.actor, question)
            places = [place for place, hit in enumerate(hits, 1) if plain(expected) in plain(hit.text)]
            found[question] = places[0] if places else None
    return found


async def test_people_find_what_they_ask_for(morgan: Person, dana: Person, capsys: pytest.CaptureFixture[str]) -> None:
    get_storage.cache_clear()
    await fill(morgan)
    found = await ranks(dana, QUESTIONS) | await ranks(morgan, FOR_MANAGERS)

    def among_the_first(places: int) -> float:
        return sum(place is not None and place <= places for place in found.values()) / len(found)

    table = "\n".join(f"{place or '-':>4}  {question}" for question, place in found.items())
    shares = ", ".join(f"{among_the_first(places):.0%} among the first {places}" for places in (1, 3, 5, 12))
    with capsys.disabled():
        sys.stdout.write(f"\nsearch quality, {len(found)} questions: {shares}\n")
    assert await ranks(dana, FOR_MANAGERS) == dict.fromkeys(FOR_MANAGERS), "not for people in support"
    # The assistant reads all passages that the search returns, 12 at most.
    assert None not in found.values(), table
    assert among_the_first(5) >= 0.9, table


async def test_it_notices_when_nothing_fits(morgan: Person, capsys: pytest.CaptureFixture[str]) -> None:
    get_storage.cache_clear()
    await fill(morgan)
    warned: dict[str, bool] = {}
    async with user_session(morgan.actor) as db:
        for question in (*QUESTIONS, *FOR_MANAGERS, *NOT_COVERED):
            warned[question] = not any(hit.fits for hit in await rag_service.search(db, morgan.actor, question))
    answered = [*QUESTIONS, *FOR_MANAGERS]
    wrong = [question for question in answered if warned[question]]
    missed = [question for question in NOT_COVERED if not warned[question]]
    with capsys.disabled():
        sys.stdout.write(
            f"\n“nothing fits”: said {len(wrong)} times too often for {len(answered)} questions with an answer, "
            f"and {len(missed)} times too seldom for {len(NOT_COVERED)} without one\n"
        )
    assert len(wrong) <= 5, wrong
    assert len(missed) <= 6, missed
