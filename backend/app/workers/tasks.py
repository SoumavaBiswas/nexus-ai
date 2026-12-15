"""Celery background tasks for document ingestion and persistent user memory extraction."""

from __future__ import annotations

import asyncio
import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.llm.gateway import LLMGateway
from app.memory.manager import MemoryManager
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


async def _run_memory_extraction(user_id: str, conversation_id: str) -> dict[str, int]:
    settings = get_settings()
    configure_logging(settings.log_level)
    configure_langsmith(settings)

    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    gateway = LLMGateway(settings)
    try:
        async with factory() as session:
            manager = MemoryManager(session, llm_gateway=gateway, settings=settings)
            summary = await manager.extract_and_consolidate_for_conversation(
                user_id=uuid.UUID(user_id),
                conversation_id=uuid.UUID(conversation_id),
            )
            return {
                "created": summary.created,
                "updated": summary.updated,
                "deleted": summary.deleted,
                "skipped": summary.skipped,
            }
    finally:
        await gateway.close()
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


@celery_app.task(
    name="nexus_ai.extract_user_memories",
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=60,
    retry_jitter=True,
    max_retries=2,
)
def extract_user_memories_task(self, user_id: str, conversation_id: str) -> dict[str, int]:
    """Asynchronously extract durable facts and preferences from a completed conversation turn."""
    logger.info(
        "Starting extract_user_memories_task (task_id=%s, conv_id=%s)",
        self.request.id,
        conversation_id,
    )
    return asyncio.run(_run_memory_extraction(user_id, conversation_id))


def dispatch_document_ingestion(document_id: uuid.UUID) -> str:
    """Enqueue document ingestion on Celery and return the task ID."""
    async_result = ingest_document_task.delay(str(document_id))
    return str(async_result.id)


def dispatch_memory_extraction(user_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
    """Best-effort asynchronous enqueue for post-turn user memory extraction."""
    try:
        extract_user_memories_task.delay(str(user_id), str(conversation_id))
    except Exception as exc:
        logger.warning(
            "Unable to enqueue memory extraction (conv=%s): %s",
            conversation_id,
            type(exc).__name__,
        )
