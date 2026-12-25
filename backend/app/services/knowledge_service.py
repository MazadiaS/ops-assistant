"""The knowledge base: uploading, reading, listing and deleting documents."""

import asyncio
import hashlib
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, and_, delete, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.core.actor import SYSTEM, Actor, Role
from app.core.basis import basis_of, require_basis
from app.core.config import get_settings
from app.core.db import after_commit, commit, system_session
from app.core.errors import AppError, Conflict, Forbidden, InvalidInput, NotFound, PayloadTooLarge, reason
from app.core.language import say
from app.core.redis import enqueue, lost_job_id
from app.core.sse import finish_anyway
from app.models import DocumentChunk, DocumentKind, DocumentStatus, KnowledgeDocument
from app.schemas.common import Page
from app.schemas.knowledge import (
    LONGEST_ARTICLE,
    ArticleInput,
    ArticleOut,
    Audience,
    DocumentDetail,
    DocumentOut,
    DocumentUpdate,
    PassageOut,
)
from app.services import activity_service
from app.services.access import every_word, require_team, visible_documents
from app.services.chunking import Chunk, chunk_document
from app.services.client_service import get_client
from app.services.embeddings import get_embedder
from app.services.parsing import (
    CONTENT_TYPES,
    ParsedDocument,
    UnreadableFileError,
    clean_filename,
    decode_text,
    detect_kind,
    parse,
)
from app.services.storage import FileMissingError, document_key, get_storage

logger = logging.getLogger(__name__)

_MAX_CHUNKS = 5_000
# A worker says again and again that it is still busy with a document. Silent for this long, it has died.
_LEASE = timedelta(minutes=2)
_MAX_ATTEMPTS = 3
# On a slow server, the largest files take most of an hour, and longer if several arrive at once.
TIME_LIMIT_SECONDS = 3 * 60 * 60
_REFS = (
    joinedload(KnowledgeDocument.team),
    joinedload(KnowledgeDocument.client),
    joinedload(KnowledgeDocument.uploaded_by),
)


def document_link(document_id: UUID, passage: int | None = None) -> str:
    return f"/knowledge/{document_id}" + (f"?passage={passage}" if passage is not None else "")


# --- Reading -----------------------------------------------------------------


