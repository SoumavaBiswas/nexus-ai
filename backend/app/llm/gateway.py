"""LiteLLM OpenAI-compatible gateway client.

Application code must communicate with LLMs ONLY through this gateway so that
switching providers (e.g. Groq -> OpenAI / Anthropic / Vertex) requires only
gateway configuration changes.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx
from langchain_openai import ChatOpenAI
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI

from app.core.config import Settings, get_settings
from app.core.exceptions import ExternalServiceError
from app.llm.model_registry import resolve_model_alias

logger = logging.getLogger(__name__)


class LLMGateway:
    """Provider-independent LLM gateway client communicating with LiteLLM Proxy."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client = AsyncOpenAI(
            base_url=self.settings.litellm_base_url,
            api_key=self.settings.litellm_virtual_key,
            timeout=self.settings.litellm_timeout_seconds,
            max_retries=self.settings.litellm_max_retries,
        )

    def get_chat_model(
        self,
        model_alias: str | None = None,
        *,
        temperature: float = 0.2,
        streaming: bool = True,
        timeout: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatOpenAI:
        """Create a LangChain ChatOpenAI client routed through LiteLLM Proxy."""
        resolved = resolve_model_alias(model_alias, self.settings.litellm_default_model)
        kwargs: dict[str, Any] = {
            "model": resolved,
            "base_url": self.settings.litellm_base_url,
            "api_key": self.settings.litellm_virtual_key,
            "temperature": temperature,
            "streaming": streaming,
            "timeout": timeout or self.settings.litellm_timeout_seconds,
            "max_retries": self.settings.litellm_max_retries,
        }
        if max_tokens is not None:
            kwargs["max_tokens"] = max_tokens
        return ChatOpenAI(**kwargs)

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        model_alias: str | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> str:
        """Execute a non-streaming chat completion via LiteLLM."""
        resolved = resolve_model_alias(model_alias, self.settings.litellm_default_model)
        params: dict[str, Any] = {
            "model": resolved,
            "messages": messages,
            "temperature": temperature,
        }
        if max_tokens is not None:
            params["max_tokens"] = max_tokens
        if response_format is not None:
            params["response_format"] = response_format

        try:
            response = await self._client.chat.completions.create(**params)
            if not response.choices:
                raise ExternalServiceError(
                    "LLM gateway returned an empty response.",
                    code="llm_empty_response",
                )
            return response.choices[0].message.content or ""
        except APITimeoutError as exc:
            logger.error("LiteLLM completion timeout (model=%s)", resolved)
            raise ExternalServiceError(
                "The language model request timed out. Please try again.",
                code="llm_timeout",
            ) from exc
        except APIConnectionError as exc:
            logger.error("LiteLLM connection error (model=%s): %s", resolved, type(exc).__name__)
            raise ExternalServiceError(
                "Unable to reach the LLM gateway.",
                code="llm_unreachable",
            ) from exc
        except APIStatusError as exc:
            logger.error("LiteLLM status error (model=%s, status=%s)", resolved, exc.status_code)
            raise ExternalServiceError(
                "The language model provider returned an error.",
                code="llm_provider_error",
            ) from exc

    async def stream_text(
        self,
        messages: list[dict[str, Any]],
        *,
        model_alias: str | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        """Stream text deltas from LiteLLM using OpenAI-compatible SSE."""
        resolved = resolve_model_alias(model_alias, self.settings.litellm_default_model)
        params: dict[str, Any] = {
            "model": resolved,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        if max_tokens is not None:
            params["max_tokens"] = max_tokens

        try:
            stream = await self._client.chat.completions.create(**params)
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except APITimeoutError as exc:
            logger.error("LiteLLM stream timeout (model=%s)", resolved)
            raise ExternalServiceError(
                "The language model stream timed out.",
                code="llm_timeout",
            ) from exc
        except APIConnectionError as exc:
            logger.error("LiteLLM stream connection error (model=%s)", resolved)
            raise ExternalServiceError(
                "Unable to reach the LLM gateway.",
                code="llm_unreachable",
            ) from exc
        except APIStatusError as exc:
            logger.error("LiteLLM stream status error (model=%s, status=%s)", resolved, exc.status_code)
            raise ExternalServiceError(
                "The language model provider returned an error.",
                code="llm_provider_error",
            ) from exc

    async def check_health(self) -> bool:
        """Check whether LiteLLM Proxy is reachable."""
        health_base = self.settings.litellm_base_url
        if health_base.endswith("/v1"):
            health_base = health_base[:-3]
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{health_base}/health/liveliness")
                return resp.status_code == 200
        except Exception:
            return False

    async def close(self) -> None:
        await self._client.close()
