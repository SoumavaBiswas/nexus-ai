"""Pydantic schemas for persistent user memory extraction, consolidation, and APIs."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

ALLOWED_MEMORY_CATEGORIES: frozenset[str] = frozenset(
    {
        "preferences",
        "professional",
        "technical",
        "projects",
        "learning",
        "general",
    }
)

_SLUG_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


def normalize_slug(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_]+", "_", raw.strip().lower()).strip("_")
    return cleaned[:64]


class MemoryCandidate(BaseModel):
    """A single candidate durable memory produced by the LLM extractor."""

    category: str = Field(..., min_length=2, max_length=64)
    key: str = Field(..., min_length=2, max_length=128)
    value: Any
    confidence: float = Field(..., ge=0.0, le=1.0)
    action: str = Field(default="upsert", pattern="^(upsert|delete)$")

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        norm = normalize_slug(v)
        if norm not in ALLOWED_MEMORY_CATEGORIES:
            raise ValueError(f"Unsupported memory category '{v}'.")
        return norm

    @field_validator("key")
    @classmethod
    def validate_key(cls, v: str) -> str:
        norm = normalize_slug(v)
        if not _SLUG_RE.match(norm):
            raise ValueError(f"Invalid memory key '{v}'.")
        return norm


class MemoryExtractionPayload(BaseModel):
    """Structured LLM extraction response schema."""

    memories: list[MemoryCandidate] = Field(default_factory=list)


class MemoryRecord(BaseModel):
    """Serialized persistent user memory returned by APIs and retrieval."""

    id: uuid.UUID
    category: str
    key: str
    value: Any
    confidence: float
    source_conversation_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class MemoryUpdateInput(BaseModel):
    """User-initiated correction/edit payload for PATCH /api/v1/memories/{id}."""

    category: str | None = Field(default=None, min_length=2, max_length=64)
    key: str | None = Field(default=None, min_length=2, max_length=128)
    value: Any = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str | None) -> str | None:
        if v is None:
            return None
        norm = normalize_slug(v)
        if norm not in ALLOWED_MEMORY_CATEGORIES:
            raise ValueError(f"Unsupported memory category '{v}'.")
        return norm

    @field_validator("key")
    @classmethod
    def validate_key(cls, v: str | None) -> str | None:
        if v is None:
            return None
        norm = normalize_slug(v)
        if not _SLUG_RE.match(norm):
            raise ValueError(f"Invalid memory key '{v}'.")
        return norm
