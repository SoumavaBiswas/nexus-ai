"""Health check endpoint reporting service dependency status."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import get_app_settings, get_llm_gateway, get_redis_client
from app.cache.redis_client import RedisClient
from app.core.config import Settings
from app.db.session import check_db_connection
from app.llm.gateway import LLMGateway

router = APIRouter(tags=["health"])


class ServiceHealth(BaseModel):
    database: str
    redis: str
    litellm: str


class HealthResponse(BaseModel):
    status: str
    app: str
    environment: str
    timestamp: datetime
    services: ServiceHealth


@router.get("/health", response_model=HealthResponse)
async def health_check(
    settings: Settings = Depends(get_app_settings),
    redis_client: RedisClient = Depends(get_redis_client),
    llm_gateway: LLMGateway = Depends(get_llm_gateway),
) -> HealthResponse:
    db_ok = await check_db_connection()
    redis_ok = await redis_client.ping()
    litellm_ok = await llm_gateway.check_health()

    overall = "ok" if db_ok else "degraded"
    return HealthResponse(
        status=overall,
        app=settings.app_name,
        environment=settings.app_env,
        timestamp=datetime.now(UTC),
        services=ServiceHealth(
            database="up" if db_ok else "down",
            redis="up" if redis_ok else "down",
            litellm="up" if litellm_ok else "down",
        ),
    )
