"""The knowledge base: from a file to a passage that the assistant can quote, and only for those who may read it."""

import asyncio
import hashlib
import json
import math
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx2 as httpx
import pytest
from arq import Retry
from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.core.db import system_session, user_session
from app.core.redis import get_redis
from app.models import EMBEDDING_DIMENSIONS, Client, DocumentChunk, DocumentStatus, KnowledgeDocument, Team
from app.services import knowledge_service, rag_service
from app.services.embeddings import LocalEmbedder
from app.services.storage import FileMissingError, get_storage
from tests import samples
from tests.conftest import Person
from tests.helpers import ScriptedModel, last, read_events, refusal, uses

RunJobs = Callable[[], Awaitable[int]]


class WordEmbedder:
    """Counts words. Enough to test everything around it without loading a model."""

    name = "test-words"
    max_tokens = 512
    similar_from: float | None = None

    def count_tokens(self, text: str) -> int:
        return len(re.findall(r"\w+", text))

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIMENSIONS
        for word in re.findall(r"\w+", text.lower()):
            vector[int(hashlib.md5(word.encode()).hexdigest(), 16) % EMBEDDING_DIMENSIONS] += 1
        length = math.sqrt(sum(value * value for value in vector)) or 1
        return [value / length for value in vector]


@pytest.fixture(autouse=True)
def plain_setup(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> Iterator[None]:
    if "model" not in request.keywords:
        embedder = WordEmbedder()
        monkeypatch.setattr(knowledge_service, "get_embedder", lambda: embedder)
        monkeypatch.setattr(rag_service, "get_embedder", lambda: embedder)
    get_storage.cache_clear()
    yield
    get_storage.cache_clear()


async def upload(person: Person, name: str, data: bytes, **values: Any) -> httpx.Response:
    return await person.post("/knowledge", files={"file": (name, data)}, data=values)


async def add(person: Person, run_jobs: RunJobs, name: str, data: bytes, **values: Any) -> dict[str, Any]:
    response = await upload(person, name, data, **values)
    assert response.status_code == 202, response.text
    await run_jobs()
    document = (await person.get(f"/knowledge/{response.json()['id']}")).json()
    assert document["status"] == "ready", document
    return document


async def stored(document: dict[str, Any]) -> KnowledgeDocument:
    async with system_session("test") as db:
        return await db.get_one(KnowledgeDocument, UUID(document["id"]))


async def change(document: dict[str, Any], **values: Any) -> None:
    async with system_session("test: time passes") as db:
        await db.execute(update(KnowledgeDocument).where(KnowledgeDocument.id == UUID(document["id"])).values(**values))
        await db.commit()


# --- The whole way -----------------------------------------------------------


async def test_upload_read_search_download_delete(
    priya: Person, dana: Person, run_jobs: RunJobs, anonymous: httpx.AsyncClient
) -> None:
    data = samples.pdf()
    uploaded = await upload(priya, "../Agreement “final”.pdf", data, kind="policy")
    assert uploaded.status_code == 202, uploaded.text
    assert (uploaded.json()["status"], uploaded.json()["title"]) == ("queued", "Agreement “final”")
    await run_jobs()

    path = f"/knowledge/{uploaded.json()['id']}"
    document = (await dana.get(path)).json()
    assert (document["status"], document["page_count"], document["kind"]) == ("ready", 3, "policy")
    assert (document["uploaded_by"]["full_name"], document["can_manage"]) == ("Priya Raman", False)
    assert [passage["page"] for passage in document["passages"]] == [1, 2, 3]
    [news] = (await priya.get("/notifications")).json()["items"]
    assert (news["title"], news["link"]) == ("“Agreement “final”” is ready", path)

    hits = (await dana.get("/knowledge/search", params={"q": "ninety days notice"})).json()
    assert (hits[0]["title"], hits[0]["page"]) == ("Agreement “final”", 2)

    link = (await dana.get(f"{path}/download")).json()["url"]
    file = await anonymous.get(link)
    assert file.content == data
    assert file.headers["content-disposition"].startswith("attachment")
    assert file.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in file.headers["content-security-policy"]
    assert (await anonymous.get(link[:-3] + "abc")).status_code == 404

    key = (await stored(document)).storage_key
    assert (await dana.delete(path)).status_code == 403
    assert (await priya.delete(path)).status_code == 204
    with pytest.raises(FileNotFoundError):
        get_storage().path(key).read_bytes()  # type: ignore[attr-defined]
    async with system_session("test") as db:
        assert await db.scalar(select(func.count()).select_from(DocumentChunk)) == 0
    assert (await dana.get("/knowledge/search", params={"q": "ninety days notice"})).json() == []


async def test_an_article_written_in_the_browser(
    priya: Person, dana: Person, run_jobs: RunJobs, model: ScriptedModel
) -> None:
    body = {
        "title": "Guest Wi-Fi",
        "text": "## Password\nIt changes on the first Monday of the month.",
        "kind": "guide",
    }
    assert (await dana.post("/knowledge/articles", json=body)).status_code == 403
    article = (await priya.post("/knowledge/articles", json=body)).json()
    await run_jobs()

    # And the assistant can answer from it, with a link to the very passage.
    model.will(uses(("search_knowledge_base", {"query": "guest wifi password"})), "On the first Monday.")
    events = read_events(await dana.post("/chat", json={"message": "When does the guest password change?"}))
    [link] = last(events, "tool.finished")["call"]["links"]
    assert link["label"] == "Guest Wi-Fi"
    assert link["href"].startswith(f"/knowledge/{article['id']}?passage=")
    result = json.loads(model.requests[-1].turns[-1].results[0].output)  # type: ignore[union-attr]
    assert "first Monday" in result["passages"][0]["text"]


async def test_an_article_is_changed_where_it_was_written(
    priya: Person, dana: Person, renee: Person, morgan: Person, run_jobs: RunJobs
) -> None:
    body = {"title": "Guest Wi-Fi", "text": "The password changes every Monday.\n\n- Ask Carla", "kind": "guide"}
    article = (await priya.post("/knowledge/articles", json=body)).json()
    await run_jobs()
    path = f"/knowledge/{article['id']}"
    assert (await priya.get(path)).json()["can_edit_text"] is True
    assert (await dana.get(path)).json()["can_edit_text"] is False
    assert (await dana.get(f"{path}/text")).status_code == 403

    opened = (await priya.get(f"{path}/text")).json()
    assert (opened["title"], opened["text"]) == (body["title"], body["text"]), "without the heading that we add"
    old_file = (await stored(article)).storage_key

    async def found(query: str) -> list[str]:
        hits = (await dana.get("/knowledge/search", params={"q": query})).json()
        return [f"{hit['title']}: {hit['text']}" for hit in hits]

    new = {"title": "Wi-Fi for guests", "text": "The password changes every Friday.", "basis": opened["basis"]}
    changed = await priya.put(f"{path}/text", json=new)
    assert (changed.status_code, changed.json()["status"], changed.json()["title"]) == (202, "queued", new["title"])
    assert "Monday" in (await found("password"))[0], "the old text is there until the new one has been read"
    await run_jobs()
    assert (await priya.get(path)).json()["status"] == "ready"
    [hit] = await found("password")
    assert hit.startswith("Wi-Fi for guests: ") and "every Friday" in hit
    assert (await stored(article)).file_name == "Wi-Fi for guests.md"
    storage = get_storage()
    assert (await storage.get((await stored(article)).storage_key)).decode() == f"# {new['title']}\n\n{new['text']}\n"
    with pytest.raises(FileMissingError):
        await storage.get(old_file)
    [latest, *_] = (await priya.get("/activity", params={"about": "documents"})).json()["items"]
    assert latest["summary"] == "Changed “Wi-Fi for guests”: the text"

    # Somebody else had opened the old text, and saves now.
    late = await morgan.put(f"{path}/text", json={**new, "text": "The password never changes."})
    assert refusal(late) == (409, "overtaken")
    # The same once more, because the answer to the first attempt got lost: it is there already.
    assert (await priya.put(f"{path}/text", json=new)).json()["status"] == "ready"
    # Saving without having changed anything does nothing.
    again = (await priya.get(f"{path}/text")).json()
    assert (await priya.put(f"{path}/text", json=again)).json()["status"] == "ready"
    assert (await priya.put(f"{path}/text", json={**again, "text": " "})).status_code == 422
    assert (await renee.put(f"{path}/text", json=again)).status_code == 403


async def test_an_article_with_another_title(priya: Person, morgan: Person, run_jobs: RunJobs) -> None:
    """Its file begins with the title, and its passages are found by it."""
    body = {"title": "Guest Wi-Fi", "text": "## Password\nIt changes every Monday."}
    article = (await priya.post("/knowledge/articles", json=body)).json()
    await run_jobs()
    path = f"/knowledge/{article['id']}"
    opened, former = (await morgan.get(f"{path}/text")).json(), await stored(article)

    renamed = (await priya.patch(path, json={"title": "Visitors"})).json()
    assert (renamed["title"], renamed["file_name"], renamed["status"]) == ("Visitors", "Visitors.md", "queued")
    await run_jobs()
    [passage] = (await priya.get(path)).json()["passages"]
    assert passage["heading"].startswith("Visitors")
    now = (await priya.get(f"{path}/text")).json()
    assert (now["title"], now["text"]) == ("Visitors", body["text"]), "the old title has not become a part of the text"
    with pytest.raises(FileMissingError):
        await get_storage().get(former.storage_key)

    late = await morgan.put(f"{path}/text", json={**opened, "text": "It never changes."})
    assert refusal(late) == (409, "overtaken"), "it would get its old title back, and Morgan does not know that"


async def test_a_text_from_somewhere_else_keeps_its_beginning(priya: Person, run_jobs: RunJobs) -> None:
    file = ("handbook.md", b"# How we work\n\nWe answer within an hour.\n")
    manual = await add(priya, run_jobs, *file, title="House rules")
    path = f"/knowledge/{manual['id']}"
    opened = (await priya.get(f"{path}/text")).json()
    assert (opened["title"], opened["text"]) == ("House rules", "# How we work\n\nWe answer within an hour.")
    new = {**opened, "title": "Rules", "text": "# How we work\n\nWe answer within a day."}
    await priya.put(f"{path}/text", json=new)
    await run_jobs()
    saved = await stored(manual)
    assert (await get_storage().get(saved.storage_key)).decode() == f"{new['text']}\n", "it has one heading, not two"
    assert (saved.title, saved.file_name) == ("Rules", "handbook.md")

    # Another title is no other file, but its passages are found by it.
    renamed = (await priya.patch(path, json={"title": "Service hours"})).json()
    assert (renamed["status"], renamed["file_name"]) == ("queued", "handbook.md")
    assert (await stored(manual)).storage_key == saved.storage_key
    await run_jobs()
    assert (await priya.get(path)).json()["status"] == "ready"


@pytest.mark.parametrize(
    ("title", "file_name"),
    [("AC/DC adapters", "AC-DC adapters.md"), ("Open/", "Open-.md"), ("C:\\Temp", "C:-Temp.md"), ("v2.0", "v2.0.md")],
)
async def test_a_title_is_not_a_path(priya: Person, title: str, file_name: str) -> None:
    article = await priya.post("/knowledge/articles", json={"title": title, "text": "All of it."})
    assert article.status_code == 202, article.text
    assert (article.json()["title"], article.json()["file_name"]) == (title, file_name)


async def test_somebody_who_is_no_manager_anymore(priya: Person, morgan: Person) -> None:
    """The document still carries their name. But they would only be refused, so nothing is offered."""
    article = (await priya.post("/knowledge/articles", json={"title": "Codes", "text": "One"})).json()
    path = f"/knowledge/{article['id']}"
    assert (article["can_manage"], article["can_edit_text"]) == (True, True)
    assert (await morgan.patch(f"/admin/people/{priya.id}", json={"role": "support"})).status_code == 200
    document = (await priya.get(path)).json()
    assert (document["can_manage"], document["can_edit_text"]) == (False, False)
    assert (await priya.patch(path, json={"title": "Mine"})).status_code == 403


async def test_a_deletion_that_comes_late(priya: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    """Written, changed, and changed back, while the storage could delete nothing."""
    article = (await priya.post("/knowledge/articles", json={"title": "Codes", "text": "One"})).json()
    path, storage = f"/knowledge/{article['id']}/text", get_storage()
    overdue = []

    async def unreachable(key: str) -> None:
        overdue.append(key)
        raise ConnectionError

    with monkeypatch.context() as down:
        down.setattr(storage, "delete", unreachable)
        for text in ("Two", "One"):
            opened = (await priya.get(path)).json()
            assert (await priya.put(path, json={**opened, "text": text})).status_code == 202
    assert len(overdue) == 2
    for key in overdue:
        await storage.delete(key)
    assert (await priya.get(path)).json()["text"] == "One"


async def test_which_files_are_changed_here(priya: Person, run_jobs: RunJobs) -> None:
    text = await add(priya, run_jobs, "door codes.txt", b"\xef\xbb\xbfThe code is in the vault.")
    path = f"/knowledge/{text['id']}/text"
    opened = (await priya.get(path)).json()
    assert (opened["title"], opened["text"]) == ("door codes", "The code is in the vault.")
    await priya.put(path, json={**opened, "text": "Ask Morgan."})
    await run_jobs()
    assert (await priya.get(path)).json()["text"] == "Ask Morgan."
    saved = await stored(text)
    assert saved.file_name == "door codes.txt", "it is not an article, only a text"
    assert await get_storage().get(saved.storage_key) == b"Ask Morgan.\n", "and so it has no title in it"

    printed = await add(priya, run_jobs, "agreement.pdf", samples.pdf())
    assert printed["can_edit_text"] is False
    assert (await priya.get(f"/knowledge/{printed['id']}/text")).status_code == 422
    put = await priya.put(f"/knowledge/{printed['id']}/text", json={"title": "A", "text": "B", "basis": ""})
    assert put.status_code == 422


async def test_a_text_that_is_changed_while_it_is_being_read(
    priya: Person, run_jobs: RunJobs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whatever a worker still finds out about the old text must not end up under the new one."""
    body = {"title": "Guest Wi-Fi", "text": "The password changes every Monday."}
    article = (await priya.post("/knowledge/articles", json=body)).json()
    path, key = f"/knowledge/{article['id']}", UUID(article["id"])
    basis = (await priya.get(f"{path}/text")).json()["basis"]
    really_read = knowledge_service._read

    async def overtaken(document: KnowledgeDocument) -> Any:
        read = await really_read(document)
        new = {"title": body["title"], "text": "The password changes every Friday.", "basis": basis}
        assert (await priya.put(f"{path}/text", json=new)).status_code == 202
        return read

    with monkeypatch.context() as slow:
        slow.setattr(knowledge_service, "_read", overtaken)
        await knowledge_service.process(key)
    assert (await priya.get(path)).json()["status"] == "queued", "the new text still has to be read"
    await run_jobs()
    [passage] = (await priya.get(path)).json()["passages"]
    assert "Friday" in passage["text"]


async def test_the_search_says_when_nothing_fits(
    priya: Person, dana: Person, run_jobs: RunJobs, model: ScriptedModel, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(WordEmbedder, "similar_from", 0.5)
    await add(priya, run_jobs, "gate.txt", b"The gate code changes every Monday.")
    await add(priya, run_jobs, "error.txt", b"Error 0x80070005 means that access is denied. Sign in again as admin.")

    async def fits(query: str) -> dict[str, bool]:
        hits = (await dana.get("/knowledge/search", params={"q": query})).json()
        return {hit["title"]: hit["fits"] for hit in hits}

    assert (await fits("the gate code changes"))["gate"] is True, "it means the same"
    assert (await fits("0x80070005"))["error"] is True, "it has every word, whatever it means"
    assert set((await fits("code for the coffee machine")).values()) == {False}

    model.will(uses(("search_knowledge_base", {"query": "code for the coffee machine"})), "Nothing about that.")
    events = read_events(await dana.post("/chat", json={"message": "Which code has the coffee machine?"}))
    assert last(events, "tool.finished")["call"]["summary"] == "Nothing that fits well"
    result = json.loads(model.requests[-1].turns[-1].results[0].output)  # type: ignore[union-attr]
    assert "does not cover it" in result["note"] and len(result["passages"]) == 2


# --- Who may read what -------------------------------------------------------


async def test_documents_are_only_found_by_those_who_may_read_them(
    dana: Person,
    renee: Person,
    priya: Person,
    morgan: Person,
    desk: Team,
    harbor: Client,
    bluepeak: Client,
    run_jobs: RunJobs,
    model: ScriptedModel,
) -> None:
    texts = {
        "everybody": {},
        "desk": {"team_id": str(desk.id)},
        "managers": {"min_role": "manager"},
        "administrators": {"min_role": "admin"},
        "harbor": {"client_id": str(harbor.id)},
        "bluepeak": {"client_id": str(bluepeak.id)},
    }
    ids = {}
    for name, audience in texts.items():
        text = f"The gate code of {name} changes every Monday.".encode()
        ids[name] = (await add(morgan, run_jobs, f"{name}.txt", text, **audience))["id"]
    expected = {
        "Dana": {"everybody", "desk", "harbor"},
        "Renee": {"everybody", "bluepeak"},
        "Priya": {"everybody", "desk", "managers", "harbor"},
        "Morgan": set(texts),
    }
    for person in (dana, renee, priya, morgan):
        mine = expected[person.user.full_name.split()[0]]
        listed = {row["title"] for row in (await person.get("/knowledge")).json()["items"]}
        found = {row["title"] for row in (await person.get("/knowledge/search", params={"q": "gate code"})).json()}
        assert listed == found == mine, person.user.full_name
        for name, document_id in ids.items():
            for path in (f"/knowledge/{document_id}", f"/knowledge/{document_id}/download"):
                assert (await person.get(path)).status_code == (200 if name in mine else 404), (name, path)
        # The database agrees, even if a condition were forgotten in the code.
        async with user_session(person.actor) as db:
            titles = set(await db.scalars(select(KnowledgeDocument.title)))
            passages = await db.scalar(select(func.count()).select_from(DocumentChunk))
        assert (titles, passages) == (mine, len(mine)), person.user.full_name
        # And so does the code, even if the database let everything through.
        async with system_session("test: without the policies") as db:
            hits = await rag_service.search(db, person.actor, "gate code")
        assert {hit.title for hit in hits} == mine, person.user.full_name

    # The assistant knows exactly as much as the person who asks.
    model.will(uses(("search_knowledge_base", {"query": "gate code"})), "It changes every Monday.")
    await renee.post("/chat", json={"message": "When does the gate code change?"})
    result = json.loads(model.requests[-1].turns[-1].results[0].output)  # type: ignore[union-attr]
    assert {passage["document"] for passage in result["passages"]} == {"everybody", "bluepeak"}


async def test_who_may_change_a_document(
    dana: Person, priya: Person, morgan: Person, field_team: Team, bluepeak: Client, run_jobs: RunJobs
) -> None:
    assert (await upload(dana, "a.txt", b"Hello there.")).status_code == 403
    document = await add(morgan, run_jobs, "rules.txt", b"Lock your screen.")
    path = f"/knowledge/{document['id']}"
    assert (await priya.patch(path, json={"title": "Mine"})).status_code == 403
    assert (await priya.post(f"{path}/reprocess")).status_code == 403
    own = await add(priya, run_jobs, "own.txt", b"Greet the client.")
    path = f"/knowledge/{own['id']}"
    refused = [
        ({"min_role": "admin"}, 422),
        ({"team_id": str(field_team.id)}, 422),
        ({"client_id": str(bluepeak.id)}, 404),
        ({"title": None}, 422),
    ]
    for body, status in refused:
        assert (await priya.patch(path, json=body)).status_code == status, body
    changed = await priya.patch(path, json={"min_role": "manager", "title": "Greetings"})
    assert (changed.json()["title"], changed.json()["min_role"]) == ("Greetings", "manager")
    assert (await dana.get(path)).status_code == 404
    log = (await morgan.get("/activity")).json()["items"]
    assert log[0]["summary"] == "Changed “Greetings”: title, who can read it"


async def test_somebody_who_leaves_the_team_keeps_only_their_own_documents(
    priya: Person, morgan: Person, field_team: Team, desk: Team, run_jobs: RunJobs
) -> None:
    await add(priya, run_jobs, "own.txt", b"The first text.", team_id=str(desk.id))
    await add(morgan, run_jobs, "other.txt", b"The second text.", team_id=str(desk.id))
    await morgan.patch(f"/admin/people/{priya.id}", json={"team_ids": [str(field_team.id)]})
    assert [row["title"] for row in (await priya.get("/knowledge")).json()["items"]] == ["own"]


# --- Uploading ---------------------------------------------------------------


async def test_uploads_are_checked(priya: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    assert refusal(await upload(priya, "run.exe", b"MZ")) == (422, "unsupported_file")
    assert refusal(await upload(priya, "page.pdf", b"<html>")) == (422, "unsupported_file")
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    just_over = await upload(priya, "big.txt", b"a" * (1024 * 1024 + 1))
    assert just_over.status_code == 413
    assert just_over.json()["error"]["message"] == "Files can be at most 1 MB."
    assert (await upload(priya, "big.txt", b"a" * (3 * 1024 * 1024))).status_code == 413
    assert (await priya.post("/tasks", content=b"x" * (1024 * 1024 + 1))).status_code == 413


async def test_nothing_is_taken_in_from_somebody_who_may_not_upload(
    anonymous: httpx.AsyncClient, dana: Person, priya: Person
) -> None:
    taken = 0

    async def file() -> AsyncIterator[bytes]:
        nonlocal taken
        head = '--x\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\n'
        for part in (head.encode(), b"Some text.", b"\r\n--x--\r\n"):
            taken += 1
            yield part

    form = {"content-type": "multipart/form-data; boundary=x"}
    stranger = await anonymous.post("/api/v1/knowledge", content=file(), headers=form)
    assert refusal(stranger) == (401, "unauthorized")
    expired = await anonymous.post(
        "/api/v1/knowledge", content=file(), headers=form | {"authorization": "Bearer something"}
    )
    assert refusal(expired) == (401, "unauthorized")
    assert refusal(await dana.post("/knowledge", content=file(), headers=form)) == (403, "forbidden")
    assert taken == 0
    assert (await priya.post("/knowledge", content=file(), headers=form)).status_code == 202
    assert taken == 3


async def test_a_large_body_without_a_declared_length_is_stopped(
    server_url: str, priya: Person, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    sent = 0

    async def endless() -> AsyncIterator[bytes]:
        nonlocal sent
        yield b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\n'
        for _ in range(400):
            sent += 65536
            yield b"a" * 65536

    headers = {**priya.headers, "Content-Type": "multipart/form-data; boundary=b"}
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post(f"{server_url}/api/v1/knowledge", content=endless(), headers=headers)
            assert response.status_code == 413, response.text
        except httpx.TransportError:
            pass  # the server hung up while we were still sending
    assert sent < 25 * 1024 * 1024


async def test_the_same_file_twice(
    priya: Person, morgan: Person, make_person: Any, field_team: Team, run_jobs: RunJobs
) -> None:
    data = samples.pdf()
    document = await add(priya, run_jobs, "msa.pdf", data, client_id="", min_role="manager")
    again = await upload(priya, "copy.pdf", data)
    assert refusal(again) == (409, "duplicate_document")
    assert again.json()["error"]["details"] == {"document_id": document["id"]}
    # Somebody who may not see the first one must not learn that it exists.
    hidden = await add(morgan, run_jobs, "salaries.txt", b"Everybody earns the same.", min_role="admin")
    assert (await upload(priya, "guess.txt", b"Everybody earns the same.")).status_code == 202
    assert (await priya.get(f"/knowledge/{hidden['id']}")).status_code == 404


async def test_a_double_click_stores_it_once(priya: Person) -> None:
    before = {path for path in get_settings().storage_local_path.rglob("*") if path.is_file()}
    data = samples.pdf([["Once."]])
    answers = await asyncio.gather(*(upload(priya, "msa.pdf", data) for _ in range(4)))
    assert sorted(answer.status_code for answer in answers) == [202, 409, 409, 409]
    after = {path for path in get_settings().storage_local_path.rglob("*") if path.is_file()}
    assert len(after - before) == 1


# --- Reading, in the background ----------------------------------------------


async def test_a_file_that_cannot_be_read_is_explained(priya: Person, run_jobs: RunJobs) -> None:
    uploaded = (await upload(priya, "scan.pdf", samples.pdf([[""]]))).json()
    await run_jobs()
    path = f"/knowledge/{uploaded['id']}"
    document = (await priya.get(path)).json()
    assert document["status"] == "failed"
    assert "scan" in document["error"]
    inbox = (await priya.get("/notifications")).json()["items"]
    assert inbox[0]["title"] == "“scan” could not be read"
    assert (await priya.post(f"{path}/reprocess")).json()["status"] == "queued"
    assert (await priya.post(f"{path}/reprocess")).status_code == 409


async def test_what_could_not_be_read_is_said(priya: Person, run_jobs: RunJobs) -> None:
    pages = [["The contract runs for two years."], [""], [""]]
    document = await add(priya, run_jobs, "half-scanned.pdf", samples.pdf(pages))
    assert document["page_count"] == 3
    assert document["warning"].startswith("2 pages have no text that can be read.")


async def test_lost_jobs_are_found_and_done_once(priya: Person, run_jobs: RunJobs) -> None:
    uploaded = (await upload(priya, "notes.txt", b"The gate code changes every Monday.")).json()
    await get_redis().flushdb()  # Redis lost the job
    await knowledge_service.queue_lost_documents()
    assert await run_jobs() == 0, "give the normal job time first"
    await change(uploaded, updated_at=datetime.now(UTC) - timedelta(minutes=5))
    await knowledge_service.queue_lost_documents()
    await knowledge_service.queue_lost_documents()
    assert await run_jobs() == 1, "a job that waits for its turn is not queued again every minute"
    await knowledge_service.process(UUID(uploaded["id"]))
    async with system_session("test") as db:
        assert await db.scalar(select(func.count()).select_from(DocumentChunk)) == 1


async def test_a_file_that_kills_its_worker(priya: Person, run_jobs: RunJobs, monkeypatch: pytest.MonkeyPatch) -> None:
    uploaded = (await upload(priya, "notes.txt", b"The gate code changes every Monday.")).json()
    key, path = UUID(uploaded["id"]), f"/knowledge/{uploaded['id']}"

    class _KilledError(BaseException):
        """Nothing can react to it, as if the process were gone."""

    async def dies(*_: Any) -> None:
        raise _KilledError

    with monkeypatch.context() as broken:
        broken.setattr(knowledge_service, "_read", dies)
        for attempt in (1, 2, 3):
            with pytest.raises(_KilledError):
                await knowledge_service.process(key)
            assert (await priya.get(path)).json()["status"] == "processing"
            assert await knowledge_service.process(key) is None, "somebody may still be working on it"
            assert (await stored(uploaded)).attempts == attempt
            await change(uploaded, updated_at=datetime.now(UTC) - timedelta(minutes=3))

    # Three workers have died of this file. The fourth does not even try.
    await knowledge_service.queue_lost_documents()
    await run_jobs()
    document = (await priya.get(path)).json()
    assert (document["status"], document["error"]) == (
        "failed",
        "Something went wrong while reading this file. Please try again.",
    )
    # Somebody presses the button, and everything starts from the beginning.
    await priya.post(f"{path}/reprocess")
    await run_jobs()
    assert (await priya.get(path)).json()["status"] == "ready"


async def test_a_worker_that_is_stopped_hands_the_file_over(
    priya: Person, run_jobs: RunJobs, monkeypatch: pytest.MonkeyPatch
) -> None:
    uploaded = (await upload(priya, "notes.txt", b"Some text.")).json()
    begun = asyncio.Event()

    async def slow(*_: Any) -> None:
        begun.set()
        await asyncio.Event().wait()

    with monkeypatch.context() as busy:
        busy.setattr(knowledge_service, "_read", slow)
        work = asyncio.create_task(knowledge_service.process(UUID(uploaded["id"])))
        await begun.wait()
        work.cancel()
        with pytest.raises(asyncio.CancelledError):
            await work
    document = await stored(uploaded)
    assert (document.status, document.attempts) == (DocumentStatus.QUEUED, 0), "it was not the fault of the file"
    await run_jobs()
    assert (await stored(uploaded)).status is DocumentStatus.READY


async def test_long_work_keeps_its_claim_until_the_time_is_up(priya: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    uploaded = (await upload(priya, "long.txt", b"Very much text.")).json()
    key = UUID(uploaded["id"])

    async def endless(*_: Any) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(knowledge_service, "_read", endless)
    monkeypatch.setattr(knowledge_service, "_LEASE", timedelta(seconds=0.4))
    monkeypatch.setattr(knowledge_service, "TIME_LIMIT_SECONDS", 1.2)
    work = asyncio.create_task(knowledge_service.process(key))
    for _ in range(4):
        await asyncio.sleep(0.25)
        assert await knowledge_service.process(key) is None, "another worker took it away"
    assert await work is None
    document = (await priya.get(f"/knowledge/{uploaded['id']}")).json()
    assert document["status"] == "failed"
    assert document["error"] == "Reading this file took too long. Split it into smaller files."


async def test_a_passing_problem_is_tried_again(priya: Person, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.worker import process_document

    uploaded = (await upload(priya, "notes.txt", b"Some text.")).json()

    async def broken(*_: Any) -> bytes:
        raise ConnectionError("storage is down")

    monkeypatch.setattr(get_storage(), "get", broken)
    for _ in range(2):
        with pytest.raises(Retry):
            await process_document({}, uploaded["id"])
        assert (await stored(uploaded)).status is DocumentStatus.QUEUED
    await process_document({}, uploaded["id"])
    assert (await stored(uploaded)).status is DocumentStatus.FAILED


async def test_a_file_is_deleted_even_if_the_storage_is_down_at_first(
    priya: Person, run_jobs: RunJobs, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core import redis as queue
    from app.worker import delete_file

    document = await add(priya, run_jobs, "a.txt", b"Some text.")
    key = (await stored(document)).storage_key
    path = get_storage().path(key)  # type: ignore[attr-defined]

    async def broken(_: str) -> None:
        raise ConnectionError("storage is down")

    with monkeypatch.context() as outage:
        outage.setattr(get_storage(), "delete", broken)
        assert (await priya.delete(f"/knowledge/{document['id']}")).status_code == 204
    assert path.exists()
    assert queue._queue is not None
    [job] = await queue._queue.queued_jobs()
    assert (job.function, list(job.args)) == ("delete_file", [key])
    await delete_file({"job_try": 1}, key)
    assert not path.exists()


# --- Searching ---------------------------------------------------------------


async def test_a_search_by_words_works_when_the_embeddings_do_not(
    priya: Person, run_jobs: RunJobs, monkeypatch: pytest.MonkeyPatch
) -> None:
    await add(priya, run_jobs, "msa.pdf", samples.pdf())

    def broken() -> Any:
        raise RuntimeError("no model")

    monkeypatch.setattr(rag_service, "get_embedder", broken)
    hits = (await priya.get("/knowledge/search", params={"q": "NX-7731-B"})).json()
    assert [hit["page"] for hit in hits] == [3]


HANDBOOK = """# Handbook of the service desk
## Opening hours
Our help desk answers the phone from 8 am to 6 pm on working days.
## Lost devices
If a phone or notebook is lost or stolen, tell the security desk within one hour. They will wipe it remotely.
## Backups
Copies of all servers are made every night and are kept for thirty-five days.
## Passwords
A password must have at least fourteen characters and is never shared.
## Invoices
Invoices are sent on the first of the month and are payable within thirty days. Reference scheme: HDK-2291.
## Visitors
Guests sign in at the front desk and are accompanied at all times.
"""


@pytest.mark.model
async def test_passages_are_found_by_meaning_and_by_exact_term(priya: Person, run_jobs: RunJobs) -> None:
    await add(priya, run_jobs, "handbook.md", HANDBOOK.encode())
    await add(priya, run_jobs, "msa.pdf", samples.pdf())
    questions = {
        "My laptop was stolen, what should I do?": "Lost devices",
        "When can I call for help?": "Opening hours",
        "How long do you keep a copy of our data?": "Backups",
        "By when do we have to pay a bill?": "Invoices",
        "HDK-2291": "Invoices",
        "How do we cancel the contract?": 2,
        "NX-7731-B": 3,
        "How fast do you react when everything is down?": 3,
    }
    missed = []
    async with user_session(priya.actor) as db:
        for question, expected in questions.items():
            top = (await rag_service.search(db, priya.actor, question))[:2]
            places = [(hit.heading or "").split(" › ")[-1] if hit.page is None else hit.page for hit in top]
            if expected not in places:
                missed.append((question, expected, places))
    assert not missed


@pytest.mark.model
def test_the_model_takes_only_the_processors_it_may_have(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "embedding_threads", 2)
    assert LocalEmbedder()._load().model.model.get_session_options().intra_op_num_threads == 2


@pytest.mark.model
async def test_a_few_readable_passages_are_found_among_thousands_of_others(
    morgan: Person, renee: Person, desk: Team, run_jobs: RunJobs
) -> None:
    """The vector index does not know who may read what. Its nearest hits can all belong to somebody else."""
    await add(morgan, run_jobs, "a.txt", b"The gate code changes every Monday.")
    other = await add(morgan, run_jobs, "b.txt", b"Something else.", team_id=str(desk.id))
    vector = await LocalEmbedder().embed_query("When does the gate code change?")
    async with system_session("test data") as db:
        await db.execute(
            DocumentChunk.__table__.insert(),  # type: ignore[attr-defined]
            [
                {
                    "id": UUID(int=n + 1),
                    "document_id": UUID(other["id"]),
                    "ordinal": n + 10,
                    "content": f"Noise {n}",
                    "embedding": [value + (n % 97) * 1e-5 for value in vector],
                    "embedding_model": LocalEmbedder().name,
                }
                for n in range(3000)
            ],
        )
        await db.commit()
    async with user_session(renee.actor) as db:
        hits = await rag_service.search(db, renee.actor, "When does the gate code change?")
    assert [hit.text for hit in hits] == ["The gate code changes every Monday."]
