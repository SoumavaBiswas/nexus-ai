"""Typed LangGraph state definition (strictly JSON/msgpack serializable for PostgreSQL checkpoints)."""

from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    """Serializable state persisted across LangGraph nodes and PostgreSQL checkpoints."""

    # Identity & routing
    user_id: str
    conversation_id: str
    model_alias: str
    user_message: str
    document_ids: list[str]

    # Loaded context
    conversation_history: list[dict[str, Any]]
    relevant_memories: list[dict[str, Any]]

    # Classification & tool orchestration
    intent: str
    requires_tools: bool
    planned_tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    tool_call_count: int
    max_tool_calls: int
    processed_context: str

    # Output & persistence
    assistant_response: str
    persisted_message_id: str | None
    error: str | None
