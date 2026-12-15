"""Shared pytest fixtures for Nexus AI backend unit and integration tests."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.cache.redis_client import RedisClient
from app.core.config import Settings
from app.db.base import Base
from app.db.session import get_db
from app.llm.gateway import LLMGateway
from app.main import create_app

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://nexus_test:nexus_test@127.0.0.1:5439/nexus_test",
)
TEST_CHECKPOINT_URL = os.environ.get(
    "TEST_CHECKPOINT_URL",
    "postgresql://nexus_test:nexus_test@127.0.0.1:5439/nexus_test",
)


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    return Settings(
        app_env="test",
        jwt_secret_key="test-secret-key-at-least-32-characters-long-12345",
        database_url=TEST_DATABASE_URL,
        checkpoint_database_url=TEST_CHECKPOINT_URL,
        redis_url="redis://127.0.0.1:6399/0",
        litellm_base_url="http://127.0.0.1:4999/v1",
        litellm_virtual_key="sk-test-virtual-key",
        langsmith_tracing=False,
        upload_dir="/tmp/nexus_test_uploads",
        chroma_persist_dir="/tmp/nexus_test_chroma",
    )


@pytest_asyncio.fixture
async def db_engine(test_settings: Settings) -> AsyncGenerator[AsyncEngine, None]:
    engine = create_async_engine(test_settings.database_url, pool_pre_ping=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE TABLE user_memories, documents, messages, conversations, users RESTART IDENTITY CASCADE"
            )
        )
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine: AsyncEngine) -> AsyncGenerator[AsyncSession, None]:
    factory = async_sessionmaker(bind=db_engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session


@pytest_asyncio.fixture
async def client(
    test_settings: Settings,
    db_engine: AsyncEngine,
) -> AsyncGenerator[AsyncClient, None]:
    app = create_app(test_settings)
    factory = async_sessionmaker(bind=db_engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    mock_redis = RedisClient(test_settings.redis_url)
    mock_redis.ping = AsyncMock(return_value=True)  # type: ignore[method-assign]
    mock_redis.check_rate_limit = AsyncMock(return_value=(True, 59))  # type: ignore[method-assign]

    mock_gateway = LLMGateway(test_settings)
    mock_gateway.check_health = AsyncMock(return_value=True)  # type: ignore[method-assign]

    app.state.redis = mock_redis
    app.state.llm_gateway = mock_gateway
    app.dependency_overrides[get_db] = override_get_db

    # Ensure health check uses test engine
    import app.db.session as db_session_module

    original_factory = db_session_module._session_factory
    db_session_module._session_factory = factory

    try:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as ac:
            yield ac
    finally:
        db_session_module._session_factory = original_factory
        await mock_gateway.close()
