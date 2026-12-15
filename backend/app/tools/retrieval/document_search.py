"""Document semantic search (RAG) tool with strict per-user metadata filtering."""

from __future__ import annotations

import asyncio
import logging

from pydantic import BaseModel, Field

from app.rag.vector_store import ChromaVectorStore
from app.tools.schemas import ToolCitation, ToolContext, ToolDefinition, ToolOutput

logger = logging.getLogger(__name__)


class DocumentSearchInput(BaseModel):
    query: str = Field(..., min_length=2, max_length=500, description="Search query for uploaded documents.")
    top_k: int = Field(default=5, ge=1, le=10, description="Number of most relevant chunks to retrieve.")
    document_ids: list[str] | None = Field(
        default=None,
        description="Optional list of specific document UUIDs to restrict search to.",
    )


def build_document_search_tool(
    vector_store: ChromaVectorStore,
    *,
    timeout_seconds: float = 20.0,
) -> ToolDefinition:
    async def _handle_document_search(params: BaseModel, ctx: ToolContext) -> ToolOutput:
        assert isinstance(params, DocumentSearchInput)
        scoped_doc_ids = params.document_ids or ctx.document_ids

        try:
            chunks = await asyncio.to_thread(
                vector_store.search,
                user_id=ctx.user_id,
                query=params.query,
                top_k=params.top_k,
                document_ids=scoped_doc_ids,
            )
        except Exception as exc:
            logger.warning("Document search failed: %s", type(exc).__name__)
            return ToolOutput(
                status="error",
                error="Document search is temporarily unavailable.",
                summary="Document search failed.",
                untrusted=False,
            )

        if not chunks:
            return ToolOutput(
                status="success",
                output="No matching passages were found in the user's uploaded documents.",
                summary="No matching document passages found.",
                citations=[],
                untrusted=True,
            )

        lines: list[str] = []
        citations: list[ToolCitation] = []
        for idx, chunk in enumerate(chunks, start=1):
            page_label = f" (page {chunk.page_number})" if chunk.page_number is not None else ""
            lines.append(
                f"[{idx}] Document: {chunk.filename}{page_label} (relevance={chunk.score:.2f})\n"
                f"{chunk.text}"
            )
            citations.append(
                ToolCitation(
                    source_type="document",
                    title=chunk.filename,
                    document_id=chunk.document_id,
                    filename=chunk.filename,
                    page_number=chunk.page_number,
                    snippet=chunk.text[:300],
                )
            )

        return ToolOutput(
            status="success",
            output="\n\n".join(lines),
            summary=f"Retrieved {len(chunks)} passage(s) from user documents",
            citations=citations,
            untrusted=True,
        )

    return ToolDefinition(
        name="document_search",
        description=(
            "Search the authenticated user's uploaded documents (PDF, DOCX, TXT) using semantic retrieval "
            "and return relevant excerpts with page numbers and citations."
        ),
        input_schema=DocumentSearchInput,
        handler=_handle_document_search,
        timeout_seconds=timeout_seconds,
        required_permissions=frozenset({"documents:read"}),
        untrusted_output=True,
    )
