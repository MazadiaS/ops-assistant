from typing import Annotated

from pydantic import Field

from app.core.language import say
from app.models import DocumentKind
from app.services import rag_service
from app.services.knowledge_service import document_link
from app.tools.base import Link, Outcome, Plan, Tool, ToolArgs, ToolContext, find_client, given, quoted


class SearchKnowledgeBaseArgs(ToolArgs):
    query: Annotated[str, Field(min_length=2, max_length=500)] = Field(
        description="What to look for, in the words a document would use. Include product names and error codes."
    )
    kind: DocumentKind | None = Field(
        default=None,
        description="Only documents of this kind. Leave it out unless the person asks for a particular kind.",
    )
    client: Annotated[str, Field(max_length=160)] | None = Field(
        default=None, description="Only documents about this client."
    )


class SearchKnowledgeBase(Tool[SearchKnowledgeBaseArgs]):
    name = "search_knowledge_base"
    title = say("Search the knowledge base")
    about = say("Finds passages in your runbooks, policies, guides and client notes.")
    description = (
        "Searches the company's runbooks, policies, guides and client notes, and returns the passages that fit best. "
        "Use it for every question about how something is done, what the rules are, or how a problem is solved, even "
        "if you think you know the answer: the company's own way counts. If the first search does not answer the "
        "question, search once more with other words. Name the document an answer comes from."
    )
    args = SearchKnowledgeBaseArgs

    async def plan(self, context: ToolContext, args: SearchKnowledgeBaseArgs) -> Plan:
        return Plan(say("Search the knowledge base: {filters}", filters=given(quoted(args.query), args.client)))

    async def run(self, context: ToolContext, args: SearchKnowledgeBaseArgs) -> Outcome:
        client = await find_client(context, args.client) if args.client else None
        found = await rag_service.search(
            context.db, context.actor, args.query, kind=args.kind, client_id=client.id if client else None
        )
        passages = [
            {
                "document": passage.title,
                "kind": passage.kind,
                "heading": passage.heading,
                "page": passage.page,
                "text": passage.text,
                "link": document_link(passage.document_id, passage.ordinal),
            }
            for passage in found
        ]
        # The best passage of each document, in the order of the results.
        best = {passage.document_id: passage for passage in reversed(found)}
        ordered = sorted(best.values(), key=found.index)
        links = tuple(
            Link(passage.title, document_link(passage.document_id, passage.ordinal)) for passage in ordered[:5]
        )
        if not found:
            return Outcome(
                {"passages": [], "note": "Nothing was found that this person may read."}, say("Nothing found")
            )
        if not any(passage.fits for passage in found):
            note = (
                "None of these passages is close to the query. If they do not answer the question either, say that the "
                "knowledge base does not cover it."
            )
            return Outcome({"note": note, "passages": passages}, say("Nothing that fits well"), links)
        summary = say("Found passages in {count} document | Found passages in {count} documents", count=len(best))
        return Outcome({"passages": passages}, summary, links)
