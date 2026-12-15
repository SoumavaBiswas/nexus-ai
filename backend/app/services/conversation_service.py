"""Conversation CRUD service with strict per-user ownership validation."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.db.models.conversation import Conversation
from app.db.repositories.conversation_repo import ConversationRepository
from app.llm.model_registry import resolve_model_alias


class ConversationService:
    """Enforces authenticated user ownership on all conversation operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = ConversationRepository(session)

    async def list_conversations(
        self,
        user_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Conversation]:
        return await self.repo.list_for_user(user_id, limit=limit, offset=offset)

    async def create_conversation(
        self,
        user_id: uuid.UUID,
        *,
        title: str | None = None,
        model_alias: str | None = None,
    ) -> Conversation:
        resolved_model = resolve_model_alias(model_alias)
        conv = await self.repo.create(
            user_id=user_id,
            title=title or "New Conversation",
            model_alias=resolved_model,
        )
        await self.session.commit()
        return conv

    async def get_conversation(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        include_messages: bool = True,
    ) -> Conversation:
        conv = await self.repo.get_for_user(
            conversation_id,
            user_id,
            include_messages=include_messages,
        )
        if conv is None:
            raise NotFoundError("Conversation not found.", code="conversation_not_found")
        return conv

    async def update_conversation(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        title: str | None = None,
        model_alias: str | None = None,
    ) -> Conversation:
        resolved_model = resolve_model_alias(model_alias) if model_alias is not None else None
        conv = await self.repo.update_for_user(
            conversation_id,
            user_id,
            title=title,
            model_alias=resolved_model,
        )
        if conv is None:
            raise NotFoundError("Conversation not found.", code="conversation_not_found")
        await self.session.commit()
        return conv

    async def delete_conversation(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        deleted = await self.repo.delete_for_user(conversation_id, user_id)
        if not deleted:
            raise NotFoundError("Conversation not found.", code="conversation_not_found")
        await self.session.commit()