async def list_documents(
    db: AsyncSession,
    actor: Actor,
    *,
    search: str = "",
    kind: DocumentKind | None = None,
    client_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> Page[DocumentOut]:
    conditions = [visible_documents(actor)]
    conditions += every_word(search, KnowledgeDocument.title, KnowledgeDocument.file_name)
    if kind:
        conditions.append(KnowledgeDocument.kind == kind)
    if client_id:
        conditions.append(KnowledgeDocument.client_id == client_id)
    total = await db.scalar(select(func.count()).select_from(KnowledgeDocument).where(*conditions))
    rows = await db.scalars(
        select(KnowledgeDocument)
        .options(*_REFS)
        .where(*conditions)
        .order_by(KnowledgeDocument.title, KnowledgeDocument.id)
        .limit(limit)
        .offset(offset)
    )
    return Page(items=[_to_out(actor, row) for row in rows], total=total or 0)


# Plain text, whether it was written in the browser or somewhere else.
_WRITTEN = (CONTENT_TYPES[".md"], CONTENT_TYPES[".txt"])


def may_manage(actor: Actor, document: KnowledgeDocument) -> bool:
    """Somebody who has added documents as a manager need not be one anymore."""
    return actor.is_admin or (actor.at_least(Role.MANAGER) and document.uploaded_by_id == actor.user_id)


def _to_out(actor: Actor, document: KnowledgeDocument) -> DocumentOut:
    out = DocumentOut.model_validate(document)
    out.can_manage = may_manage(actor, document)
    out.can_edit_text = out.can_manage and document.content_type in _WRITTEN
    return out


async def find_document(db: AsyncSession, actor: Actor, document_id: UUID, *, lock: bool = False) -> KnowledgeDocument:
    statement = (
        select(KnowledgeDocument)
        .options(*_REFS)
        .where(KnowledgeDocument.id == document_id, visible_documents(actor))
        .execution_options(populate_existing=True)
    )
    if lock:
        statement = statement.with_for_update(of=KnowledgeDocument)
    document = await db.scalar(statement)
    if document is None:
        raise NotFound(say("This document does not exist, or you do not have access to it."))
    return document


async def read_document(db: AsyncSession, actor: Actor, document_id: UUID) -> DocumentDetail:
    """With its text, as the assistant sees it."""
    document = await find_document(db, actor, document_id)
    passages = await db.scalars(
        select(DocumentChunk).where(DocumentChunk.document_id == document.id).order_by(DocumentChunk.ordinal)
    )
    return DocumentDetail(
        **_to_out(actor, document).model_dump(),
        passages=[
            PassageOut(ordinal=chunk.ordinal, page=chunk.page_number, heading=chunk.heading, text=chunk.content)
            for chunk in passages
        ],
    )


# --- Uploading, changing and deleting ----------------------------------------


async def _check_audience(db: AsyncSession, actor: Actor, audience: Audience) -> None:
    if audience.team_id:
        require_team(actor, audience.team_id)
    if audience.client_id:
        await get_client(db, actor, audience.client_id)
    if audience.min_role and not actor.at_least(audience.min_role):
        raise InvalidInput(say("You cannot hide a document from yourself."), code="above_own_role")


async def upload(
    db: AsyncSession, actor: Actor, file_name: str, data: bytes, title: str, kind: DocumentKind, audience: Audience
) -> DocumentOut:
    settings = get_settings()
    if len(data) > settings.max_upload_bytes:
        raise PayloadTooLarge(say("Files can be at most {megabytes} MB.", megabytes=settings.max_upload_mb))
    name = clean_filename(file_name)
    try:
        file_kind = detect_kind(name, data)
    except UnreadableFileError as exc:
        raise InvalidInput(str(exc), code="unsupported_file") from exc
    await _check_audience(db, actor, audience)

    digest = hashlib.sha256(data).hexdigest()
    # The same file twice at the same moment, from an impatient double click: the second one waits here.
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(digest, 0))))
    twin = await db.scalar(
        select(KnowledgeDocument)
        .where(
            visible_documents(actor),
            KnowledgeDocument.sha256 == digest,
            KnowledgeDocument.status != DocumentStatus.FAILED,
        )
        .limit(1)
    )
    if twin:
        raise Conflict(
            say("This file is already in the knowledge base as “{title}”.", title=twin.title),
            code="duplicate_document",
            details={"document_id": str(twin.id)},
        )

    document_id = uuid4()
    document = KnowledgeDocument(
        id=document_id,
        title=title or name.rsplit(".", 1)[0],
        kind=kind,
        **audience.model_dump(),
        file_name=name,
        content_type=CONTENT_TYPES[file_kind],
        size_bytes=len(data),
        sha256=digest,
        storage_key=document_key(document_id),
        uploaded_by_id=actor.user_id,
    )
    storage = get_storage()
    await storage.put(document.storage_key, data, document.content_type)
    try:
        db.add(document)
        await db.flush()
        _record(
            db, actor, "document.uploaded", say("Added “{title}” to the knowledge base", title=document.title), document
        )
        _broadcast(db, document)
        after_commit(db, lambda: enqueue("process_document", str(document_id)))
        uploaded = _to_out(actor, await find_document(db, actor, document_id))
        await commit(db)
    except BaseException:
        await finish_anyway(_delete_file(document.storage_key))
        raise
    return uploaded


