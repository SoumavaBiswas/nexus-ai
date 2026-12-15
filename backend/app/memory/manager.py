"""High-level MemoryManager coordinating extraction, consolidation, retrieval, and user controls."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.db.models.memory import UserMemory
from app.db.repositories.conversation_repo import ConversationRepository
from app.db.repositories.memory_repo import MemoryRepository
from app.llm.gateway import LLMGateway
from app.memory.consolidation import ExistingMemorySnapshot, plan_consolidation
from app.memory.extraction import MemoryExtractor
from app.memory.retrieval import MemoryRetriever
from app.memory.schemas import MemoryUpdateInput

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ExtractionSummary:
    created: int = 0
    updated: int = 0
    deleted: int = 0
    skipped: int = 0


class MemoryManager:
    """Coordinates user-isolated memory CRUD and asynchronous post-conversation extraction."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        llm_gateway: LLMGateway | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.session = session
        self.repo = MemoryRepository(session)
        self.conv_repo = ConversationRepository(session)
        self.llm_gateway = llm_gateway
        self.settings = settings
        self.retriever = MemoryRetriever()

    async def list_memories(
        self,
        user_id: uuid.UUID,
        *,
        category: str | None = None,
    ) -> list[UserMemory]:
        return await self.repo.list_for_user(user_id, category=category)

    async def update_memory(
        self,
        memory_id: uuid.UUID,
        user_id: uuid.UUID,
        payload: MemoryUpdateInput,
    ) -> UserMemory:
        existing = await self.repo.get_for_user(memory_id, user_id)
        if existing is None:
            raise NotFoundError("Memory not found.", code="memory_not_found")

        target_cat = payload.category if payload.category is not None else existing.category
        target_key = payload.key if payload.key is not None else existing.key
        if (target_cat, target_key) != (existing.category, existing.key):
            collision = await self.repo.get_by_category_key(user_id, target_cat, target_key)
            if collision is not None and collision.id != existing.id:
                raise ConflictError(
                    f"Memory '{target_cat}.{target_key}' already exists.",
                    code="memory_key_conflict",
                )

        # When a user explicitly corrects a memory, default confidence to 1.0 unless specified
        new_confidence = payload.confidence if payload.confidence is not None else 1.0
        updated = await self.repo.update_for_user(
            memory_id,
            user_id,
            category=payload.category,
            key=payload.key,
            value=payload.value if payload.value is not None else ...,
            confidence=new_confidence,
        )
        assert updated is not None
        await self.session.commit()
        return updated

    async def delete_memory(self, memory_id: uuid.UUID, user_id: uuid.UUID) -> None:
        deleted = await self.repo.delete_for_user(memory_id, user_id)
        if not deleted:
            raise NotFoundError("Memory not found.", code="memory_not_found")
        await self.session.commit()

    async def extract_and_consolidate_for_conversation(
        self,
        *,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> ExtractionSummary:
        """Extract durable user memories from a conversation and consolidate into PostgreSQL."""
        if self.llm_gateway is None or self.settings is None:
            raise RuntimeError("MemoryManager requires llm_gateway and settings for extraction.")

        messages = await self.conv_repo.list_messages(conversation_id, user_id, limit=10)
        if not messages:
            return ExtractionSummary()

        serialized_msgs: list[dict[str, Any]] = [
            {"role": m.role, "content": m.content}
            for m in messages
            if m.role in ("user", "assistant")
        ]

        existing_rows = await self.repo.list_for_user(user_id, limit=200)
        existing_snapshots = [
            ExistingMemorySnapshot(
                id=str(r.id),
                category=r.category,
                key=r.key,
                value=r.value,
                confidence=r.confidence,
            )
            for r in existing_rows
        ]
        existing_brief = [
            {"category": r.category, "key": r.key, "value": r.value} for r in existing_rows[:30]
        ]

        extractor = MemoryExtractor(self.llm_gateway, self.settings)
        candidates = await extractor.extract_from_messages(
            serialized_msgs,
            existing_memories=existing_brief,
        )
        if not candidates:
            return ExtractionSummary()

        actions = plan_consolidation(candidates, existing_snapshots)
        summary = ExtractionSummary()

        for act in actions:
            if act.operation == "create":
                await self.repo.upsert(
                    user_id=user_id,
                    category=act.candidate.category,
                    key=act.candidate.key,
                    value=act.candidate.value,
                    confidence=act.candidate.confidence,
                    source_conversation_id=conversation_id,
                )
                summary.created += 1
            elif act.operation == "update":
                await self.repo.upsert(
                    user_id=user_id,
                    category=act.candidate.category,
                    key=act.candidate.key,
                    value=act.candidate.value,
                    confidence=act.candidate.confidence,
                    source_conversation_id=conversation_id,
                )
                summary.updated += 1
            elif act.operation == "delete" and act.existing_id:
                deleted = await self.repo.delete_for_user(uuid.UUID(act.existing_id), user_id)
                if deleted:
                    summary.deleted += 1
            else:
                summary.skipped += 1

        await self.session.commit()
        logger.info(
            "Memory extraction completed (user=%s, conv=%s): created=%d updated=%d deleted=%d skipped=%d",
            user_id,
            conversation_id,
            summary.created,
            summary.updated,
            summary.deleted,
            summary.skipped,
        )
        return summary
