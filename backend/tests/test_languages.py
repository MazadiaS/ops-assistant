"""Everybody reads what the application says in their own language, and people's own words stay as they are."""

import re
from datetime import date
from typing import Any

import httpx2 as httpx
import pytest

from app.core.config import get_settings
from app.core.language import (
    LANGUAGES,
    Language,
    Sentence,
    pack,
    patterns_with,
    preferred_language,
    reading_in,
    say,
    told,
    told_throughout,
    unpack,
)
from app.models import Client, Team
from app.services.speech.text import read_decision
from tests.conftest import PASSWORD, Person
from tests.helpers import ScriptedModel, last, read_events, uses
from tests.test_agent import ask, conversation_of, results_in
from tests.test_assistant import publish
from tests.test_auth import NEWCOMER, accept_url
from tests.test_live import connect, hears
from tests.test_voice import Call
from tests.test_voice import call as line_to  # noqa: F401 (a fixture)

RUSSIAN, UZBEK = {"Accept-Language": "ru"}, {"Accept-Language": "uz"}


def in_all(sentence: str) -> list[str]:
    assert isinstance(sentence, Sentence)
    return [sentence.in_(language) for language in LANGUAGES]


# --- Sentences ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("count", "russian"),
    [(0, "задач"), (1, "задача"), (2, "задачи"), (4, "задачи"), (5, "задач"), (11, "задач"), (12, "задач"),
     (21, "задача"), (24, "задачи"), (111, "задач"), (1_001, "задача")],
)  # fmt: skip
def test_numbers_choose_their_form(count: int, russian: str) -> None:
    english = "task" if count == 1 else "tasks"
    assert in_all(say("{count} task | {count} tasks", count=count)) == [
        f"{count} {english}",
        f"{count} {russian}",
        f"{count} ta vazifa",
    ]


def test_days() -> None:
    day = date(2026, 3, 3)
    assert in_all(say("due {day}", day=day)) == ["due Mar 3, 2026", "срок: 3 мар. 2026 г.", "muddati: 3-mart, 2026"]
    assert in_all(say("due {day:short}", day=day)) == ["due Mar 3", "срок: 3 мар.", "muddati: 3-mart"]
    # Without a word of its own there is nothing to translate but the day.
    assert in_all(say("{day:full}", day=day)) == [
        "Tue, Mar 3, 2026",
        "вт, 3 мар. 2026 г.",
        "seshanba, 3-mart, 2026",
    ]


def test_sentences_within_sentences() -> None:
    what = [say("priority {priority}", priority=say("urgent")), say("nobody assigned")]
    assert in_all(say("Changed task #{number}: {changes}", number=7, changes=what)) == [
        "Changed task #7: priority urgent, nobody assigned",
        "Изменена задача #7: приоритет: срочный, без исполнителя",
        "#7 vazifasi o‘zgartirildi: muhimligi: shoshilinch, mas’ulsiz",
    ]
    either = say("{priorities:or} priority", priorities=[say("urgent"), say("high"), say("low")])
    assert in_all(either) == [
        "urgent, high or low priority",
        "приоритет срочный, высокий или низкий",
        "muhimligi shoshilinch, yuqori yoki past",
    ]


def test_large_numbers() -> None:
    assert in_all(say("Please use at most {length:,} characters.", length=20_000)) == [
        "Please use at most 20,000 characters.",
        "Максимальная длина в символах: 20\u00a0000.",
        "Ko‘pi bilan 20\u00a0000 ta belgi yozing.",
    ]


def test_what_people_have_written_stays_as_it_is() -> None:
    """Even if it looks like one of our sentences, or like a place for a value."""
    title = "overdue {number} | {count} {{x}} 100%"
    assert in_all(say("Created task #{number}: {title}", number=1, title=title)) == [
        f"Created task #1: {title}",
        f"Создана задача #1: {title}",
        f"#1 vazifasi yaratildi: {title}",
    ]
    with reading_in("ru"):
        assert told("overdue") == "overdue", "a plain text is somebody's own"


