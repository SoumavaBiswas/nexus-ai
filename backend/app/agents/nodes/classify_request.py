"""Node: Classify User Request and decide whether tools are required."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from app.agents.runtime import AgentRuntime
from app.agents.state import AgentState

logger = logging.getLogger(__name__)


class PlannedToolCall(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class ClassificationDecision(BaseModel):
    intent: str = Field(default="chat", max_length=64)
    requires_tools: bool = False
    tool_calls: list[PlannedToolCall] = Field(default_factory=list)


CLASSIFIER_SYSTEM_PROMPT = """You are a strict request router for Nexus AI.
Given the user's message, recent conversation context, and the list of available tools, decide whether any tool is needed to answer accurately.

Rules:
1. Return ONLY a valid JSON object matching this exact schema:
   {"intent": "<chat|calculation|datetime|web_search|document_qa|multi_tool>", "requires_tools": <true|false>, "tool_calls": [{"name": "<tool_name>", "arguments": {...}}]}
2. Use `calculator` for exact arithmetic or numerical expressions.
3. Use `datetime` for current date, time, day of week, or timezone queries.
4. Use `web_search` for current events, recent facts, live information, or explicit web lookups.
5. Use `document_search` whenever the user asks about their uploaded documents, files, PDFs, DOCX, notes, or explicitly references attached documents (or when document_ids are provided).
6. For general knowledge, coding help, greetings, creative writing, or questions answerable directly from conversation history/memory, set requires_tools=false and tool_calls=[].
7. Never invent tool names that are not in the available tools list. Never exceed the maximum tool call limit.
"""


def parse_classification_json(
    raw_text: str,
    allowed_tool_names: set[str],
    max_tool_calls: int,
) -> ClassificationDecision:
    """Parse and validate LLM classification JSON defensively."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    else:
        brace_start = cleaned.find("{")
        brace_end = cleaned.rfind("}")
        if brace_start != -1 and brace_end != -1 and brace_end > brace_start:
            cleaned = cleaned[brace_start : brace_end + 1]

    try:
        data = json.loads(cleaned)
        decision = ClassificationDecision.model_validate(data)
    except (json.JSONDecodeError, ValidationError):
        return ClassificationDecision(intent="chat", requires_tools=False, tool_calls=[])

    filtered_calls = [
        call for call in decision.tool_calls if call.name in allowed_tool_names
    ][:max_tool_calls]

    return ClassificationDecision(
        intent=decision.intent,
        requires_tools=bool(decision.requires_tools and filtered_calls),
        tool_calls=filtered_calls,
    )


_TRIVIAL_CHAT_RE = re.compile(
    r"^(hi|hey|hello|yo|hola|sup|good\s+(morning|afternoon|evening)|thanks?|thank\s+you|ok|okay|cool|great|bye|goodbye)[!.,?\s]*$",
    re.IGNORECASE,
)


def is_trivial_direct_chat(user_message: str, document_ids: list[str]) -> bool:
    """Fast-path simple greetings/acknowledgements to skip an extra classifier LLM round-trip."""
    if document_ids:
        return False
    return bool(_TRIVIAL_CHAT_RE.match(user_message.strip()))


def make_classify_request_node(runtime: AgentRuntime):
    async def classify_request(state: AgentState) -> dict[str, Any]:
        max_calls = state.get("max_tool_calls", runtime.settings.agent_max_tool_calls)
        if runtime.tool_registry is None or not runtime.tool_registry.has_tools():
            return {
                "intent": "chat",
                "requires_tools": False,
                "planned_tool_calls": [],
            }

        doc_ids = state.get("document_ids") or []
        if is_trivial_direct_chat(state["user_message"], doc_ids):
            return {
                "intent": "chat",
                "requires_tools": False,
                "planned_tool_calls": [],
            }

        tool_schemas = runtime.tool_registry.list_schemas()
        allowed_names = {schema["name"] for schema in tool_schemas}

        recent_snippet = state.get("conversation_history", [])[-4:]
        router_user_prompt = json.dumps(
            {
                "user_message": state["user_message"],
                "attached_document_ids": doc_ids,
                "recent_messages": recent_snippet,
                "available_tools": tool_schemas,
                "max_tool_calls": max_calls,
            },
            ensure_ascii=False,
        )

        try:
            raw_output = await runtime.llm_gateway.complete(
                messages=[
                    {"role": "system", "content": CLASSIFIER_SYSTEM_PROMPT},
                    {"role": "user", "content": router_user_prompt},
                ],
                model_alias=runtime.settings.litellm_fast_model,
                temperature=0.0,
                max_tokens=512,
            )
            decision = parse_classification_json(raw_output, allowed_names, max_calls)
        except Exception as exc:
            logger.warning("Classification failed; falling back to direct chat: %s", type(exc).__name__)
            decision = ClassificationDecision(intent="chat", requires_tools=False, tool_calls=[])

        # Safety fallback: if user explicitly scoped document_ids and classifier missed document_search
        if doc_ids and "document_search" in allowed_names and not any(
            c.name == "document_search" for c in decision.tool_calls
        ):
            decision.tool_calls.insert(
                0,
                PlannedToolCall(
                    name="document_search",
                    arguments={"query": state["user_message"], "document_ids": doc_ids},
                ),
            )
            decision.tool_calls = decision.tool_calls[:max_calls]
            decision.requires_tools = True
            decision.intent = "document_qa"

        return {
            "intent": decision.intent,
            "requires_tools": decision.requires_tools,
            "planned_tool_calls": [call.model_dump() for call in decision.tool_calls],
        }

    return classify_request
