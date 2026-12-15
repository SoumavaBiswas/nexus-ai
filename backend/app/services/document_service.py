"""Document upload, status inspection, and deletion service with strict user isolation."""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import (
    BadRequestError,
    NotFoundError,
    PayloadTooLargeError,
)
from app.db.models.document import Document, DocumentStatus
from app.db.repositories.document_repo import DocumentRepository
from app.rag.extractors import (
    ALLOWED_CONTENT_TYPES,
    ALLOWED_EXTENSIONS,
    DocumentExtractionError,
    validate_file_magic,
)
from app.rag.vector_store import ChromaVectorStore
from app.workers.tasks import dispatch_document_ingestion

logger = logging.getLogger(__name__)

TaskDispatcher = Callable[[uuid.UUID], str]

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")


def _sanitize_original_filename(filename: str | None) -> str:
    base = Path(filename or "document").name
    cleaned = _SAFE_NAME_RE.sub("_", base).strip()
    return cleaned[:255] or "document"


@dataclass(slots=True)
class UploadDocumentResult:
    document: Document
    duplicate: bool = False


class DocumentService:
    """Manages secure document upload, storage, ingestion queueing, and deletion."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        vector_store: ChromaVectorStore,
        task_dispatcher: TaskDispatcher | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.vector_store = vector_store
        self.repo = DocumentRepository(session)
        self.task_dispatcher = task_dispatcher or dispatch_document_ingestion

    async def upload_document(
        self,
        *,
        user_id: uuid.UUID,
        upload_file: UploadFile,
    ) -> UploadDocumentResult:
        original_name = _sanitize_original_filename(upload_file.filename)
        ext = Path(original_name).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
            raise BadRequestError(
                f"Unsupported file type '{ext}'. Allowed types: {allowed}.",
                code="unsupported_file_type",
            )

        content_type = (upload_file.content_type or "application/octet-stream").lower().split(";")[0].strip()
        if content_type not in ALLOWED_CONTENT_TYPES[ext]:
            raise BadRequestError(
                f"MIME type '{content_type}' does not match extension '{ext}'.",
                code="invalid_content_type",
            )

        # Read with strict size cap to prevent memory exhaustion
        max_bytes = self.settings.max_upload_size_bytes
        raw_bytes = await upload_file.read(max_bytes + 1)
        if not raw_bytes:
            raise BadRequestError("Uploaded file is empty.", code="empty_file")
        if len(raw_bytes) > max_bytes:
            raise PayloadTooLargeError(
                f"File exceeds maximum allowed size of {self.settings.max_upload_size_mb} MB.",
                code="file_too_large",
            )

        try:
            validate_file_magic(ext, raw_bytes[:1024])
        except DocumentExtractionError as exc:
            raise BadRequestError(str(exc), code="invalid_file_content") from exc

        sha256_hash = hashlib.sha256(raw_bytes).hexdigest()

        # Graceful duplicate detection scoped to this user
        existing = await self.repo.get_by_hash_for_user(user_id, sha256_hash)
        if existing is not None and existing.status in (
            DocumentStatus.PENDING.value,
            DocumentStatus.PROCESSING.value,
            DocumentStatus.COMPLETED.value,
        ):
            return UploadDocumentResult(document=existing, duplicate=True)

        # Store using a generated UUID filename inside a per-user directory (never trust user paths)
        user_dir = self.settings.upload_path.resolve() / str(user_id)
        user_dir.mkdir(parents=True, exist_ok=True)
        stored_filename = f"{uuid.uuid4().hex}{ext}"
        storage_path = (user_dir / stored_filename).resolve()
        if user_dir not in storage_path.parents:
            raise BadRequestError("Invalid storage path.", code="invalid_path")

        storage_path.write_bytes(raw_bytes)

        doc = await self.repo.create(
            user_id=user_id,
            original_filename=original_name,
            stored_filename=stored_filename,
            content_type=content_type,
            file_size=len(raw_bytes),
            sha256_hash=sha256_hash,
            storage_path=str(storage_path),
            metadata={"extension": ext},
        )
        await self.session.commit()

        # Dispatch asynchronous ingestion via Celery
        try:
            task_id = self.task_dispatcher(doc.id)
            updated = await self.repo.update_status(
                doc.id,
                status=DocumentStatus.PENDING,
                celery_task_id=task_id,
            )
            await self.session.commit()
            if updated is not None:
                doc = updated
        except Exception as exc:
            logger.warning("Failed to queue Celery ingestion for doc=%s: %s", doc.id, type(exc).__name__)
            updated = await self.repo.update_status(
                doc.id,
                status=DocumentStatus.FAILED,
                error_message="Background ingestion queue is currently unavailable.",
            )
            await self.session.commit()
            if updated is not None:
                doc = updated

        return UploadDocumentResult(document=doc, duplicate=False)

    async def list_documents(self, user_id: uuid.UUID) -> list[Document]:
        return await self.repo.list_for_user(user_id)

    async def get_document(self, document_id: uuid.UUID, user_id: uuid.UUID) -> Document:
        doc = await self.repo.get_for_user(document_id, user_id)
        if doc is None:
            raise NotFoundError("Document not found.", code="document_not_found")
        return doc

    async def delete_document(self, document_id: uuid.UUID, user_id: uuid.UUID) -> None:
        doc = await self.repo.delete_for_user(document_id, user_id)
        if doc is None:
            raise NotFoundError("Document not found.", code="document_not_found")
        await self.session.commit()

        # Clean up vector embeddings and file on disk
        self.vector_store.delete_document_chunks(user_id=str(user_id), document_id=str(doc.id))
        try:
            path = Path(doc.storage_path)
            if path.exists():
                path.unlink()
        except OSError as exc:
            logger.warning("Could not remove document file %s: %s", doc.stored_filename, exc)
