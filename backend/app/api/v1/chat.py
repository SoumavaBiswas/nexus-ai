"""SSE streaming chat endpoint."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.api.deps import (
    get_app_settings,
    get_checkpointer,
    get_current_user,
    get_llm_gateway,
    get_memory_retriever,
    get_post_turn_hook,
    get_redis_client,
    get_tool_registry,
)
from app.cache.redis_client import RedisClient
from app.core.config import Settings
from app.core.exceptions import RateLimitError
from app.db.models.user import User
from app.db.session import get_db
from app.llm.gateway import LLMGateway
from app.services.chat_service import ChatService

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatStreamRequest(BaseModel):
    conversation_id: uuid.UUID | None = None
    message: str = Field(default="", max_length=16000)
    model_alias: str | None = Field(default=None, max_length=64)
    regenerate: bool = False
    document_ids: list[uuid.UUID] | None = None


@router.post("/stream")
async def stream_chat(
    payload: ChatStreamRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    llm_gateway: LLMGateway = Depends(get_llm_gateway),
    redis_client: RedisClient = Depends(get_redis_client),
    checkpointer=Depends(get_checkpointer),
    tool_registry=Depends(get_tool_registry),
    memory_retriever=Depends(get_memory_retriever),
    post_turn_hook=Depends(get_post_turn_hook),
) -> EventSourceResponse:
    allowed, _remaining = await redis_client.check_rate_limit(
        f"ratelimit:chat:{current_user.id}",
        limit=settings.rate_limit_requests_per_minute,
        window_seconds=60,
    )
    if not allowed:
        raise RateLimitError("Too many chat requests. Please wait a moment and try again.")

    service = ChatService(
        db=db,
        llm_gateway=llm_gateway,
        settings=settings,
        checkpointer=checkpointer,
        tool_registry=tool_registry,
        memory_retriever=memory_retriever,
        post_turn_hook=post_turn_hook,
    )

    conversation, user_message_id, effective_message, resolved_model = await service.prepare_turn(
        user_id=current_user.id,
        message=payload.message,
        conversation_id=payload.conversation_id,
        model_alias=payload.model_alias,
        regenerate=payload.regenerate,
    )

    return EventSourceResponse(
        service.stream_prepared(
            request=request,
            user_id=current_user.id,
            conversation=conversation,
            user_message_id=user_message_id,
            effective_message=effective_message,
            resolved_model=resolved_model,
            document_ids=payload.document_ids,
        ),
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
