"""Single-agent LangGraph conversational workflow."""

from __future__ import annotations

from typing import Any, Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.agents.nodes.classify_request import make_classify_request_node
from app.agents.nodes.execute_tools import make_execute_tools_node
from app.agents.nodes.generate_response import make_generate_response_node
from app.agents.nodes.load_context import make_load_context_node
from app.agents.nodes.persist_message import make_persist_message_node
from app.agents.nodes.process_results import make_process_results_node
from app.agents.nodes.retrieve_memories import make_retrieve_memories_node
from app.agents.runtime import AgentRuntime
from app.agents.state import AgentState


def route_after_classification(
    state: AgentState,
) -> Literal["execute_tools", "generate_response"]:
    """Decide whether tool execution is required based on classification output."""
    requires_tools = bool(state.get("requires_tools"))
    planned = state.get("planned_tool_calls") or []
    call_count = int(state.get("tool_call_count", 0))
    max_calls = int(state.get("max_tool_calls", 5))
    if requires_tools and planned and call_count < max_calls:
        return "execute_tools"
    return "generate_response"


def build_agent_graph(
    runtime: AgentRuntime,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
):
    """Build and compile the P0 single-agent LangGraph state graph.

    Workflow:
      START -> load_context -> retrieve_memories -> classify_request
        --[requires_tools=True]--> execute_tools -> process_results -> generate_response
        --[requires_tools=False]-> generate_response
      generate_response -> persist_message -> END
    """
    graph = StateGraph(AgentState)

    graph.add_node("load_context", make_load_context_node(runtime))
    graph.add_node("retrieve_memories", make_retrieve_memories_node(runtime))
    graph.add_node("classify_request", make_classify_request_node(runtime))
    graph.add_node("execute_tools", make_execute_tools_node(runtime))
    graph.add_node("process_results", make_process_results_node(runtime))
    graph.add_node("generate_response", make_generate_response_node(runtime))
    graph.add_node("persist_message", make_persist_message_node(runtime))

    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "retrieve_memories")
    graph.add_edge("retrieve_memories", "classify_request")
    graph.add_conditional_edges(
        "classify_request",
        route_after_classification,
        {
            "execute_tools": "execute_tools",
            "generate_response": "generate_response",
        },
    )
    graph.add_edge("execute_tools", "process_results")
    graph.add_edge("process_results", "generate_response")
    graph.add_edge("generate_response", "persist_message")
    graph.add_edge("persist_message", END)

    return graph.compile(checkpointer=checkpointer)
