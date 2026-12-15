"""Web search tool powered by Tavily with source citation preservation."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from pydantic import BaseModel, Field
from tavily import TavilyClient

from app.tools.schemas import ToolCitation, ToolContext, ToolDefinition, ToolOutput

logger = logging.getLogger(__name__)


class WebSearchInput(BaseModel):
    query: str = Field(..., min_length=2, max_length=400, description="Web search query.")
    max_results: int = Field(default=5, ge=1, le=8, description="Maximum number of results to return.")


def build_web_search_tool(
    api_key: str,
    *,
    timeout_seconds: float = 20.0,
    client_override: Any = None,
) -> ToolDefinition:
    async def _handle_web_search(params: BaseModel, _ctx: ToolContext) -> ToolOutput:
        assert isinstance(params, WebSearchInput)
        if client_override is None and (not api_key or api_key.startswith("your_")):
            return ToolOutput(
                status="error",
                error="Web search is not configured (missing TAVILY_API_KEY).",
                summary="Web search unavailable.",
                untrusted=False,
            )

        client = client_override or TavilyClient(api_key=api_key)

        try:
            response: dict[str, Any] = await asyncio.to_thread(
                client.search,
                query=params.query,
                max_results=params.max_results,
                search_depth="basic",
                include_answer=False,
            )
        except Exception as exc:
            logger.warning("Tavily web search failed: %s", type(exc).__name__)
            return ToolOutput(
                status="error",
                error="Web search provider failed to respond.",
                summary="Web search failed.",
                untrusted=False,
            )

        results = response.get("results") or []
        if not results:
            return ToolOutput(
                status="success",
                output="No relevant web search results were found.",
                summary="No web results found.",
                citations=[],
                untrusted=True,
            )

        lines: list[str] = []
        citations: list[ToolCitation] = []
        for idx, item in enumerate(results, start=1):
            title = str(item.get("title") or f"Result {idx}").strip()
            url = str(item.get("url") or "").strip() or None
            content = str(item.get("content") or "").strip()
            snippet = content[:300]
            lines.append(f"[{idx}] {title}\nURL: {url or 'N/A'}\nSnippet: {content[:800]}")
            citations.append(
                ToolCitation(
                    source_type="web",
                    title=title,
                    url=url,
                    snippet=snippet,
                )
            )

        return ToolOutput(
            status="success",
            output="\n\n".join(lines),
            summary=f"Found {len(results)} web result(s) for '{params.query[:40]}'",
            citations=citations,
            untrusted=True,
        )

    return ToolDefinition(
        name="web_search",
        description="Search the live web using Tavily for up-to-date information, news, and verifiable references.",
        input_schema=WebSearchInput,
        handler=_handle_web_search,
        timeout_seconds=timeout_seconds,
        required_permissions=frozenset({"tools:search"}),
        untrusted_output=True,
    )