def test_a_sentence_can_be_stored() -> None:
    sentence = say(
        "Changed task #{number}: {changes}",
        number=7,
        changes=[say("due {day}", day=date(2026, 3, 3)), say("client {name}", name="Harbor {x}")],
    )
    again = unpack(pack(sentence))
    assert in_all(again) == in_all(sentence)
    assert unpack(pack({"title": sentence, "link": None, "count": 3, "is": True})) == {
        "title": sentence,
        "link": None,
        "count": 3,
        "is": True,
    }


def test_a_sentence_of_a_former_version_stays_in_english() -> None:
    """Rather all in English than half of it, and never an error."""
    old = unpack({"text": "Task 7 went away", "pattern": "Task {number} went away", "values": {"number": 7}})
    assert in_all(old) == ["Task 7 went away"] * 3


def test_everything_inside_of_an_event_is_told() -> None:
    event = {"type": "x", "title": say("“{title}” is ready", title="VPN"), "many": [say("done"), "done"]}
    with reading_in("uz"):
        assert told_throughout(event) == {"type": "x", "title": "“VPN” tayyor", "many": ["bajarilgan", "done"]}
    assert told_throughout(event)["title"] == "“VPN” is ready"


@pytest.mark.parametrize(
    ("accepted", "language"),
    [
        (None, "en"),
        ("", "en"),
        ("ru", "ru"),
        ("uz-Latn-UZ,uz;q=0.9,en;q=0.5", "uz"),
        ("de-DE,de;q=0.9,ru;q=0.8,en;q=0.7", "ru"),
        ("en;q=0.1, ru;q=0.9", "ru"),
        ("ru;q=0, uz", "uz"),
        ("fr, de", "en"),
        ("ru;q=many", "en"),
        ("*", "en"),
    ],
)
def test_which_language_a_browser_wants(accepted: str | None, language: Language) -> None:
    assert preferred_language(accepted) == language


# --- Typed decisions ---------------------------------------------------------


@pytest.mark.parametrize(
    ("answer", "language", "decision"),
    [
        ("Да", "ru", True),
        ("да, создавай", "ru", True),
        ("Хорошо, давайте.", "ru", True),
        ("нет", "ru", False),
        ("Нет, не надо", "ru", False),
        ("да, но сделай срочной", "ru", None),
        # A Russian yes is one on every screen.
        ("да", "en", True),
        ("yes", "ru", True),
        ("Ha", "uz", True),
        ("ha, yarating", "uz", True),
        ("Xo‘p", "uz", True),
        ("yo‘q", "uz", False),
        ("Yo'q, kerak emas", "uz", False),
        ("ha, lekin shoshilinch qiling", "uz", None),
        # But "ha" is a laugh in English.
        ("ha", "en", None),
    ],
)
def test_yes_and_no(answer: str, language: Language, decision: bool | None) -> None:
    assert read_decision(answer, language) is decision


# --- Answers of the server ---------------------------------------------------


async def test_errors_are_in_the_language_of_the_page(dana: Person, anonymous: httpx.AsyncClient) -> None:
    async def message(headers: dict[str, str]) -> str:
        wrong = {"email": "dana@fernhollow.example", "password": "not this one"}
        return (await anonymous.post("/api/v1/auth/login", json=wrong, headers=headers)).json()["error"]["message"]

    assert await message({}) == "Wrong email or password."
    assert await message(RUSSIAN) == "Неверная почта или пароль."
    assert await message(UZBEK) == "Pochta yoki parol noto‘g‘ri."

    refused = await dana.post("/tasks", json={"priority": "x"}, headers=RUSSIAN)
    error = refused.json()["error"]
    assert refused.status_code == 422
    assert error["message"] == "Проверьте отмеченные поля."
    problems = {detail["field"]: detail["message"] for detail in error["details"]}
    assert problems["title"] == "Это нужно заполнить."
    lost = await dana.get("/tasks/by-number/999999", headers=UZBEK)
    assert lost.json()["error"]["message"] == "Bunday vazifa yo‘q yoki u boshqa jamoaga tegishli."
    assert (await dana.get("/nowhere", headers=RUSSIAN)).json()["error"]["message"] == "Не найдено."


