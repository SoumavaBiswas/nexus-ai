"""Document ingestion pipeline: extract -> chunk -> embed -> store in ChromaDB."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models.document import DocumentStatus
from app.db.repositories.document_repo import DocumentRepository
from app.rag.chunking import chunk_extracted_pages
from app.rag.extractors import DocumentExtractionError, extract_document_pages
from app.rag.vector_store import ChromaVectorStore

logger = logging.getLogger(__name__)


async def ingest_document(
    *,
    session: AsyncSession,
    document_id: uuid.UUID,
    settings: Settings,
    vector_store: ChromaVectorStore | None = None,
) -> DocumentStatus:
    """Ingest a stored document into ChromaDB and update its status in PostgreSQL."""
    repo = DocumentRepository(session)
    doc = await repo.get_by_id_internal(document_id)
    if doc is None:
        logger.warning("Document %s not found during ingestion.", document_id)
        return DocumentStatus.FAILED

    # Idempotency: skip if already completed
    if doc.status == DocumentStatus.COMPLETED.value and doc.chunk_count > 0:
        logger.info("Document %s already ingested (%d chunks); skipping.", document_id, doc.chunk_count)
        return DocumentStatus.COMPLETED

    await repo.update_status(document_id, status=DocumentStatus.PROCESSING, error_message=None)
    await session.commit()

    store = vector_store or ChromaVectorStore(settings)
    try:
        pages, page_count = extract_document_pages(Path(doc.storage_path))
        chunks = chunk_extracted_pages(
            pages,
            user_id=str(doc.user_id),
            document_id=str(doc.id),
            filename=doc.original_filename,
        )
        if not chunks:
            raise DocumentExtractionError("No text chunks could be created from this document.")

        # Clear any partial chunks from a previous failed attempt before upserting
        store.delete_document_chunks(user_id=str(doc.user_id), document_id=str(doc.id))
        stored_count = store.add_chunks(chunks)

        await repo.update_status(
            document_id,
            status=DocumentStatus.COMPLETED,
            chunk_count=stored_count,
            page_count=page_count,
            error_message=None,
        )
        await session.commit()
        logger.info("Ingested document %s (%d chunks, %s pages).", document_id, stored_count, page_count)
        return DocumentStatus.COMPLETED
    except DocumentExtractionError as exc:
        logger.warning("Document extraction failed for %s: %s", document_id, exc)
        await repo.update_status(
            document_id,
            status=DocumentStatus.FAILED,
            error_message=str(exc),
        )
        await session.commit()
        return DocumentStatus.FAILED
    except Exception as exc:
        logger.exception("Unexpected document ingestion failure for %s: %s", document_id, type(exc).__name__)
        await repo.update_status(
            document_id,
            status=DocumentStatus.FAILED,
            error_message="Document ingestion failed due to an internal processing error.",
        )
        await session.commit()
        raise
