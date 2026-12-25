from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import BigInteger, Computed, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.actor import Role
from app.models.base import Base, IdMixin, Said, TimestampMixin, enum_column
from app.models.client import Client
from app.models.person import Team, User

# Width of the vector column. bge-small produces 384 numbers natively and
# OpenAI's text-embedding-3 models can be asked for exactly that many, so both
# providers fit the same column. A different width needs a migration and a
# re-index (`python -m app.cli reindex`).
EMBEDDING_DIMENSIONS = 384


class DocumentStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class DocumentKind(StrEnum):
    RUNBOOK = "runbook"
    POLICY = "policy"
    GUIDE = "guide"
    CLIENT_NOTES = "client_notes"


class KnowledgeDocument(IdMixin, TimestampMixin, Base):
    """A file in the knowledge base, with its audience: a team, a client, a role, or everybody."""

    __tablename__ = "knowledge_documents"

    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[DocumentKind] = mapped_column(enum_column(DocumentKind, "kind"), default=DocumentKind.GUIDE)
    team_id: Mapped[UUID | None] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"), index=True)
    client_id: Mapped[UUID | None] = mapped_column(ForeignKey("clients.id", ondelete="RESTRICT"), index=True)
    min_role: Mapped[Role] = mapped_column(enum_column(Role, "min_role"), default=Role.SUPPORT)

    file_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(255))
    status: Mapped[DocumentStatus] = mapped_column(enum_column(DocumentStatus, "status"), default=DocumentStatus.QUEUED)
    error: Mapped[str | None] = mapped_column(Said)
    # It can be read, but not all of it.
    warning: Mapped[str | None] = mapped_column(Said)
    # How often a worker has started on it since it was uploaded, or since somebody asked to read it again.
    attempts: Mapped[int] = mapped_column(default=0)
    page_count: Mapped[int | None]
    chunk_count: Mapped[int] = mapped_column(default=0)
    processed_at: Mapped[datetime | None]
    uploaded_by_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    team: Mapped[Team | None] = relationship(lazy="raise")
    client: Mapped[Client | None] = relationship(lazy="raise")
    uploaded_by: Mapped[User | None] = relationship(lazy="raise")


class DocumentChunk(IdMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "ordinal"),
        Index("ix_document_chunks_content_tsv", "content_tsv", postgresql_using="gin"),
        Index(
            "ix_document_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    document_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"))
    ordinal: Mapped[int]
    page_number: Mapped[int | None]
    heading: Mapped[str | None] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text)
    content_tsv: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(heading, '') || ' ' || content)", persisted=True),
        deferred=True,
    )
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS), deferred=True)
    # Vectors from different models are not comparable; search only looks at the current one.
    embedding_model: Mapped[str] = mapped_column(String(80))
