"""Bootstrap the central ToolRegistry with all enabled P0 tools."""

from __future__ import annotations

from app.core.config import Settings
from app.rag.vector_store import ChromaVectorStore
from app.tools.productivity.calculator import build_calculator_tool
from app.tools.productivity.code_interpreter import build_code_interpreter_tool
from app.tools.productivity.datetime_tool import build_datetime_tool
from app.tools.registry import ToolRegistry
from app.tools.retrieval.document_search import build_document_search_tool
from app.tools.retrieval.web_search import build_web_search_tool


def build_default_tool_registry(
    settings: Settings,
    vector_store: ChromaVectorStore,
) -> ToolRegistry:
    """Create and populate the P0 tool registry."""
    registry = ToolRegistry()
    registry.register(build_calculator_tool(timeout_seconds=5.0))
    registry.register(build_datetime_tool(timeout_seconds=5.0))
    registry.register(
        build_web_search_tool(
            api_key=settings.tavily_api_key,
            timeout_seconds=settings.tool_default_timeout_seconds,
        )
    )
    registry.register(
        build_document_search_tool(
            vector_store=vector_store,
            timeout_seconds=settings.tool_default_timeout_seconds,
        )
    )
    # Intentionally disabled in P0 per Section 8.5 (no isolated sandbox)
    registry.register(build_code_interpreter_tool(enabled=settings.code_interpreter_enabled))
    return registry