async def update_document(db: AsyncSession, actor: Actor, document_id: UUID, data: DocumentUpdate) -> DocumentOut:
    document = await find_document(db, actor, document_id, lock=True)
    _require_manager(actor, document)
    changes = data.model_dump(exclude_unset=True)
    for field in ("title", "kind", "min_role"):
        if field in changes and changes[field] is None:
            raise InvalidInput(say("The {field} cannot be empty.", field=_FIELDS[field]))
    await _check_audience(db, actor, Audience.model_validate({k: v for k, v in changes.items() if k in _AUDIENCE}))
    changed = [field for field, value in changes.items() if getattr(document, field) != value]
    if not changed:
        return _to_out(actor, document)
    content = None
    if "title" in changed:
        content = await _with_title(document, changes["title"])
        _rename(document, changes["title"])
        # Its passages are found by the title, too.
        _read_again(db, document)
    former_team = document.team_id
    for field in changed:
        setattr(document, field, changes[field])
    if document.team_id != former_team:
        activity_service.tell_team(db, former_team, "document.changed", id=document.id)
    async with _new_file(db, document, content) if content else nullcontext():
        what = list(
            dict.fromkeys(say("who can read it") if field in _AUDIENCE else _FIELDS[field] for field in changed)
        )
        _record(
            db, actor, "document.updated", say("Changed “{title}”: {what}", title=document.title, what=what), document
        )
        _broadcast(db, document)
        await db.flush()
        updated = _to_out(actor, await find_document(db, actor, document_id))
        await commit(db)
    return updated


_AUDIENCE = tuple(Audience.model_fields)
_FIELDS = {"title": say("title"), "kind": say("kind"), "min_role": say("role")}


def _require_manager(actor: Actor, document: KnowledgeDocument) -> None:
    if not may_manage(actor, document):
        raise Forbidden(say("Only an administrator or the person who added the document can do this."))


# --- Articles, which are written and changed in the browser ------------------


def article_file(title: str, text: str) -> tuple[str, bytes]:
    """An article is kept as a Markdown file like any other. It begins with its title."""
    # A title such as "AC/DC adapters" is not a path.
    return clean_filename(re.sub(r"[/\\]", "-", f"{title}.md")), f"# {title}\n\n{text}\n".encode()


async def _text_of(document: KnowledgeDocument) -> tuple[str, bool]:
    """The text below the title, and whether there is one: a text from somewhere else need not begin with it."""
    try:
        text = decode_text(await get_storage().get(document.storage_key))
    except FileMissingError as exc:
        raise NotFound(say("The file is missing from the storage. Please upload it again.")) from exc
    except UnreadableFileError as exc:
        raise InvalidInput(str(exc), code="unsupported_file") from exc
    below = text.removeprefix(f"# {document.title}\n")
    return below.strip(), below != text


async def _with_title(document: KnowledgeDocument, title: str) -> bytes | None:
    """The file with another title, if it begins with one. Otherwise the file stays as it is."""
    if document.content_type not in _WRITTEN:
        return None
    try:
        text, has_title = await _text_of(document)
    except AppError:
        # The file is lost or damaged. It gets its new title all the same.
        return None
    return article_file(title, text)[1] if has_title else None


def _rename(document: KnowledgeDocument, title: str) -> None:
    """A file that is called like its document goes on being called like it, as every article does."""
    if document.file_name == article_file(document.title, "")[0]:
        document.file_name = article_file(title, "")[0]
    document.title = title


def _state_of(document: KnowledgeDocument) -> tuple[str, str]:
    """What somebody sees who opens it to change its text."""
    return document.title, document.sha256


async def read_article(db: AsyncSession, actor: Actor, document_id: UUID) -> ArticleOut:
    """The text as somebody wrote it, for changing it."""
    document = await find_document(db, actor, document_id)
    _require_editable(actor, document)
    text, _ = await _text_of(document)
    if len(text) > LONGEST_ARTICLE:
        raise InvalidInput(say("This text is too long to be changed here. Download it, and upload the new one."))
    return ArticleOut(title=document.title, text=text, basis=basis_of(_state_of(document)))


