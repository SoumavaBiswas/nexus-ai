"""Node: Retrieve Relevant User Memories."""

from __future__ import annotations

import logging
from typing import Any

from app.agents.runtime import AgentRuntime
from app.agents.state import AgentState

logger = logging.getLogger(__name__)


def make_retrieve_memories_node(runtime: AgentRuntime):
    async def retrieve_memories(state: AgentState) -> dict[str, Any]:
        if runtime.memory_retriever is None:
            return {"relevant_memories": []}

        try:
            memories = await runtime.memory_retriever.retrieve_relevant(
                session=runtime.db,
                user_id=state["user_id"],
                query=state["user_message"],
                limit=8,
            )
            return {"relevant_memories": memories}
        except Exception as exc:
            logger.warning("Memory retrieval failed gracefully: %s", type(exc).__name__)
            return {"relevant_memories": []}

    return retrieve_memories
