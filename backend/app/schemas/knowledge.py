from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import StringConstraints

from app.core.actor import Role
from app.core.basis import Basis
from app.models.knowledge import DocumentKind, DocumentStatus
from app.schemas.common import ClientRef, Input, PersonOut, Schema, TeamRef, Told

LONGEST_ARTICLE = 200_000
Title = Annotated[str, StringConstraints(min_length=1, max_length=200)]
ArticleText = Annotated[str, StringConstraints(min_length=1, max_length=LONGEST_ARTICLE)]


class Audience(Input):
    """Who may read a document. Each of the three narrows it down."""

    team_id: UUID | None = None
    client_id: UUID | None = None
    min_role: Role = Role.SUPPORT


class DocumentOut(Schema):
    id: UUID
    title: str
    kind: DocumentKind
    team: TeamRef | None
    client: ClientRef | None
    min_role: Role
    file_name: str
    content_type: str
    size_bytes: int
    status: DocumentStatus
    # Why reading the file failed, in words for the person who uploaded it.
    error: Told | None
    # It can be read, but not all of it: some pages are scans, for example.
    warning: Told | None
    page_count: int | None
    chunk_count: int
    uploaded_by: PersonOut | None
    created_at: datetime
    updated_at: datetime
    can_manage: bool = False
    # It is a text, and may be changed here instead of uploading it again.
    can_edit_text: bool = False


class PassageOut(Schema):
    ordinal: int
    page: int | None
    heading: str | None
    text: str


class DocumentDetail(DocumentOut):
    passages: list[PassageOut]


class DocumentUpdate(Input):
    """Only what is sent is changed."""

    title: Title | None = None
    kind: DocumentKind | None = None
    team_id: UUID | None = None
    client_id: UUID | None = None
    min_role: Role | None = None


class ArticleCreate(Input):
    """Written in the browser instead of uploaded."""

    title: Title
    text: ArticleText
    kind: DocumentKind = DocumentKind.GUIDE
    team_id: UUID | None = None
    client_id: UUID | None = None
    min_role: Role = Role.SUPPORT


class ArticleOut(Schema):
    title: str
    text: str
    basis: str


class ArticleInput(Input):
    title: Title
    text: ArticleText
    basis: Basis


class SearchHit(Schema):
    document_id: UUID
    title: str
    kind: DocumentKind
    ordinal: int
    page: int | None
    heading: str | None
    text: str
    # Whether it is probably about the question. The closest passages may still be far away from it.
    fits: bool


class DownloadOut(Schema):
    url: str
