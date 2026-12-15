"""Node: Load Conversation Context from PostgreSQL."""

from __future__ import annotations

import uuid
from typing import Any

from app.agents.runtime import AgentRuntime
from app.agents.state import AgentState
from app.db.repositories.conversation_repo import ConversationRepository

MAX_HISTORY_MESSAGES = 20


def make_load_context_node(runtime: AgentRuntime):
    async def load_context(state: AgentState) -> dict[str, Any]:
        repo = ConversationRepository(runtime.db)
        conv_id = uuid.UUID(state["conversation_id"])
        user_id = uuid.UUID(state["user_id"])
        messages = await repo.list_messages(conv_id, user_id, limit=MAX_HISTORY_MESSAGES)

        history: list[dict[str, Any]] = []
        for msg in messages:
            if msg.role in ("user", "assistant"):
                history.append({"role": msg.role, "content": msg.content})

        return {
            "conversation_history": history,
            "tool_call_count": 0,
            "tool_results": [],
            "citations": [],
            "error": None,
        }

    return load_context
