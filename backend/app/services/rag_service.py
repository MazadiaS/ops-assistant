"""Finding passages in the knowledge base."""

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import ColumnElement, Text, cast, false, func, or_, select, text, true
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.models import DocumentChunk, DocumentKind, KnowledgeDocument
from app.services.access import visible_documents
from app.services.embeddings import get_embedder

logger = logging.getLogger(__name__)

# How many hits each of the two searches contributes before they are merged.
_CANDIDATES = 40
# Enough to answer from. For some languages and models that is many short passages, for others a few long ones.
_ENOUGH_CHARACTERS = 7_000
_MAX_PASSAGES = 12
# Reciprocal rank fusion: being near the top of either list counts, and being in
# both counts more. 60 is the constant from the original paper.
_FUSION = 60


@dataclass(frozen=True, slots=True)
class Passage:
    chunk_id: UUID
    document_id: UUID
    title: str
    kind: DocumentKind
    ordinal: int
    page: int | None
    heading: str | None
    text: str
    # Whether it is probably about the question. Something is always the closest, even to a question about pizza.
    fits: bool


async def search(
    db: AsyncSession,
    actor: Actor,
    query: str,
    *,
    kind: DocumentKind | None = None,
    client_id: UUID | None = None,
    max_characters: int = _ENOUGH_CHARACTERS,
) -> list[Passage]:
    """Search by meaning and by exact words, and merge the two results.

    Meaning finds "locked out of the account" for "cannot log in"; words find the
    error code that means nothing to an embedding model.
    """
    documents = select(KnowledgeDocument.id).where(visible_documents(actor))
    if kind:
        documents = documents.where(KnowledgeDocument.kind == kind)
    if client_id:
        documents = documents.where(KnowledgeDocument.client_id == client_id)
    scope = [DocumentChunk.document_id.in_(documents)]

    # Any of the words may match; the ranking prefers passages with more of them.
    all_words = func.plainto_tsquery("english", query)
    any_word = cast(func.replace(cast(all_words, Text), "&", "|"), TSQUERY)
    word_rank = func.ts_rank_cd(DocumentChunk.content_tsv, any_word)
    by_words = (
        # rank() and not row_number(): short passages often fit equally well. Then they share a place, and the
        # meaning decides between them instead of chance. See tests/test_search_quality.py.
        select(DocumentChunk.id, func.rank().over(order_by=word_rank.desc()).label("place"))
        .where(*scope, DocumentChunk.content_tsv.op("@@")(any_word))
        .order_by(word_rank.desc(), DocumentChunk.id)
        .limit(_CANDIDATES)
    )
    hits = [by_words]
    # Without the meaning, one of the words has to be enough.
    is_similar: ColumnElement[bool] = true()

    try:
        embedder = get_embedder()
        vector = await embedder.embed_query(query)
    except Exception:
        # Better a search by words than no search.
        logger.exception("query embedding failed")
    else:
        distance = DocumentChunk.embedding.cosine_distance(vector)
        if embedder.similar_from is not None:
            is_similar = func.coalesce(
                (DocumentChunk.embedding_model == embedder.name) & (1 - distance >= embedder.similar_from), false()
            )
        hits.append(
            select(DocumentChunk.id, func.row_number().over(order_by=distance).label("place"))
            .where(*scope, DocumentChunk.embedding_model == embedder.name)
            .order_by(distance)
            .limit(_CANDIDATES)
        )
        # The vector index does not know who may read what. This makes it keep looking
        # until it has found enough passages that this person may see.
        await db.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))

    merged = hits[0].union_all(*hits[1:]).subquery()
    score = func.sum(1.0 / (_FUSION + merged.c.place)).label("score")
    best = select(merged.c.id, score).group_by(merged.c.id).order_by(score.desc()).limit(_MAX_PASSAGES).subquery()
    rows = await db.execute(
        select(
            DocumentChunk.id,
            KnowledgeDocument.id,
            KnowledgeDocument.title,
            KnowledgeDocument.kind,
            DocumentChunk.ordinal,
            DocumentChunk.page_number,
            DocumentChunk.heading,
            DocumentChunk.content,
            # A passage with all of the words is about them, for example about an error code.
            or_(is_similar, DocumentChunk.content_tsv.op("@@")(all_words)),
        )
        .join(best, best.c.id == DocumentChunk.id)
        .join(KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id)
        .order_by(best.c.score.desc(), DocumentChunk.id)
    )
    passages: list[Passage] = []
    room = max_characters
    for row in rows:
        if room <= 0:
            break
        passages.append(Passage(*row))
        room -= len(passages[-1].text)
    return passages
