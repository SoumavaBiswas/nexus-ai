"""Persistent user memory inspection, editing, and deletion endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models.user import User
from app.db.session import get_db
from app.memory.manager import MemoryManager
from app.memory.schemas import MemoryRecord, MemoryUpdateInput

router = APIRouter(prefix="/memories", tags=["memories"])


class MemoryListResponse(BaseModel):
    memories: list[MemoryRecord]


@router.get("", response_model=MemoryListResponse)
async def list_memories(
    category: str | None = Query(default=None, max_length=64),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryListResponse:
    manager = MemoryManager(db)
    rows = await manager.list_memories(current_user.id, category=category)
    return MemoryListResponse(memories=[MemoryRecord.model_validate(r) for r in rows])


@router.patch("/{memory_id}", response_model=MemoryRecord)
async def update_memory(
    memory_id: uuid.UUID,
    payload: MemoryUpdateInput,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MemoryRecord:
    manager = MemoryManager(db)
    updated = await manager.update_memory(memory_id, current_user.id, payload)
    return MemoryRecord.model_validate(updated)


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    manager = MemoryManager(db)
    await manager.delete_memory(memory_id, current_user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
