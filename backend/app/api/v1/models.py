"""Model alias listing endpoint (exposes internal aliases only, never provider keys)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.db.models.user import User
from app.llm.model_registry import list_models

router = APIRouter(prefix="/models", tags=["models"])


class ModelInfoResponse(BaseModel):
    alias: str
    display_name: str
    description: str
    supports_tools: bool
    supports_streaming: bool
    is_default: bool


class ModelsListResponse(BaseModel):
    models: list[ModelInfoResponse]


@router.get("", response_model=ModelsListResponse)
async def get_available_models(
    _: User = Depends(get_current_user),
) -> ModelsListResponse:
    specs = list_models()
    return ModelsListResponse(
        models=[
            ModelInfoResponse(
                alias=spec.alias,
                display_name=spec.display_name,
                description=spec.description,
                supports_tools=spec.supports_tools,
                supports_streaming=spec.supports_streaming,
                is_default=spec.is_default,
            )
            for spec in specs
        ]
    )
