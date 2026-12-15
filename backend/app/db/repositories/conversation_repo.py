"""Conversation and Message repository with strict per-user ownership enforcement."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.conversation import Conversation
from app.db.models.message import Message


class ConversationRepository:
    """All queries require user_id to guarantee strict tenant/user isolation."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Conversation]:
        stmt = (
            select(Conversation)
            .where(Conversation.user_id == user_id)
            .order_by(desc(Conversation.updated_at), desc(Conversation.created_at))
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_for_user(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        include_messages: bool = False,
    ) -> Conversation | None:
        stmt = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
        if include_messages:
            stmt = stmt.options(selectinload(Conversation.messages))
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        title: str = "New Conversation",
        model_alias: str = "nexus-chat",
        metadata: dict[str, Any] | None = None,
    ) -> Conversation:
        conversation = Conversation(
            user_id=user_id,
            title=title.strip() or "New Conversation",
            model_alias=model_alias,
            metadata_=metadata or {},
        )
        self.session.add(conversation)
        await self.session.flush()
        await self.session.refresh(conversation)
        return conversation

    async def update_for_user(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        title: str | None = None,
        model_alias: str | None = None,
    ) -> Conversation | None:
        conversation = await self.get_for_user(conversation_id, user_id)
        if conversation is None:
            return None
        if title is not None:
            conversation.title = title.strip() or conversation.title
        if model_alias is not None:
            conversation.model_alias = model_alias
        conversation.updated_at = datetime.now(UTC)
        await self.session.flush()
        await self.session.refresh(conversation)
        return conversation

    async def delete_for_user(self, conversation_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        conversation = await self.get_for_user(conversation_id, user_id)
        if conversation is None:
            return False
        await self.session.delete(conversation)
        await self.session.flush()
        return True

    async def list_messages(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        limit: int | None = None,
    ) -> list[Message]:
        stmt = (
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
            .order_by(Message.sequence_number.asc(), Message.created_at.asc())
        )
        if limit is not None:
            # Fetch the most recent N messages while preserving ascending order
            subq = (
                select(Message)
                .where(
                    Message.conversation_id == conversation_id,
                    Message.user_id == user_id,
                )
                .order_by(Message.sequence_number.desc(), Message.created_at.desc())
                .limit(limit)
                .subquery()
            )
            stmt = select(Message).from_statement(
                select(subq).order_by(subq.c.sequence_number.asc(), subq.c.created_at.asc())
            )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def next_sequence_number(self, conversation_id: uuid.UUID) -> int:
        stmt = select(func.coalesce(func.max(Message.sequence_number), 0)).where(
            Message.conversation_id == conversation_id
        )
        result = await self.session.execute(stmt)
        current_max = result.scalar_one()
        return int(current_max) + 1

    async def add_message(
        self,
        *,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
        role: str,
        content: str,
        tool_calls: list[dict[str, Any]] | None = None,
        citations: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Message:
        seq = await self.next_sequence_number(conversation_id)
        msg = Message(
            conversation_id=conversation_id,
            user_id=user_id,
            role=role,
            content=content,
            sequence_number=seq,
            tool_calls=tool_calls or [],
            citations=citations or [],
            metadata_=metadata or {},
        )
        self.session.add(msg)
        # Touch conversation updated_at
        conversation = await self.get_for_user(conversation_id, user_id)
        if conversation is not None:
            conversation.updated_at = datetime.now(UTC)
        await self.session.flush()
        await self.session.refresh(msg)
        return msg

    async def delete_last_assistant_message(
        self,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        stmt = (
            select(Message)
            .where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
            .order_by(Message.sequence_number.desc())
            .limit(1)
        )
        result = await self.session.execute(stmt)
        last_msg = result.scalar_one_or_none()
        if last_msg is not None and last_msg.role == "assistant":
            await self.session.delete(last_msg)
            await self.session.flush()
            return True
        return False
