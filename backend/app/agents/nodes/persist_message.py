"""Node: Persist final assistant message to PostgreSQL."""

from __future__ import annotations

import uuid
from typing import Any

from app.agents.runtime import AgentRuntime
from app.agents.state import AgentState
from app.db.repositories.conversation_repo import ConversationRepository


def make_persist_message_node(runtime: AgentRuntime):
    async def persist_message(state: AgentState) -> dict[str, Any]:
        content = (state.get("assistant_response") or "").strip()
        if not content:
            return {"persisted_message_id": None}

        repo = ConversationRepository(runtime.db)
        tool_summary = [
            {
                "call_id": r.get("call_id"),
                "tool_name": r.get("tool_name"),
                "arguments": r.get("arguments", {}),
                "status": r.get("status"),
                "summary": r.get("summary") or r.get("error") or "",
                "duration_ms": r.get("duration_ms"),
            }
            for r in (state.get("tool_results") or [])
        ]

        msg = await repo.add_message(
            conversation_id=uuid.UUID(state["conversation_id"]),
            user_id=uuid.UUID(state["user_id"]),
            role="assistant",
            content=content,
            tool_calls=tool_summary,
            citations=list(state.get("citations") or []),
            metadata={
                "model_alias": state.get("model_alias"),
                "intent": state.get("intent", "chat"),
                "memory_count": len(state.get("relevant_memories") or []),
                "partial_error": state.get("error"),
            },
        )
        await runtime.db.commit()
        return {"persisted_message_id": str(msg.id)}

    return persist_message
