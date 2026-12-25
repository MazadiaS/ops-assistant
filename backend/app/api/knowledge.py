from collections.abc import Callable, Coroutine
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Request, Response, UploadFile, status
from fastapi.routing import APIRoute

from app.core.actor import Role
from app.core.config import get_settings
from app.core.deps import CurrentActor, Db, Limit, ManagerActor, Offset, identify, require_manager
from app.core.errors import NotFound
from app.core.language import say
from app.core.redis import check_rate_limit
from app.core.security import create_signed_token, read_signed_token
from app.models.knowledge import DocumentKind
from app.schemas.common import Page
from app.schemas.knowledge import (
    ArticleCreate,
    ArticleInput,
    ArticleOut,
    Audience,
    DocumentDetail,
    DocumentOut,
    DocumentUpdate,
    DownloadOut,
    SearchHit,
)
from app.services import knowledge_service, rag_service
from app.services.storage import FileMissingError, attachment_header, get_storage


class _AsksFirst(APIRoute):
    """FastAPI takes in the whole request before it asks who has sent it. With large files that is
    the wrong way round: anybody could fill the disk."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def ask_first(request: Request) -> Response:
            actor = await require_manager(await identify(request))
            await check_rate_limit(
                f"upload:{actor.user_id}",
                limit=60,
                window_seconds=60,
                message=say("You are uploading very many files. Please wait a minute."),
            )
            return await handle(request)

        return ask_first


router = APIRouter(prefix="/knowledge", tags=["Knowledge base"])
upload_router = APIRouter(prefix="/knowledge", tags=["Knowledge base"], route_class=_AsksFirst)
files_router = APIRouter(prefix="/files", tags=["Knowledge base"])


@router.get("")
async def list_documents(
    actor: CurrentActor,
    db: Db,
    q: Annotated[str, Query(max_length=200)] = "",
    kind: DocumentKind | None = None,
    client_id: UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[DocumentOut]:
    return await knowledge_service.list_documents(
        db, actor, search=q.strip(), kind=kind, client_id=client_id, limit=limit, offset=offset
    )


@upload_router.post("", status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    file: Annotated[UploadFile, File()],
    actor: ManagerActor,
    db: Db,
    title: Annotated[str, Form(max_length=200)] = "",
    kind: Annotated[DocumentKind, Form()] = DocumentKind.GUIDE,
    team_id: Annotated[UUID | None, Form()] = None,
    client_id: Annotated[UUID | None, Form()] = None,
    min_role: Annotated[Role, Form()] = Role.SUPPORT,
) -> DocumentOut:
    """Stores the file and returns at once; reading and indexing it happens in the background."""
    # One byte more than allowed is enough to know that it is too large.
    data = await file.read(get_settings().max_upload_bytes + 1)
    audience = Audience(team_id=team_id, client_id=client_id, min_role=min_role)
    return await knowledge_service.upload(db, actor, file.filename or "", data, title.strip(), kind, audience)


@router.post("/articles", status_code=status.HTTP_202_ACCEPTED)
async def write_article(body: ArticleCreate, actor: ManagerActor, db: Db) -> DocumentOut:
    """An article written in the browser."""
    audience = Audience(team_id=body.team_id, client_id=body.client_id, min_role=body.min_role)
    file_name, content = knowledge_service.article_file(body.title, body.text)
    return await knowledge_service.upload(db, actor, file_name, content, body.title, body.kind, audience)


@router.get("/search")
async def search(
    actor: CurrentActor,
    db: Db,
    q: Annotated[str, Query(min_length=2, max_length=500)],
    kind: DocumentKind | None = None,
    client_id: UUID | None = None,
) -> list[SearchHit]:
    """Exactly what the assistant finds."""
    passages = await rag_service.search(db, actor, q.strip(), kind=kind, client_id=client_id)
    return [SearchHit.model_validate(passage) for passage in passages]


@router.get("/{document_id}")
async def read_document(document_id: UUID, actor: CurrentActor, db: Db) -> DocumentDetail:
    return await knowledge_service.read_document(db, actor, document_id)


@router.patch("/{document_id}")
async def update_document(document_id: UUID, body: DocumentUpdate, actor: ManagerActor, db: Db) -> DocumentOut:
    return await knowledge_service.update_document(db, actor, document_id, body)


@router.get("/{document_id}/text")
async def read_article(document_id: UUID, actor: ManagerActor, db: Db) -> ArticleOut:
    """The text of an article or a text file as it was written, for changing it."""
    return await knowledge_service.read_article(db, actor, document_id)


@router.put("/{document_id}/text", status_code=status.HTTP_202_ACCEPTED)
async def change_article(document_id: UUID, body: ArticleInput, actor: ManagerActor, db: Db) -> DocumentOut:
    return await knowledge_service.change_article(db, actor, document_id, body)


@router.get("/{document_id}/download")
async def download(document_id: UUID, actor: CurrentActor, db: Db) -> DownloadOut:
    """A link that works for one minute, without further sign-in."""
    document = await knowledge_service.find_document(db, actor, document_id)
    url = await get_storage().signed_url(document.storage_key, document.file_name, document.content_type)
    if url is None:
        claims = {"key": document.storage_key, "name": document.file_name, "type": document.content_type}
        url = f"/api/v1/files/{create_signed_token('download', claims, 60)}"
    return DownloadOut(url=url)


@router.post("/{document_id}/reprocess", status_code=status.HTTP_202_ACCEPTED)
async def reprocess(document_id: UUID, actor: ManagerActor, db: Db) -> DocumentOut:
    return await knowledge_service.reprocess(db, actor, document_id)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: UUID, actor: ManagerActor, db: Db) -> None:
    await knowledge_service.delete_document(db, actor, document_id)


@files_router.get("/{token}", response_class=Response)
async def serve_file(token: str) -> Response:
    """Local storage only; with S3 the browser downloads from there. The signed token is the permission."""
    claims = read_signed_token("download", token)
    if claims is None:
        raise NotFound(say("This download link has expired. Please request the file again."))
    try:
        data = await get_storage().get(claims["key"])
    except FileMissingError as exc:
        raise NotFound(say("The file is missing from the storage.")) from exc
    headers = {
        "Content-Disposition": attachment_header(claims["name"]),
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Cache-Control": "private, no-store",
    }
    return Response(data, media_type=claims["type"], headers=headers)
