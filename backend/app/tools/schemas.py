"""Tool schemas, execution context, and standardized tool result models."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from pydantic import BaseModel, Field


@dataclass(slots=True)
class ToolContext:
    """Authenticated execution context supplied to every tool invocation."""

    user_id: str
    conversation_id: str
    document_ids: list[str] | None = None
    permissions: frozenset[str] = field(
        default_factory=lambda: frozenset({"tools:read", "tools:search", "documents:read"})
    )


class ToolCitation(BaseModel):
    source_type: str = Field(..., pattern="^(web|document)$")
    title: str
    url: str | None = None
    document_id: str | None = None
    filename: str | None = None
    page_number: int | None = None
    snippet: str = ""


class ToolOutput(BaseModel):
    status: str = Field(default="success", pattern="^(success|error)$")
    output: str = ""
    summary: str = ""
    citations: list[ToolCitation] = Field(default_factory=list)
    untrusted: bool = True
    error: str | None = None


ToolHandler = Callable[[BaseModel, ToolContext], Awaitable[ToolOutput]]


@dataclass(slots=True)
class ToolDefinition:
    """Metadata and handler for a registered tool."""

    name: str
    description: str
    input_schema: type[BaseModel]
    handler: ToolHandler
    timeout_seconds: float = 20.0
    required_permissions: frozenset[str] = field(default_factory=lambda: frozenset({"tools:read"}))
    untrusted_output: bool = True
    enabled: bool = True