async def change_article(db: AsyncSession, actor: Actor, document_id: UUID, data: ArticleInput) -> DocumentOut:
    """A new file takes the place of the old one. Until it has been read, the assistant goes on with the old text."""
    document = await find_document(db, actor, document_id, lock=True)
    _require_editable(actor, document)
    text, has_title = await _text_of(document)
    if (data.title, data.text) == (document.title, text):
        # Nothing to do. Perhaps it is the second attempt, after the answer to the first one got lost.
        return _to_out(actor, document)
    require_basis(data.basis, _state_of(document))
    _rename(document, data.title)
    _read_again(db, document)
    content = article_file(data.title, data.text)[1] if has_title else f"{data.text}\n".encode()
    async with _new_file(db, document, content):
        _record(db, actor, "document.updated", say("Changed “{title}”: the text", title=document.title), document)
        _broadcast(db, document)
        await db.flush()
        changed = _to_out(actor, await find_document(db, actor, document_id))
        await commit(db)
    return changed


@asynccontextmanager
async def _new_file(db: AsyncSession, document: KnowledgeDocument, content: bytes) -> AsyncIterator[None]:
    """Takes the place of the old file once the change is committed. If that fails, nothing of it stays."""
    former_key = document.storage_key
    # Not over the old file: whoever reads it right now would get half of each.
    document.storage_key = key = document_key(document.id)
    document.size_bytes, document.sha256 = len(content), hashlib.sha256(content).hexdigest()
    after_commit(db, lambda: _delete_file(former_key))
    try:
        await get_storage().put(key, content, document.content_type)
        yield
    except BaseException:
        await finish_anyway(_delete_file(key))
        raise


def _read_again(db: AsyncSession, document: KnowledgeDocument) -> None:
    """Until that has happened, the assistant goes on with the old passages."""
    document.status, document.error, document.attempts = DocumentStatus.QUEUED, None, 0
    after_commit(db, lambda: enqueue("process_document", str(document.id)))


def _require_editable(actor: Actor, document: KnowledgeDocument) -> None:
    _require_manager(actor, document)
    if document.content_type not in _WRITTEN:
        raise InvalidInput(say("Only texts can be changed here. Upload the new version of this file instead."))


async def delete_document(db: AsyncSession, actor: Actor, document_id: UUID) -> None:
    document = await find_document(db, actor, document_id, lock=True)
    _require_manager(actor, document)
    key = document.storage_key
    _record(
        db, actor, "document.deleted", say("Deleted “{title}” from the knowledge base", title=document.title), document
    )
    _broadcast(db, document)
    await db.delete(document)
    after_commit(db, lambda: _delete_file(key))
    await commit(db)


async def _delete_file(key: str) -> None:
    try:
        await get_storage().delete(key)
    except Exception:
        # The worker keeps trying. A deleted document should not live on in the storage.
        logger.exception("file not deleted yet", extra={"storage_key": key})
        await enqueue("delete_file", key, defer_seconds=60)


async def reprocess(db: AsyncSession, actor: Actor, document_id: UUID) -> DocumentOut:
    document = await find_document(db, actor, document_id, lock=True)
    _require_manager(actor, document)
    if document.status in (DocumentStatus.QUEUED, DocumentStatus.PROCESSING):
        raise Conflict(say("This document is being read already."))
    _read_again(db, document)
    _broadcast(db, document)
    await db.flush()
    queued = _to_out(actor, await find_document(db, actor, document_id))
    await commit(db)
    return queued


# --- Processing, in the worker -----------------------------------------------


