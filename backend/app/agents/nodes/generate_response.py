"""Node: Generate streaming assistant response via LiteLLM Gateway."""

from __future__ import annotations

import json
import logging
from typing import Any

from app.agents.runtime import AgentRuntime
from app.agents.state import AgentState
from app.core.exceptions import ExternalServiceError
from app.llm.prompts import BASE_SYSTEM_PROMPT

logger = logging.getLogger(__name__)


def _build_llm_messages(state: AgentState) -> list[dict[str, Any]]:
    system_parts = [BASE_SYSTEM_PROMPT]

    memories = state.get("relevant_memories") or []
    if memories:
        mem_lines = [
            f"- {m.get('category', 'general')}.{m.get('key', 'fact')} = "
            f"{json.dumps(m.get('value'), ensure_ascii=False)} "
            f"(confidence={m.get('confidence', 0.8):.2f})"
            for m in memories
        ]
        system_parts.append(
            "<user_memory>\nRelevant known facts and preferences for this user:\n"
            + "\n".join(mem_lines)
            + "\n</user_memory>"
        )

    processed_context = (state.get("processed_context") or "").strip()
    if processed_context:
        system_parts.append(
            "Tool execution results for the current user request are provided below. "
            "Use them to ground your response and cite sources as [1], [2], etc. when applicable.\n\n"
            + processed_context
        )

    messages: list[dict[str, Any]] = [{"role": "system", "content": "\n\n".join(system_parts)}]

    # Include prior conversation turns (avoid duplicating the latest user message if already persisted)
    history = list(state.get("conversation_history") or [])
    current_user_msg = state["user_message"]
    if history and history[-1].get("role") == "user" and history[-1].get("content") == current_user_msg:
        messages.extend(history)
    else:
        messages.extend(history)
        messages.append({"role": "user", "content": current_user_msg})

    return messages


def make_generate_response_node(runtime: AgentRuntime):
    async def generate_response(state: AgentState) -> dict[str, Any]:
        messages = _build_llm_messages(state)
        chunks: list[str] = []

        try:
            async for delta in runtime.llm_gateway.stream_text(
                messages=messages,
                model_alias=state.get("model_alias", runtime.settings.litellm_default_model),
            ):
                chunks.append(delta)
                await runtime.emit("text_delta", {"delta": delta})
        except ExternalServiceError as exc:
            logger.error("LLM generation failed: %s", exc.code)
            partial = "".join(chunks)
            if partial:
                return {"assistant_response": partial, "error": exc.message}
            return {"assistant_response": "", "error": exc.message}
        except Exception as exc:
            logger.exception("Unexpected error during response generation: %s", type(exc).__name__)
            partial = "".join(chunks)
            return {
                "assistant_response": partial,
                "error": "Failed to generate assistant response.",
            }

        return {
            "assistant_response": "".join(chunks),
            "error": None,
        }

    return generate_response
