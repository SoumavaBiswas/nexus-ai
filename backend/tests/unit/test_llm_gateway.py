"""Unit tests for LiteLLM OpenAI-compatible gateway wrapper and failure handling."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from openai import APIConnectionError, APIStatusError, APITimeoutError

from app.core.config import Settings
from app.core.exceptions import ExternalServiceError
from app.llm.gateway import LLMGateway


@pytest.mark.asyncio
async def test_gateway_complete_success(test_settings: Settings) -> None:
    gateway = LLMGateway(test_settings)
    fake_resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="Hello from LiteLLM!"))]
    )
    gateway._client.chat.completions.create = AsyncMock(return_value=fake_resp)  # type: ignore[method-assign]

    result = await gateway.complete([{"role": "user", "content": "Hi"}], model_alias="nexus-chat")
    assert result == "Hello from LiteLLM!"
    await gateway.close()


@pytest.mark.asyncio
async def test_gateway_handles_timeout(test_settings: Settings) -> None:
    gateway = LLMGateway(test_settings)
    req = httpx.Request("POST", "http://127.0.0.1:4999/v1/chat/completions")
    gateway._client.chat.completions.create = AsyncMock(  # type: ignore[method-assign]
        side_effect=APITimeoutError(request=req)
    )

    with pytest.raises(ExternalServiceError) as exc_info:
        await gateway.complete([{"role": "user", "content": "Hi"}])
    assert exc_info.value.code == "llm_timeout"
    await gateway.close()


@pytest.mark.asyncio
async def test_gateway_handles_connection_error(test_settings: Settings) -> None:
    gateway = LLMGateway(test_settings)
    req = httpx.Request("POST", "http://127.0.0.1:4999/v1/chat/completions")
    gateway._client.chat.completions.create = AsyncMock(  # type: ignore[method-assign]
        side_effect=APIConnectionError(request=req)
    )

    with pytest.raises(ExternalServiceError) as exc_info:
        await gateway.complete([{"role": "user", "content": "Hi"}])
    assert exc_info.value.code == "llm_unreachable"
    await gateway.close()


@pytest.mark.asyncio
async def test_gateway_handles_provider_status_error(test_settings: Settings) -> None:
    gateway = LLMGateway(test_settings)
    req = httpx.Request("POST", "http://127.0.0.1:4999/v1/chat/completions")
    resp = httpx.Response(503, request=req)
    gateway._client.chat.completions.create = AsyncMock(  # type: ignore[method-assign]
        side_effect=APIStatusError("Service Unavailable", response=resp, body=None)
    )

    with pytest.raises(ExternalServiceError) as exc_info:
        await gateway.complete([{"role": "user", "content": "Hi"}])
    assert exc_info.value.code == "llm_provider_error"
    await gateway.close()