async def process(document_id: UUID) -> int | None:
    """Read a document and make it searchable. If it should be tried again, returns in how many seconds."""
    async with system_session("read a document") as db:
        document = await _claim(db, document_id)
    if document is None:
        return None
    gave_up = say("Something went wrong while reading this file. Please try again.")
    if document.attempts > _MAX_ATTEMPTS:
        # Nobody has told us what happened to the earlier attempts. Their workers died, perhaps of this very file.
        await _fail(document, gave_up)
        return None

    limit = asyncio.timeout(TIME_LIMIT_SECONDS)
    try:
        async with limit, _renewed_claim(document):
            await _make_searchable(document)
    except UnreadableFileError as exc:
        logger.info("document could not be read", extra={"document_id": str(document_id), "reason": str(exc)})
        await _fail(document, reason(exc))
        return None
    except asyncio.CancelledError:
        # The worker is being stopped. That does not count, and the next one can start right away.
        await finish_anyway(_release(document, attempts=document.attempts - 1))
        raise
    except Exception:
        # Anything else, such as a lost database connection, is tried again before we give up.
        logger.exception("processing failed", extra={"document_id": str(document_id), "attempt": document.attempts})
        if limit.expired():
            await _fail(document, say("Reading this file took too long. Split it into smaller files."))
        elif document.attempts >= _MAX_ATTEMPTS:
            await _fail(document, gave_up)
        else:
            await _release(document, attempts=document.attempts)
            return 15 * document.attempts
    return None


