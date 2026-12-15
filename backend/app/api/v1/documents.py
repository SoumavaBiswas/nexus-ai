"""Document upload, listing, status inspection, and deletion endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    get_app_settings,
    get_current_user,
    get_document_task_dispatcher,
    get_vector_store,
)
from app.core.config import Settings
from app.db.models.user import User
from app.db.session import get_db
from app.rag.vector_store import ChromaVectorStore
from app.services.document_service import DocumentService

router = APIRouter(prefix="/documents", tags=["documents"])


class DocumentResponse(BaseModel):
    id: uuid.UUID
    original_filename: str
    content_type: str
    file_size: int
    status: str
    chunk_count: int
    page_count: int | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentUploadResponse(BaseModel):
    document: DocumentResponse
    duplicate: bool = False


class DocumentListResponse(BaseModel):
    documents: list[DocumentResponse]


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    vector_store: ChromaVectorStore = Depends(get_vector_store),
    task_dispatcher=Depends(get_document_task_dispatcher),
) -> DocumentUploadResponse:
    service = DocumentService(
        session=db,
        settings=settings,
        vector_store=vector_store,
        task_dispatcher=task_dispatcher,
    )
    result = await service.upload_document(user_id=current_user.id, upload_file=file)
    return DocumentUploadResponse(
        document=DocumentResponse.model_validate(result.document),
        duplicate=result.duplicate,
    )


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    vector_store: ChromaVectorStore = Depends(get_vector_store),
) -> DocumentListResponse:
    service = DocumentService(session=db, settings=settings, vector_store=vector_store)
    docs = await service.list_documents(current_user.id)
    return DocumentListResponse(documents=[DocumentResponse.model_validate(d) for d in docs])


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    vector_store: ChromaVectorStore = Depends(get_vector_store),
) -> DocumentResponse:
    service = DocumentService(session=db, settings=settings, vector_store=vector_store)
    doc = await service.get_document(document_id, current_user.id)
    return DocumentResponse.model_validate(doc)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    vector_store: ChromaVectorStore = Depends(get_vector_store),
) -> Response:
    service = DocumentService(session=db, settings=settings, vector_store=vector_store)
    await service.delete_document(document_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
