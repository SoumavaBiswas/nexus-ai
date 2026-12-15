"""Document repository with strict per-user ownership enforcement."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.document import Document, DocumentStatus


class DocumentRepository:
    """Data access layer for user-uploaded documents."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_for_user(self, user_id: uuid.UUID, *, limit: int = 100) -> list[Document]:
        stmt = (
            select(Document)
            .where(Document.user_id == user_id)
            .order_by(desc(Document.created_at))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_for_user(self, document_id: uuid.UUID, user_id: uuid.UUID) -> Document | None:
        stmt = select(Document).where(
            Document.id == document_id,
            Document.user_id == user_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_id_internal(self, document_id: uuid.UUID) -> Document | None:
        """Internal lookup for background ingestion workers."""
        stmt = select(Document).where(Document.id == document_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_hash_for_user(self, user_id: uuid.UUID, sha256_hash: str) -> Document | None:
        stmt = (
            select(Document)
            .where(
                Document.user_id == user_id,
                Document.sha256_hash == sha256_hash,
            )
            .order_by(desc(Document.created_at))
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        original_filename: str,
        stored_filename: str,
        content_type: str,
        file_size: int,
        sha256_hash: str,
        storage_path: str,
        metadata: dict[str, Any] | None = None,
    ) -> Document:
        doc = Document(
            user_id=user_id,
            original_filename=original_filename,
            stored_filename=stored_filename,
            content_type=content_type,
            file_size=file_size,
            sha256_hash=sha256_hash,
            storage_path=storage_path,
            status=DocumentStatus.PENDING.value,
            metadata_=metadata or {},
        )
        self.session.add(doc)
        await self.session.flush()
        await self.session.refresh(doc)
        return doc

    async def update_status(
        self,
        document_id: uuid.UUID,
        *,
        status: DocumentStatus,
        chunk_count: int | None = None,
        page_count: int | None = None,
        error_message: str | None = None,
        celery_task_id: str | None = None,
    ) -> Document | None:
        doc = await self.get_by_id_internal(document_id)
        if doc is None:
            return None
        doc.status = status.value
        if chunk_count is not None:
            doc.chunk_count = chunk_count
        if page_count is not None:
            doc.page_count = page_count
        doc.error_message = error_message
        if celery_task_id is not None:
            doc.celery_task_id = celery_task_id
        await self.session.flush()
        await self.session.refresh(doc)
        return doc

    async def delete_for_user(self, document_id: uuid.UUID, user_id: uuid.UUID) -> Document | None:
        doc = await self.get_for_user(document_id, user_id)
        if doc is None:
            return None
        await self.session.delete(doc)
        await self.session.flush()
        return doc
