"""Celery background tasks for document ingestion and asynchronous processing."""

from __future__ import annotations

import asyncio
import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.observability.langsmith import configure_langsmith
from app.rag.ingestion import ingest_document
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


async def _run_document_ingestion(document_id: str) -> str:
    settings = get_settings()
    configure_logging(settings.log_level)
    configure_langsmith(settings)

    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    try:
        async with factory() as session:
            status = await ingest_document(
                session=session,
                document_id=uuid.UUID(document_id),
                settings=settings,
            )
            return status.value
    finally:
        await engine.dispose()


@celery_app.task(
    name="nexus_ai.ingest_document",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=60,
    retry_jitter=True,
    max_retries=3,
)
def ingest_document_task(self, document_id: str) -> dict[str, str]:
    """Asynchronously extract, chunk, embed, and store a document in ChromaDB."""
    logger.info("Starting ingest_document_task (task_id=%s, doc_id=%s)", self.request.id, document_id)
    status = asyncio.run(_run_document_ingestion(document_id))
    return {"document_id": document_id, "status": status}


def dispatch_document_ingestion(document_id: uuid.UUID) -> str:
    """Enqueue document ingestion on Celery and return the task ID."""
    async_result = ingest_document_task.delay(str(document_id))
    return str(async_result.id)