async def test_the_same_entry_for_different_readers(dana: Person, morgan: Person, harbor: Client) -> None:
    """Dana works in Russian. Whoever reads about it later does so in their own language."""
    body = {"title": "Принтер не печатает", "client_id": str(harbor.id)}
    task = (await dana.post("/tasks", json=body, headers=RUSSIAN)).json()
    number, changes = task["number"], {"priority": "urgent", "due_on": "2026-03-03"}
    assert (await dana.patch(f"/tasks/{task['id']}", json=changes, headers=RUSSIAN)).status_code == 200

    async def read(headers: dict[str, str]) -> list[str]:
        response = await morgan.get("/activity", headers=headers)
        return [entry["summary"] for entry in response.json()["items"]][::-1]

    assert await read({}) == [
        f"Created task #{number} for Harbor Dental Group: Принтер не печатает",
        f"Changed task #{number}: priority urgent, due Mar 3",
    ]
    assert await read(RUSSIAN) == [
        f"Создана задача #{number} для Harbor Dental Group: Принтер не печатает",
        f"Изменена задача #{number}: приоритет: срочный, срок: 3 мар.",
    ]
    assert await read(UZBEK) == [
        f"Harbor Dental Group uchun #{number} vazifasi yaratildi: Принтер не печатает",
        f"#{number} vazifasi o‘zgartirildi: muhimligi: shoshilinch, muddati: 3-mart",
    ]


async def test_the_audit_log_is_searched_in_the_language_it_is_read_in(morgan: Person, desk: Team) -> None:
    invitation = {"email": "new@fernhollow.example", "role": "manager", "team_ids": [str(desk.id)]}
    await morgan.post("/admin/invitations", json=invitation)
    await morgan.patch("/admin/settings", json={"company_name": "Fernhollow"})

    async def found(search: str, headers: dict[str, str]) -> list[str]:
        response = await morgan.get("/admin/audit", params={"q": search}, headers=headers)
        assert response.status_code == 200, response.text
        return [entry["summary"] for entry in response.json()["items"]]

    invited = "Создано приглашение: new@fernhollow.example (менеджер)"
    assert await found("приглашение", RUSSIAN) == [invited]
    assert await found("new@", RUSSIAN) == [invited]
    # The English text is what is stored, so it is found everywhere.
    assert await found("invited", RUSSIAN) == [invited]
    assert await found("taklif", UZBEK) == ["Taklif qilindi: new@fernhollow.example (menejer)"]
    assert await found("sozlamalar", UZBEK) == ['Sozlamalar o‘zgartirildi: kompaniya nomi: "Fernhollow"']
    assert await found("приглашение", {}) == []


def test_only_whole_words_of_a_translation_are_searched() -> None:
    """Not the names of the values in between."""
    assert patterns_with("number", "ru") == []
    assert "Created task #{number}: {title}" in patterns_with("создана ЗАДАЧА", "ru")


async def test_a_notification_waits_for_its_reader(server_url: str, dana: Person, priya: Person) -> None:
    dana.headers |= UZBEK
    async with await connect(server_url, dana) as socket:
        task = (
            await priya.post("/tasks", json={"title": "Kabel", "assignee_id": str(dana.id)}, headers=RUSSIAN)
        ).json()
        event = await hears(socket, "notification.created")
        assert event["title"] == f"Priya Raman sizga #{task['number']} vazifasini berdi"
    listed = (await dana.get("/notifications", headers=RUSSIAN)).json()["items"]
    assert [entry["title"] for entry in listed] == [f"Priya Raman: вам назначена задача #{task['number']}"]
    assert listed[0]["body"] == "Kabel"


# --- The assistant -----------------------------------------------------------


