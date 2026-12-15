"""Node: Execute planned tools safely with timeouts, limits, and SSE events."""

from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from app.agents.runtime import AgentRuntime
from app.agents.state import AgentState

logger = logging.getLogger(__name__)


def make_execute_tools_node(runtime: AgentRuntime):
    async def execute_tools(state: AgentState) -> dict[str, Any]:
        planned = state.get("planned_tool_calls") or []
        max_calls = state.get("max_tool_calls", runtime.settings.agent_max_tool_calls)
        count = state.get("tool_call_count", 0)
        results: list[dict[str, Any]] = list(state.get("tool_results") or [])

        if runtime.tool_registry is None or not planned:
            return {"tool_results": results, "tool_call_count": count}

        for call in planned:
            if count >= max_calls:
                logger.warning("Reached max tool call limit (%d); skipping remaining tools.", max_calls)
                break

            tool_name = str(call.get("name", ""))
            arguments = call.get("arguments") if isinstance(call.get("arguments"), dict) else {}
            call_id = str(uuid.uuid4())
            count += 1

            await runtime.emit(
                "tool_start",
                {
                    "call_id": call_id,
                    "tool_name": tool_name,
                    "arguments": arguments,
                },
            )

            start = time.perf_counter()
            try:
                exec_result = await runtime.tool_registry.execute(
                    tool_name,
                    arguments,
                    user_id=state["user_id"],
                    conversation_id=state["conversation_id"],
                    document_ids=state.get("document_ids") or None,
                )
                duration_ms = round((time.perf_counter() - start) * 1000, 1)
                record = {
                    "call_id": call_id,
                    "tool_name": tool_name,
                    "arguments": arguments,
                    "status": exec_result.get("status", "success"),
                    "output": exec_result.get("output", ""),
                    "summary": exec_result.get("summary", ""),
                    "citations": exec_result.get("citations", []),
                    "untrusted": exec_result.get("untrusted", True),
                    "error": exec_result.get("error"),
                    "duration_ms": duration_ms,
                }
            except Exception as exc:
                duration_ms = round((time.perf_counter() - start) * 1000, 1)
                logger.warning("Tool '%s' raised unexpected error: %s", tool_name, type(exc).__name__)
                record = {
                    "call_id": call_id,
                    "tool_name": tool_name,
                    "arguments": arguments,
                    "status": "error",
                    "output": "",
                    "summary": f"Tool '{tool_name}' failed.",
                    "citations": [],
                    "untrusted": False,
                    "error": "Tool execution failed.",
                    "duration_ms": duration_ms,
                }

            results.append(record)
            await runtime.emit(
                "tool_result",
                {
                    "call_id": call_id,
                    "tool_name": tool_name,
                    "status": record["status"],
                    "summary": record["summary"] or record["error"] or "Completed",
                    "duration_ms": record["duration_ms"],
                },
            )

        return {
            "tool_results": results,
            "tool_call_count": count,
        }

    return execute_tools
