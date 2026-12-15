"""UserMemory repository with strict per-user ownership enforcement."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.memory import UserMemory


class MemoryRepository:
    """Data access layer for structured persistent user memories."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        category: str | None = None,
        limit: int = 200,
    ) -> list[UserMemory]:
        stmt = select(UserMemory).where(UserMemory.user_id == user_id)
        if category:
            stmt = stmt.where(UserMemory.category == category)
        stmt = stmt.order_by(desc(UserMemory.updated_at), desc(UserMemory.created_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_for_user(self, memory_id: uuid.UUID, user_id: uuid.UUID) -> UserMemory | None:
        stmt = select(UserMemory).where(
            UserMemory.id == memory_id,
            UserMemory.user_id == user_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_category_key(
        self,
        user_id: uuid.UUID,
        category: str,
        key: str,
    ) -> UserMemory | None:
        stmt = select(UserMemory).where(
            UserMemory.user_id == user_id,
            UserMemory.category == category,
            UserMemory.key == key,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def upsert(
        self,
        *,
        user_id: uuid.UUID,
        category: str,
        key: str,
        value: Any,
        confidence: float,
        source_conversation_id: uuid.UUID | None = None,
    ) -> tuple[UserMemory, bool]:
        """Insert or update a user memory. Returns (memory, created_flag)."""
        existing = await self.get_by_category_key(user_id, category, key)
        if existing is not None:
            existing.value = value
            existing.confidence = confidence
            if source_conversation_id is not None:
                existing.source_conversation_id = source_conversation_id
            await self.session.flush()
            await self.session.refresh(existing)
            return existing, False

        memory = UserMemory(
            user_id=user_id,
            category=category,
            key=key,
            value=value,
            confidence=confidence,
            source_conversation_id=source_conversation_id,
        )
        self.session.add(memory)
        await self.session.flush()
        await self.session.refresh(memory)
        return memory, True

    async def update_for_user(
        self,
        memory_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        category: str | None = None,
        key: str | None = None,
        value: Any = ...,
        confidence: float | None = None,
    ) -> UserMemory | None:
        memory = await self.get_for_user(memory_id, user_id)
        if memory is None:
            return None
        if category is not None:
            memory.category = category
        if key is not None:
            memory.key = key
        if value is not ...:
            memory.value = value
        if confidence is not None:
            memory.confidence = confidence
        await self.session.flush()
        await self.session.refresh(memory)
        return memory

    async def delete_for_user(self, memory_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        memory = await self.get_for_user(memory_id, user_id)
        if memory is None:
            return False
        await self.session.delete(memory)
        await self.session.flush()
        return True
