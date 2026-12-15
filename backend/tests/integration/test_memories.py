"""Integration tests for persistent user memory extraction, cross-conversation retrieval, and CRUD isolation."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.memory.manager import MemoryManager
from app.memory.retrieval import MemoryRetriever
from tests.integration.test_conversations_and_chat import parse_sse_events, register_user


@pytest.mark.asyncio
async def test_memory_extraction_cross_conversation_influence_and_crud_isolation(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    headers_a = await register_user(client, "mem_a@example.com")
    headers_b = await register_user(client, "mem_b@example.com")

    me_a = (await client.get("/api/v1/auth/me", headers=headers_a)).json()["id"]
    app = client._transport.app  # type: ignore[attr-defined]
    app.state.memory_retriever = MemoryRetriever()

    # Conversation 1: User A shares durable facts & preferences
    async def fake_stream_conv1(*_args: Any, **_kwargs: Any) -> AsyncIterator[str]:
        yield "Got it! I will keep examples in Python and stay concise."

    app.state.llm_gateway.stream_text = fake_stream_conv1
    conv1_resp = await client.post(
        "/api/v1/chat/stream",
        json={"message": "I prefer Python for backend work and like concise responses."},
        headers=headers_a,
    )
    assert conv1_resp.status_code == 200
    conv1_events = parse_sse_events(conv1_resp.text)
    conv1_id = conv1_events[0][1]["conversation_id"]

    # Simulate Celery extraction task running after Conversation 1
    async def fake_extract_complete(*_args: Any, **_kwargs: Any) -> str:
        return json.dumps(
            {
                "memories": [
                    {
                        "category": "technical",
                        "key": "preferred_programming_language",
                        "value": "Python",
                        "confidence": 0.95,
                    },
                    {
                        "category": "preferences",
                        "key": "response_style",
                        "value": "concise",
                        "confidence": 0.92,
                    },
                ]
            }
        )

    app.state.llm_gateway.complete = fake_extract_complete
    manager = MemoryManager(db_session, llm_gateway=app.state.llm_gateway, settings=test_settings)
    summary = await manager.extract_and_consolidate_for_conversation(
        user_id=uuid.UUID(me_a),
        conversation_id=uuid.UUID(conv1_id),
    )
    assert summary.created == 2

    # Verify GET /api/v1/memories returns memories with provenance for User A, empty for User B
    list_a = await client.get("/api/v1/memories", headers=headers_a)
    assert list_a.status_code == 200
    mems_a = list_a.json()["memories"]
    assert len(mems_a) == 2
    assert all(m["source_conversation_id"] == conv1_id for m in mems_a)

    list_b = await client.get("/api/v1/memories", headers=headers_b)
    assert list_b.status_code == 200
    assert list_b.json()["memories"] == []

    # Conversation 2 (brand new conversation!): verify relevant user memories are injected into prompt
    captured_messages: list[dict[str, Any]] = []

    async def capture_stream_conv2(messages: list[dict[str, Any]], **_kwargs: Any) -> AsyncIterator[str]:
        captured_messages.extend(messages)
        yield "Here is a concise Python FastAPI example."

    app.state.llm_gateway.stream_text = capture_stream_conv2
    conv2_resp = await client.post(
        "/api/v1/chat/stream",
        json={"message": "Show me how to write a simple API endpoint."},
        headers=headers_a,
    )
    assert conv2_resp.status_code == 200
    system_prompt = captured_messages[0]["content"]
    assert "<user_memory>" in system_prompt
    assert "preferred_programming_language" in system_prompt
    assert "Python" in system_prompt
    assert "concise" in system_prompt

    # User A can edit/correct a memory via PATCH; User B gets 404
    lang_mem = next(m for m in mems_a if m["key"] == "preferred_programming_language")
    mem_id = lang_mem["id"]

    assert (
        await client.patch(
            f"/api/v1/memories/{mem_id}",
            json={"value": "Rust"},
            headers=headers_b,
        )
    ).status_code == 404
    assert (await client.delete(f"/api/v1/memories/{mem_id}", headers=headers_b)).status_code == 404

    patch_resp = await client.patch(
        f"/api/v1/memories/{mem_id}",
        json={"value": "TypeScript"},
        headers=headers_a,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["value"] == "TypeScript"
    assert patch_resp.json()["confidence"] == 1.0

    # User A can delete a memory via DELETE
    del_resp = await client.delete(f"/api/v1/memories/{mem_id}", headers=headers_a)
    assert del_resp.status_code == 204
    remaining = (await client.get("/api/v1/memories", headers=headers_a)).json()["memories"]
    assert len(remaining) == 1
