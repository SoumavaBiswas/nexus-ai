"""Internal model alias registry decouples application code from LLM providers."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.exceptions import BadRequestError


@dataclass(frozen=True, slots=True)
class ModelSpec:
    alias: str
    display_name: str
    description: str
    supports_tools: bool = True
    supports_streaming: bool = True
    is_default: bool = False


MODEL_REGISTRY: dict[str, ModelSpec] = {
    "nexus-chat": ModelSpec(
        alias="nexus-chat",
        display_name="Nexus Chat",
        description="Balanced general-purpose conversational and tool-using assistant.",
        supports_tools=True,
        supports_streaming=True,
        is_default=True,
    ),
    "nexus-fast": ModelSpec(
        alias="nexus-fast",
        display_name="Nexus Fast",
        description="Low-latency model for quick responses and lightweight tasks.",
        supports_tools=True,
        supports_streaming=True,
    ),
    "nexus-reasoning": ModelSpec(
        alias="nexus-reasoning",
        display_name="Nexus Reasoning",
        description="Higher-capacity model for complex analysis and multi-step reasoning.",
        supports_tools=True,
        supports_streaming=True,
    ),
}


def list_models() -> list[ModelSpec]:
    """Return all registered internal model aliases."""
    return list(MODEL_REGISTRY.values())


def resolve_model_alias(alias: str | None, default_alias: str = "nexus-chat") -> str:
    """Validate and return an approved internal model alias."""
    chosen = (alias or default_alias).strip()
    if chosen not in MODEL_REGISTRY:
        allowed = ", ".join(sorted(MODEL_REGISTRY.keys()))
        raise BadRequestError(
            f"Unsupported model alias '{chosen}'. Allowed aliases: {allowed}.",
            code="invalid_model_alias",
        )
    return chosen
