"""FastAPI dependency injection helpers for auth, database, cache, checkpointer, RAG, and LLM gateway."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.cache.redis_client import RedisClient
from app.core.config import Settings, get_settings
from app.core.exceptions import UnauthorizedError
from app.core.security import decode_access_token
from app.db.models.user import User
from app.db.session import get_db
from app.llm.gateway import LLMGateway
from app.rag.vector_store import ChromaVectorStore
from app.services.auth_service import AuthService

_bearer_scheme = HTTPBearer(auto_error=False)


def get_app_settings() -> Settings:
    return get_settings()


def get_llm_gateway(request: Request) -> LLMGateway:
    gateway: LLMGateway | None = getattr(request.app.state, "llm_gateway", None)
    if gateway is None:
        gateway = LLMGateway(get_settings())
        request.app.state.llm_gateway = gateway
    return gateway


def get_redis_client(request: Request) -> RedisClient:
    client: RedisClient | None = getattr(request.app.state, "redis", None)
    if client is None:
        client = RedisClient(get_settings().redis_url)
        request.app.state.redis = client
    return client


def get_vector_store(request: Request) -> ChromaVectorStore:
    store: ChromaVectorStore | None = getattr(request.app.state, "vector_store", None)
    if store is None:
        store = ChromaVectorStore(get_settings())
        request.app.state.vector_store = store
    return store


def get_document_task_dispatcher(request: Request) -> Any:
    return getattr(request.app.state, "document_task_dispatcher", None)


def get_checkpointer(request: Request) -> Any:
    return getattr(request.app.state, "checkpointer", None)


def get_tool_registry(request: Request) -> Any:
    return getattr(request.app.state, "tool_registry", None)


def get_memory_retriever(request: Request) -> Any:
    return getattr(request.app.state, "memory_retriever", None)


def get_post_turn_hook(request: Request) -> Any:
    return getattr(request.app.state, "post_turn_hook", None)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> User:
    """Authenticate Bearer JWT and resolve the owning User record.

    NEVER trust user_id passed in request payloads; always derive identity here.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Authentication credentials were not provided.")

    payload = decode_access_token(credentials.credentials, settings=settings)
    user_id = uuid.UUID(str(payload["sub"]))
    service = AuthService(db, settings=settings)
    return await service.get_user_by_id(user_id)
