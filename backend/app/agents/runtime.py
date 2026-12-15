"""Runtime dependency container passed to LangGraph nodes outside checkpointed state."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.llm.gateway import LLMGateway

EventEmitFn = Callable[[str, dict[str, Any]], Awaitable[None]]


class ToolRegistryProtocol(Protocol):
    """Minimal tool registry contract consumed by the agent graph."""

    def list_schemas(self) -> list[dict[str, Any]]: ...
    def has_tools(self) -> bool: ...
    async def execute(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        user_id: str,
        conversation_id: str,
        document_ids: list[str] | None = None,
    ) -> dict[str, Any]: ...


class MemoryRetrieverProtocol(Protocol):
    """Minimal memory retrieval contract consumed by the agent graph."""

    async def retrieve_relevant(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        query: str,
        limit: int = 8,
    ) -> list[dict[str, Any]]: ...


async def _noop_emit(_event: str, _data: dict[str, Any]) -> None:
    return None


@dataclass(slots=True)
class AgentRuntime:
    """Non-serializable runtime services injected into graph node closures."""

    db: AsyncSession
    llm_gateway: LLMGateway
    settings: Settings
    emit: EventEmitFn = field(default=_noop_emit)
    tool_registry: ToolRegistryProtocol | None = None
    memory_retriever: MemoryRetrieverProtocol | None = None
