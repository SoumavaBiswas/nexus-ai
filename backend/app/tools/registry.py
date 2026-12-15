"""Central tool registry with schema validation, permissions, and execution timeouts."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from pydantic import ValidationError

from app.tools.schemas import ToolContext, ToolDefinition, ToolOutput

logger = logging.getLogger(__name__)


class ToolRegistry:
    """Manages registered tools and enforces input validation, permissions, and timeouts."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, definition: ToolDefinition) -> None:
        if not definition.enabled:
            logger.info("Skipping disabled tool: %s", definition.name)
            return
        self._tools[definition.name] = definition
        logger.debug("Registered tool: %s", definition.name)

    def unregister(self, name: str) -> None:
        self._tools.pop(name, None)

    def get(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def has_tools(self) -> bool:
        return bool(self._tools)

    def list_names(self) -> list[str]:
        return sorted(self._tools.keys())

    def list_schemas(self) -> list[dict[str, Any]]:
        """Return JSON schemas for all enabled tools for the agent classifier."""
        schemas: list[dict[str, Any]] = []
        for name in sorted(self._tools.keys()):
            tool = self._tools[name]
            schemas.append(
                {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.input_schema.model_json_schema(),
                }
            )
        return schemas

    async def execute(
        self,
        name: str,
        arguments: dict[str, Any],
        *,
        user_id: str,
        conversation_id: str,
        document_ids: list[str] | None = None,
        permissions: frozenset[str] | None = None,
    ) -> dict[str, Any]:
        """Validate, authorize, and run a tool with a hard timeout."""
        tool = self._tools.get(name)
        if tool is None:
            return ToolOutput(
                status="error",
                error=f"Unknown or disabled tool '{name}'.",
                summary=f"Tool '{name}' is not available.",
                untrusted=False,
            ).model_dump()

        ctx = ToolContext(
            user_id=user_id,
            conversation_id=conversation_id,
            document_ids=document_ids,
            permissions=permissions
            if permissions is not None
            else frozenset({"tools:read", "tools:search", "documents:read"}),
        )

        missing_perms = tool.required_permissions - ctx.permissions
        if missing_perms:
            return ToolOutput(
                status="error",
                error="Insufficient permissions to invoke this tool.",
                summary=f"Permission denied for '{name}'.",
                untrusted=False,
            ).model_dump()

        try:
            validated_input = tool.input_schema.model_validate(arguments or {})
        except ValidationError as exc:
            first_err = exc.errors()[0].get("msg", "Invalid arguments") if exc.errors() else "Invalid arguments"
            return ToolOutput(
                status="error",
                error=f"Invalid arguments for tool '{name}': {first_err}",
                summary=f"Invalid input for '{name}'.",
                untrusted=False,
            ).model_dump()

        try:
            result = await asyncio.wait_for(
                tool.handler(validated_input, ctx),
                timeout=tool.timeout_seconds,
            )
            result.untrusted = tool.untrusted_output
            return result.model_dump()
        except TimeoutError:
            logger.warning("Tool '%s' timed out after %.1fs", name, tool.timeout_seconds)
            return ToolOutput(
                status="error",
                error=f"Tool '{name}' timed out after {tool.timeout_seconds:.0f}s.",
                summary=f"Tool '{name}' timed out.",
                untrusted=False,
            ).model_dump()
        except Exception as exc:
            logger.warning("Tool '%s' execution error: %s", name, type(exc).__name__)
            return ToolOutput(
                status="error",
                error=f"Tool '{name}' failed to execute.",
                summary=f"Tool '{name}' failed.",
                untrusted=False,
            ).model_dump()
