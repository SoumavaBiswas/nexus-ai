"""Integration tests for authentication, health, models, and repository ownership isolation."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.repositories.conversation_repo import ConversationRepository
from app.db.repositories.document_repo import DocumentRepository
from app.db.repositories.memory_repo import MemoryRepository
from app.db.repositories.user_repo import UserRepository


@pytest.mark.asyncio
async def test_health_endpoint(client: AsyncClient) -> None:
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["services"]["database"] == "up"
    assert "X-Request-ID" in resp.headers


@pytest.mark.asyncio
async def test_register_login_and_me_flow(client: AsyncClient) -> None:
    # Register
    reg_resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "password": "StrongPassword123!",
            "full_name": "Alice Engineer",
        },
    )
    assert reg_resp.status_code == 201
    reg_data = reg_resp.json()
    assert reg_data["token_type"] == "bearer"
    assert reg_data["user"]["email"] == "alice@example.com"
    assert "hashed_password" not in reg_data["user"]
    token = reg_data["access_token"]

    # Duplicate register fails with 409
    dup_resp = await client.post(
        "/api/v1/auth/register",
        json={"email": "ALICE@example.com", "password": "StrongPassword123!"},
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"]["code"] == "email_exists"

    # Protected /me endpoint
    me_resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "alice@example.com"

    # Login with correct credentials
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["access_token"]

    # Login with wrong password fails
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    # Unauthenticated access rejected
    no_auth = await client.get("/api/v1/auth/me")
    assert no_auth.status_code == 401


@pytest.mark.asyncio
async def test_models_endpoint_requires_auth(client: AsyncClient) -> None:
    unauth = await client.get("/api/v1/models")
    assert unauth.status_code == 401

    reg = await client.post(
        "/api/v1/auth/register",
        json={"email": "models@example.com", "password": "StrongPassword123!"},
    )
    token = reg.json()["access_token"]
    resp = await client.get("/api/v1/models", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    aliases = [m["alias"] for m in resp.json()["models"]]
    assert "nexus-chat" in aliases


@pytest.mark.asyncio
async def test_repository_user_ownership_isolation(db_session: AsyncSession) -> None:
    users = UserRepository(db_session)
    user_a = await users.create(email="a@example.com", hashed_password=hash_password("Password123!"))
    user_b = await users.create(email="b@example.com", hashed_password=hash_password("Password123!"))

    conv_repo = ConversationRepository(db_session)
    conv_a = await conv_repo.create(user_id=user_a.id, title="User A Secret Chat")

    doc_repo = DocumentRepository(db_session)
    doc_a = await doc_repo.create(
        user_id=user_a.id,
        original_filename="secret.pdf",
        stored_filename="uuid-secret.pdf",
        content_type="application/pdf",
        file_size=1024,
        sha256_hash="a" * 64,
        storage_path="/tmp/uuid-secret.pdf",
    )

    mem_repo = MemoryRepository(db_session)
    mem_a, created = await mem_repo.upsert(
        user_id=user_a.id,
        category="preferences",
        key="response_style",
        value="concise",
        confidence=0.95,
    )
    assert created is True
    await db_session.commit()

    # User B cannot access, update, or delete User A's resources
    assert await conv_repo.get_for_user(conv_a.id, user_b.id) is None
    assert await conv_repo.update_for_user(conv_a.id, user_b.id, title="Hijacked") is None
    assert await conv_repo.delete_for_user(conv_a.id, user_b.id) is False

    assert await doc_repo.get_for_user(doc_a.id, user_b.id) is None
    assert await doc_repo.delete_for_user(doc_a.id, user_b.id) is None

    assert await mem_repo.get_for_user(mem_a.id, user_b.id) is None
    assert await mem_repo.update_for_user(mem_a.id, user_b.id, value="hacked") is None
    assert await mem_repo.delete_for_user(mem_a.id, user_b.id) is False

    # User A still owns all resources intact
    assert (await conv_repo.get_for_user(conv_a.id, user_a.id)) is not None
    assert (await doc_repo.get_for_user(doc_a.id, user_a.id)) is not None
    assert (await mem_repo.get_for_user(mem_a.id, user_a.id)) is not None
