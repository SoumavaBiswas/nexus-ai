"""Conversation management REST APIs with strict per-user isolation."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models.user import User
from app.db.session import get_db
from app.services.conversation_service import ConversationService

router = APIRouter(prefix="/conversations", tags=["conversations"])


class CreateConversationRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    model_alias: str | None = Field(default=None, max_length=64)


class UpdateConversationRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    model_alias: str | None = Field(default=None, max_length=64)


class MessageResponse(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    sequence_number: int
    tool_calls: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationSummaryResponse(BaseModel):
    id: uuid.UUID
    title: str
    model_alias: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConversationDetailResponse(ConversationSummaryResponse):
    messages: list[MessageResponse] = Field(default_factory=list)


class ConversationListResponse(BaseModel):
    conversations: list[ConversationSummaryResponse]


@router.get("", response_model=ConversationListResponse)
async def list_conversations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationListResponse:
    service = ConversationService(db)
    conversations = await service.list_conversations(current_user.id, limit=limit, offset=offset)
    return ConversationListResponse(
        conversations=[ConversationSummaryResponse.model_validate(c) for c in conversations]
    )


@router.post("", response_model=ConversationSummaryResponse, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: CreateConversationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationSummaryResponse:
    service = ConversationService(db)
    conv = await service.create_conversation(
        current_user.id,
        title=payload.title,
        model_alias=payload.model_alias,
    )
    return ConversationSummaryResponse.model_validate(conv)


@router.get("/{conversation_id}", response_model=ConversationDetailResponse)
async def get_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationDetailResponse:
    service = ConversationService(db)
    conv = await service.get_conversation(conversation_id, current_user.id, include_messages=True)
    return ConversationDetailResponse(
        id=conv.id,
        title=conv.title,
        model_alias=conv.model_alias,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[MessageResponse.model_validate(m) for m in conv.messages],
    )


@router.patch("/{conversation_id}", response_model=ConversationSummaryResponse)
async def update_conversation(
    conversation_id: uuid.UUID,
    payload: UpdateConversationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ConversationSummaryResponse:
    service = ConversationService(db)
    conv = await service.update_conversation(
        conversation_id,
        current_user.id,
        title=payload.title,
        model_alias=payload.model_alias,
    )
    return ConversationSummaryResponse.model_validate(conv)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    service = ConversationService(db)
    await service.delete_conversation(conversation_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