async def test_the_model_works_in_english_and_the_card_is_translated(
    dana: Person, harbor: Client, model: ScriptedModel
) -> None:
    printer = {"title": "Принтер не печатает", "client": "Harbor", "priority": "high"}
    lookups = uses(("search_tasks", {"due": "overdue"}), ("get_client_info", {"client": "Zebra"}))
    model.will(lookups, uses(("create_task", printer)), "Готово.")

    async def send(path: str, body: dict[str, Any], headers: dict[str, str]) -> list[tuple[str, dict[str, Any]]]:
        return read_events(await dana.post(path, json=body, headers=headers))

    events = await send("/chat", {"message": "Заведи задачу про принтер"}, RUSSIAN)
    context = str(model.requests[0].turns)
    assert "They are typing, in Russian. Answer in Russian, unless" in context
    assert "open = открыта, in_progress = в работе" in context, "so that it writes no codes"
    assert "No client of this person's teams has this name." in results_in(model)[1], "the model reads English"

    parts = last(events, "message.completed")["message"]["parts"]
    card = next(part["call"] for part in parts if part["type"] == "tool")
    assert card["label"] == "Создать задачу «Принтер не печатает» для Harbor Dental Group"
    facts = {fact["label"]: fact["value"] for fact in card["preview"]}
    assert (facts["Клиент"], facts["Приоритет"], facts["Исполнитель"]) == (
        "Harbor Dental Group",
        "высокий",
        "пока не назначен",
    )

    # The same card in another language, as if they had switched in the meantime.
    conversation = events[0][1]["conversation"]["id"]
    history = (await dana.get(f"/chat/conversations/{conversation}", headers=UZBEK)).json()["messages"]
    calls = [part["call"] for message in history for part in message["parts"] if part["type"] == "tool"]
    assert [call["label"] for call in calls] == [
        "Vazifalarni qidirish: muddati o‘tgan",
        "Mijozni topish: Zebra",
        "Harbor Dental Group uchun “Принтер не печатает” vazifasini yaratish",
    ]
    assert [call["summary"] for call in calls[:2]] == ["0 ta vazifa", "“Zebra” degan mijoz yo‘q"]

    done = await send(f"/chat/actions/{card['id']}/decision", {"approved": True}, RUSSIAN)
    assert last(done, "tool.finished")["call"]["summary"].startswith("Создана задача #")


async def test_the_model_is_told_in_which_language_to_answer(dana: Person, model: ScriptedModel) -> None:
    """What it gets from us is in other languages than the question. A small model then answers in one of these."""

    async def context_of(message: str, conversation: str | None = None) -> tuple[str, str]:
        model.will("…")
        events = await ask(dana, message, conversation)
        contexts = re.findall(r"<ops_context>.*?</ops_context>", str(model.requests[-1].turns), re.DOTALL)
        return contexts[-1], conversation_of(events)

    # On a screen in English.
    context, conversation = await context_of("Jamoamda qaysi vazifalarning muddati o‘tgan?")
    assert "They are typing, in Uzbek. Answer in Uzbek, unless they ask for another language." in context
    assert "in_progress = bajarilmoqda" in context
    context, _ = await context_of("1022", conversation)
    assert "If it is nothing but a name or a number, answer in Uzbek." in context, "it goes on as before"
    context, _ = await context_of("And what is new at Harbor Dental?", conversation)
    assert "They are typing, in English." in context
    assert "bajarilmoqda" not in context
    context, _ = await context_of("Harbor Dental")
    assert "answer in English." in context

    dana.headers |= RUSSIAN
    context, _ = await context_of("Harbor Dental")
    assert "If it is nothing but a name or a number, answer in Russian." in context
    assert "in_progress = в работе" in context
    context, _ = await context_of("What is overdue in my team?")
    assert "They are typing, in English." in context
    assert "в работе" not in context


async def test_a_voice_that_knows_only_english(
    morgan: Person,
    dana: Person,
    model: ScriptedModel,
    monkeypatch: pytest.MonkeyPatch,
    line_to: Call,  # noqa: F811
) -> None:
    """The page can say so before somebody speaks to it, and the model does not write what the voice cannot read."""

    def use(service: str) -> None:
        for setting in ("voice_stt", "voice_tts"):
            monkeypatch.setattr(get_settings(), setting, service)

    async def status(headers: dict[str, str]) -> Any:
        return (await dana.get("/chat/status", headers=headers)).json()

    use("openai")
    in_russian = await status(RUSSIAN)
    assert in_russian["voice"]["only_english"] is False
    assert in_russian["voice"]["suggestions"] == in_russian["suggestions"]
    use("browser")
    limited = await status(RUSSIAN)
    assert limited["voice"]["only_english"] is True
    # Nobody should be told to say something that the voice cannot understand.
    assert limited["suggestions"][0] == "Что просрочено в моей команде?"
    assert limited["voice"]["suggestions"][0] == "What is overdue in my team?"
    await publish(morgan, suggestions=["Кто завтра работает?", "Who works tomorrow?"])
    assert (await status(RUSSIAN))["voice"]["suggestions"] == []
    assert len((await status({}))["voice"]["suggestions"]) == 2
    model.will("Good morning.")
    dana.headers |= RUSSIAN
    async with line_to(dana) as line:
        await line.send("text", text="Доброе утро")
        await line.until("run.finished")
    assert "They are speaking to you. Your voice knows only English, so answer in English." in str(model.requests[0])


