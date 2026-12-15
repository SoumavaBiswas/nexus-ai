"""Failure-scenario and security resilience integration tests (Section 16 & 17)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from pydantic import BaseModel

from app.cache.redis_client import RedisClient
from app.core.exceptions import ExternalServiceError
from app.tools.registry import ToolRegistry
from app.tools.schemas import ToolContext, ToolDefinition, ToolOutput
from tests.integration.test_conversations_and_chat import parse_sse_events, register_user


@pytest.mark.asyncio
async def test_provider_failure_emits_sse_error_without_leaking_internals(
    client: AsyncClient,
) -> None:
    headers = await register_user(client, "prov_fail@example.com")
    app = client._transport.app  # type: ignore[attr-defined]

    async def broken_provider(*_args: Any, **_kwargs: Any) -> AsyncIterator[str]:
        raise ExternalServiceError(
            "The language model provider returned an error.",
            code="llm_provider_error",
        )
        yield ""  # pragma: no cover

    app.state.llm_gateway.stream_text = broken_provider

    resp = await client.post(
        "/api/v1/chat/stream",
        json={"message": "Hello"},
        headers=headers,
    )
    assert resp.status_code == 200
    events = parse_sse_events(resp.text)
    error_events = [data for name, data in events if name == "error"]
    assert len(error_events) >= 1
    assert "provider" in error_events[0]["message"].lower()


@pytest.mark.asyncio
async def test_tool_failure_recovers_gracefully_and_still_streams_answer(
    client: AsyncClient,
) -> None:
    headers = await register_user(client, "tool_fail@example.com")
    app = client._transport.app  # type: ignore[attr-defined]

    class BoomInput(BaseModel):
        query: str

    async def boom_handler(_params: BaseModel, _ctx: ToolContext) -> ToolOutput:
        raise RuntimeError("Upstream dependency exploded with internal_secret_token")

    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="boom_tool",
            description="Tool that fails",
            input_schema=BoomInput,
            handler=boom_handler,
            timeout_seconds=5.0,
        )
    )
    app.state.tool_registry = registry

    async def fake_classify(*_args: Any, **_kwargs: Any) -> str:
        return json.dumps(
            {
                "intent": "web_search",
                "requires_tools": True,
                "tool_calls": [{"name": "boom_tool", "arguments": {"query": "test"}}],
            }
        )

    async def fake_stream(*_args: Any, **_kwargs: Any) -> AsyncIterator[str]:
        yield "The lookup tool failed, so I could not verify live data."

    app.state.llm_gateway.complete = fake_classify
    app.state.llm_gateway.stream_text = fake_stream

    resp = await client.post(
        "/api/v1/chat/stream",
        json={"message": "Check boom tool"},
        headers=headers,
    )
    assert resp.status_code == 200
    events = parse_sse_events(resp.text)
    names = [e[0] for e in events]
    assert "tool_start" in names
    assert "tool_result" in names
    assert names[-1] == "completion"
    # Verify internal exception details never leaked
    assert "internal_secret_token" not in resp.text
    tool_res_payload = next(data for name, data in events if name == "tool_result")
    assert tool_res_payload["status"] == "error"


@pytest.mark.asyncio
async def test_redis_unavailable_degrades_gracefully(client: AsyncClient) -> None:
    headers = await register_user(client, "redis_down@example.com")
    app = client._transport.app  # type: ignore[attr-defined]

    # Point Redis client to an unreachable local port
    app.state.redis = RedisClient("redis://127.0.0.1:6399/0")

    health = await client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["services"]["redis"] == "down"
    assert health.json()["status"] == "ok"  # DB is up; Redis degrades gracefully

    async def fake_stream(*_args: Any, **_kwargs: Any) -> AsyncIterator[str]:
        yield "Still works without Redis!"

    app.state.llm_gateway.stream_text = fake_stream
    chat_resp = await client.post(
        "/api/v1/chat/stream",
        json={"message": "Does chat work if Redis is down?"},
        headers=headers,
    )
    assert chat_resp.status_code == 200
    events = parse_sse_events(chat_resp.text)
    assert events[-1][0] == "completion"


@pytest.mark.asyncio
async def test_database_failure_reports_degraded_health_safely(client: AsyncClient) -> None:
    with patch("app.api.v1.health.check_db_connection", new=AsyncMock(return_value=False)):
        resp = await client.get("/api/v1/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "degraded"
        assert data["services"]["database"] == "down"


@pytest.mark.asyncio
async def test_rate_limit_exceeded_returns_429(client: AsyncClient) -> None:
    headers = await register_user(client, "ratelimit@example.com")
    app = client._transport.app  # type: ignore[attr-defined]
    app.state.redis.check_rate_limit = AsyncMock(return_value=(False, 0))

    resp = await client.post(
        "/api/v1/chat/stream",
        json={"message": "Spam request"},
        headers=headers,
    )
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "rate_limit_exceeded"


@pytest.mark.asyncio
async def test_malformed_classifier_output_falls_back_to_direct_chat(
    client: AsyncClient,
) -> None:
    headers = await register_user(client, "malformed@example.com")
    app = client._transport.app  # type: ignore[attr-defined]

    class DummyInput(BaseModel):
        q: str

    async def dummy_handler(_p: BaseModel, _c: ToolContext) -> ToolOutput:
        return ToolOutput(status="success", output="ok")

    reg = ToolRegistry()
    reg.register(ToolDefinition(name="dummy", description="dummy", input_schema=DummyInput, handler=dummy_handler))
    app.state.tool_registry = reg

    async def malformed_classifier(*_args: Any, **_kwargs: Any) -> str:
        return "SORRY I CANNOT OUTPUT JSON <broken>"

    async def fake_stream(*_args: Any, **_kwargs: Any) -> AsyncIterator[str]:
        yield "Direct fallback answer."

    app.state.llm_gateway.complete = malformed_classifier
    app.state.llm_gateway.stream_text = fake_stream

    resp = await client.post(
        "/api/v1/chat/stream",
        json={"message": "Hello anyway"},
        headers=headers,
    )
    assert resp.status_code == 200
    events = parse_sse_events(resp.text)
    assert events[-1][0] == "completion"
    assert events[-1][1]["content"] == "Direct fallback answer."