async def _make_searchable(document: KnowledgeDocument) -> None:
    parsed, chunks = await _read(document)
    embedder = get_embedder()
    vectors = await embedder.embed_documents([chunk.to_embed for chunk in chunks])

    async with system_session("store passages") as db:
        current = await db.get(KnowledgeDocument, document.id, with_for_update=True)
        if current is None or (current.storage_key, current.title) != (document.storage_key, document.title):
            return  # deleted or changed in the meantime
        await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        rows = [
            {
                "id": uuid4(),
                "document_id": document.id,
                "ordinal": chunk.ordinal,
                "page_number": chunk.page,
                "heading": chunk.heading[:300] if chunk.heading else None,
                "content": chunk.text,
                "embedding": vector,
                "embedding_model": embedder.name,
            }
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        await db.execute(insert(DocumentChunk), rows)
        is_new = current.processed_at is None
        current.status = DocumentStatus.READY
        current.warning = parsed.warning
        current.page_count = parsed.page_count
        current.chunk_count = len(chunks)
        current.processed_at = datetime.now(UTC)
        if is_new:
            await activity_service.notify(
                db,
                SYSTEM,
                [current.uploaded_by_id],
                kind="document",
                title=say("“{title}” is ready", title=current.title),
                body=say("The assistant can answer questions from it now."),
                link=document_link(current.id),
            )
        _broadcast(db, current)
        await commit(db)


def _left_behind(now: datetime) -> ColumnElement[bool]:
    """Somebody started on it, and then nothing was heard of them anymore."""
    return and_(KnowledgeDocument.status == DocumentStatus.PROCESSING, KnowledgeDocument.updated_at < now - _LEASE)


async def _claim(db: AsyncSession, document_id: UUID) -> KnowledgeDocument | None:
    """Only one worker gets a document, even if its job was queued twice."""
    document = await db.scalar(
        update(KnowledgeDocument)
        .where(
            KnowledgeDocument.id == document_id,
            or_(
                KnowledgeDocument.status == DocumentStatus.QUEUED,
                (KnowledgeDocument.status == DocumentStatus.PROCESSING)
                & (KnowledgeDocument.updated_at < datetime.now(UTC) - _LEASE),
            ),
        )
        .values(status=DocumentStatus.PROCESSING, attempts=KnowledgeDocument.attempts + 1, updated_at=func.now())
        .returning(KnowledgeDocument)
    )
    if document:
        _broadcast(db, document)
    await commit(db)
    return document


@asynccontextmanager
async def _renewed_claim(document: KnowledgeDocument) -> AsyncIterator[None]:
    async def renew() -> None:
        while True:
            await asyncio.sleep(_LEASE.total_seconds() / 4)
            try:
                await _change_if_processing(document, updated_at=func.now())
            except Exception:
                logger.exception("claim not renewed", extra={"document_id": str(document.id)})

    renewal = asyncio.create_task(renew())
    try:
        yield
    finally:
        renewal.cancel()


async def _release(document: KnowledgeDocument, *, attempts: int) -> None:
    """Back into the queue, for the next attempt."""
    await _change_if_processing(document, status=DocumentStatus.QUEUED, attempts=attempts)


async def _change_if_processing(document: KnowledgeDocument, **values: Any) -> None:
    async with system_session("claim on a document") as db:
        await db.execute(
            update(KnowledgeDocument)
            .where(
                KnowledgeDocument.id == document.id,
                KnowledgeDocument.status == DocumentStatus.PROCESSING,
                # Another file by now: then somebody else is reading that one.
                KnowledgeDocument.storage_key == document.storage_key,
            )
            .values(**values)
        )
        await commit(db)


async def _read(document: KnowledgeDocument) -> tuple[ParsedDocument, list[Chunk]]:
    try:
        data = await get_storage().get(document.storage_key)
    except FileMissingError as exc:
        raise UnreadableFileError(say("The file is missing from the storage. Please upload it again.")) from exc
    parsed = await parse(detect_kind(document.file_name, data), data)
    # Takes seconds for a long file, and others are waiting for this process meanwhile.
    chunks = await asyncio.to_thread(chunk_document, document.title, parsed.blocks, get_embedder())
    if len(chunks) > _MAX_CHUNKS:
        raise UnreadableFileError(say("This file contains too much text. Split it into smaller files."))
    return parsed, chunks


async def _fail(claimed: KnowledgeDocument, message: str) -> None:
    async with system_session("a document could not be read") as db:
        document = await db.get(KnowledgeDocument, claimed.id, with_for_update=True)
        if document is None or document.status is not DocumentStatus.PROCESSING:
            return
        if document.storage_key != claimed.storage_key:
            return
        document.status, document.error = DocumentStatus.FAILED, message
        _record(
            db,
            SYSTEM,
            "document.failed",
            say("“{title}” could not be read: {message}", title=document.title, message=message),
            document,
        )
        await activity_service.notify(
            db,
            SYSTEM,
            [document.uploaded_by_id],
            kind="document",
            title=say("“{title}” could not be read", title=document.title),
            body=message,
            link=document_link(document.id),
        )
        _broadcast(db, document)
        await commit(db)


async def queue_lost_documents() -> None:
    """Documents whose job got lost: waiting without a job, or left behind by a worker that died."""
    now = datetime.now(UTC)
    async with system_session("document sweep") as db:
        rows = await db.execute(
            select(KnowledgeDocument.id, KnowledgeDocument.attempts)
            .where(
                or_(
                    (KnowledgeDocument.status == DocumentStatus.QUEUED)
                    & (KnowledgeDocument.updated_at < now - timedelta(minutes=2)),
                    (KnowledgeDocument.status == DocumentStatus.PROCESSING)
                    & (KnowledgeDocument.updated_at < now - _LEASE),
                )
            )
            .order_by(KnowledgeDocument.updated_at)
            .limit(100)
        )
        lost = rows.all()
    for document_id, attempts in lost:
        await enqueue("process_document", str(document_id), job_id=lost_job_id(document_id, attempts))


# --- Helpers -----------------------------------------------------------------


def _record(db: AsyncSession, actor: Actor, action: str, summary: str, document: KnowledgeDocument) -> None:
    activity_service.record(
        db,
        actor,
        action,
        summary,
        entity=("document", document.id, document.title),
        # Documents for a role or a client are nobody else's business, not even their titles.
        team_id=document.team_id if document.min_role is Role.SUPPORT and not document.client_id else None,
        client_id=document.client_id,
    )


def _broadcast(db: AsyncSession, document: KnowledgeDocument) -> None:
    activity_service.tell_team(db, document.team_id, "document.changed", id=document.id)
