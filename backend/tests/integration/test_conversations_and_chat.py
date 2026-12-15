"""Integration tests for conversations CRUD, SSE streaming, LangGraph checkpoints, and isolation."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.agents.checkpointer import PostgresCheckpointerManager
from app.core.config import Settings
from app.core.exceptions import ExternalServiceError


def parse_sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    """Parse raw SSE response text into a list of (event_name, json_payload)."""
    events: list[tuple[str, dict[str, Any]]] = []
    current_event = "message"
    data_lines: list[str] = []

    for raw_line in body.splitlines():
        line = raw_line.rstrip("\r")
        if not line:
            if data_lines:
                payload = json.loads("\n".join(data_lines))
                events.append((current_event, payload))
                current_event = "message"
                data_lines = []
            continue
        if line.startswith("event:"):
            current_event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())

    if data_lines:
        events.append((current_event, json.loads("\n".join(data_lines))))
    return events


async def register_user(client: AsyncClient, email: str) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": email.split("@")[0]},
    )
    assert resp.status_code == 201
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_conversation_crud_and_user_isolation(client: AsyncClient) -> None:
    headers_a = await register_user(client, "conv_a@example.com")
    headers_b = await register_user(client, "conv_b@example.com")

    # Create
    create_resp = await client.post(
        "/api/v1/conversations",
        json={"title": "Architecture Planning", "model_alias": "nexus-chat"},
        headers=headers_a,
    )
    assert create_resp.status_code == 201
    conv_id = create_resp.json()["id"]
    assert create_resp.json()["title"] == "Architecture Planning"

    # List for A shows 1, list for B shows 0
    list_a = await client.get("/api/v1/conversations", headers=headers_a)
    assert len(list_a.json()["conversations"]) == 1
    list_b = await client.get("/api/v1/conversations", headers=headers_b)
    assert len(list_b.json()["conversations"]) == 0

    # User B cannot read, rename, or delete User A's conversation
    assert (await client.get(f"/api/v1/conversations/{conv_id}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/conversations/{conv_id}",
            json={"title": "Hijacked"},
            headers=headers_b,
        )
    ).status_code == 404
    assert (await client.delete(f"/api/v1/conversations/{conv_id}", headers=headers_b)).status_code == 404

    # User A renames and deletes cleanly
    patch_resp = await client.patch(
        f"/api/v1/conversations/{conv_id}",
        json={"title": "Renamed Chat"},
        headers=headers_a,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["title"] == "Renamed Chat"

    del_resp = await client.delete(f"/api/v1/conversations/{conv_id}", headers=headers_a)
    assert del_resp.status_code == 204
    assert (await client.get(f"/api/v1/conversations/{conv_id}", headers=headers_a)).status_code == 404


@pytest.mark.asyncio
async def test_chat_sse_streaming_persistence_and_postgres_checkpoints(
    client: AsyncClient,
    test_settings: Settings,
    db_engine: AsyncEngine,
) -> None:
    headers = await register_user(client, "streamer@example.com")

    # Attach real PostgreSQL checkpointer to the test app
    checkpointer_mgr = PostgresCheckpointerManager(test_settings.checkpoint_database_url)
    saver = await checkpointer_mgr.start()
    app = client._transport.app  # type: ignore[attr-defined]
    app.state.checkpointer = saver

    # Mock LiteLLM streaming response
    async def fake_stream_text(*_args: Any, **_kwargs: Any) -> AsyncIterator[str]:
        for chunk in ["Hello ", "from ", "Nexus AI!"]:
            yield chunk

    app.state.llm_gateway.stream_text = fake_stream_text

    try:
        resp = await client.post(
            "/api/v1/chat/stream",
            json={"message": "Say hello to me", "model_alias": "nexus-chat"},
            headers=headers,
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]

        events = parse_sse_events(resp.text)
        event_names = [e[0] for e in events]
        assert event_names[0] == "message_start"
        assert "text_delta" in event_names
        assert event_names[-1] == "completion"

        start_data = events[0][1]
        conv_id = start_data["conversation_id"]
        deltas = "".join(data["delta"] for name, data in events if name == "text_delta")
        assert deltas == "Hello from Nexus AI!"

        completion_data = events[-1][1]
        assert completion_data["content"] == "Hello from Nexus AI!"
        assert completion_data["message_id"] is not None

        # Verify persistence in PostgreSQL messages table
        detail = await client.get(f"/api/v1/conversations/{conv_id}", headers=headers)
        assert detail.status_code == 200
        msgs = detail.json()["messages"]
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"
        assert msgs[0]["content"] == "Say hello to me"
        assert msgs[1]["role"] == "assistant"
        assert msgs[1]["content"] == "Hello from Nexus AI!"

        # Verify LangGraph checkpoint was persisted in PostgreSQL
        async with db_engine.connect() as conn:
            row = await conn.execute(
                text("SELECT COUNT(*) FROM checkpoints WHERE thread_id LIKE :pattern"),
                {"pattern": f"%:conv:{conv_id}"},
            )
            checkpoint_count = row.scalar_one()
            assert checkpoint_count >= 1

        # Verify regenerate replaces last assistant message cleanly
        async def fake_regen_stream(*_args: Any, **_kwargs: Any) -> AsyncIterator[str]:
            yield "Regenerated greeting!"

        app.state.llm_gateway.stream_text = fake_regen_stream
        regen_resp = await client.post(
            "/api/v1/chat/stream",
            json={"conversation_id": conv_id, "message": "", "regenerate": True},
            headers=headers,
        )
        assert regen_resp.status_code == 200
        regen_events = parse_sse_events(regen_resp.text)
        assert regen_events[-1][0] == "completion"
        assert regen_events[-1][1]["content"] == "Regenerated greeting!"

        detail_after = await client.get(f"/api/v1/conversations/{conv_id}", headers=headers)
        msgs_after = detail_after.json()["messages"]
        assert len(msgs_after) == 2
        assert msgs_after[1]["content"] == "Regenerated greeting!"
    finally:
        await checkpointer_mgr.stop()


@pytest.mark.asyncio
async def test_chat_stream_llm_timeout_emits_error_event(client: AsyncClient) -> None:
    headers = await register_user(client, "timeout@example.com")
    app = client._transport.app  # type: ignore[attr-defined]

    async def failing_stream(*_args: Any, **_kwargs: Any) -> AsyncIterator[str]:
        raise ExternalServiceError("The language model stream timed out.", code="llm_timeout")
        yield ""  # pragma: no cover

    app.state.llm_gateway.stream_text = failing_stream

    resp = await client.post(
        "/api/v1/chat/stream",
        json={"message": "Will this time out?"},
        headers=headers,
    )
    assert resp.status_code == 200
    events = parse_sse_events(resp.text)
    event_names = [e[0] for e in events]
    assert "message_start" in event_names
    assert "error" in event_names
    error_payload = next(data for name, data in events if name == "error")
    assert "timed out" in error_payload["message"].lower()


@pytest.mark.asyncio
async def test_chat_stream_rejects_other_users_conversation(client: AsyncClient) -> None:
    headers_a = await register_user(client, "owner@example.com")
    headers_b = await register_user(client, "intruder@example.com")

    conv = await client.post("/api/v1/conversations", json={"title": "Private"}, headers=headers_a)
    conv_id = conv.json()["id"]

    resp = await client.post(
        "/api/v1/chat/stream",
        json={"conversation_id": conv_id, "message": "Trying to inject"},
        headers=headers_b,
    )
    assert resp.status_code == 404