async def test_a_typed_yes_in_their_own_language(dana: Person, harbor: Client, model: ScriptedModel) -> None:
    model.will(uses(("create_task", {"title": "Kabel", "client": "Harbor"})), "Tayyor.")
    first = read_events(await dana.post("/chat", json={"message": "Vazifa yarating"}, headers=UZBEK))
    conversation = first[0][1]["conversation"]["id"]
    body = {"message": "Ha, yarating", "conversation_id": conversation}
    events = read_events(await dana.post("/chat", json=body, headers=UZBEK))
    assert last(events, "tool.finished")["call"]["status"] == "succeeded"


async def test_suggestions_are_translated_until_somebody_writes_their_own(morgan: Person, dana: Person) -> None:
    async def shown(headers: dict[str, str]) -> list[str]:
        return (await dana.get("/chat/status", headers=headers)).json()["suggestions"]

    assert (await shown(RUSSIAN))[0] == "Что просрочено в моей команде?"
    # An administrator saves what they see in their own language, and adds something.
    read = (await morgan.get("/admin/assistant/0", headers=UZBEK)).json()["suggestions"]
    assert read[0] == "Jamoamda nimalarning muddati o‘tgan?"
    await publish(morgan, suggestions=[*read, "Ertaga kim ishlaydi?"])
    assert (await shown(RUSSIAN))[0] == "Что просрочено в моей команде?"
    assert (await shown({}))[0] == "What is overdue in my team?"
    assert (await shown(RUSSIAN))[-1] == "Ertaga kim ishlaydi?"


# --- The language of a person ------------------------------------------------


async def test_the_language_belongs_to_the_profile(dana: Person) -> None:
    assert (await dana.get("/auth/me")).json()["preferences"]["language"] is None
    changed = await dana.patch("/auth/me", json={"language": "uz"})
    assert changed.json()["preferences"]["language"] == "uz"
    # Something else that is saved leaves it alone.
    await dana.patch("/auth/me", json={"job_title": "Technician"})
    assert (await dana.get("/auth/me")).json()["preferences"]["language"] == "uz"
    assert (await dana.patch("/auth/me", json={"language": "fr"})).status_code == 422


async def test_a_language_chosen_before_signing_in_is_kept(dana: Person, anonymous: httpx.AsyncClient) -> None:
    async def sign_in(**more: Any) -> str | None:
        body = {"email": dana.user.email, "password": PASSWORD, **more}
        response = await anonymous.post("/api/v1/auth/login", json=body)
        assert response.status_code == 200, response.text
        return (await dana.get("/auth/me")).json()["preferences"]["language"]

    assert await sign_in() is None
    assert await sign_in(language="ru") == "ru"
    assert await sign_in() == "ru", "nobody has chosen another one"
    assert await sign_in(language="en") == "en"


async def test_an_invitation_is_accepted_in_a_language(
    morgan: Person, desk: Team, anonymous: httpx.AsyncClient
) -> None:
    body = {"email": "new@fernhollow.example", "team_ids": [str(desk.id)]}
    invited = (await morgan.post("/admin/invitations", json=body)).json()
    url = f"{accept_url(invited['link'])}/accept"
    accepted = await anonymous.post(url, json={**NEWCOMER, "language": "uz"})
    assert accepted.status_code == 201, accepted.text
    token = {"Authorization": f"Bearer {accepted.json()['access_token']}"}
    assert (await anonymous.get("/api/v1/auth/me", headers=token)).json()["preferences"]["language"] == "uz"
