"""Unit tests for security primitives, logging redaction, and model registry."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from app.core.config import Settings
from app.core.exceptions import BadRequestError, UnauthorizedError
from app.core.logging import redact_secrets
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.llm.model_registry import list_models, resolve_model_alias


def test_password_hashing_and_verification() -> None:
    password = "SuperSecurePassword123!"
    hashed = hash_password(password)
    assert hashed != password
    assert verify_password(password, hashed) is True
    assert verify_password("WrongPassword123!", hashed) is False
    assert verify_password("", hashed) is False


def test_jwt_create_and_decode_roundtrip(test_settings: Settings) -> None:
    user_id = uuid.uuid4()
    token, expires_in = create_access_token(user_id, "alice@example.com", settings=test_settings)
    assert expires_in == test_settings.jwt_access_token_expire_minutes * 60

    payload = decode_access_token(token, settings=test_settings)
    assert payload["sub"] == str(user_id)
    assert payload["email"] == "alice@example.com"
    assert payload["type"] == "access"


def test_jwt_expired_token_rejected(test_settings: Settings) -> None:
    user_id = uuid.uuid4()
    token, _ = create_access_token(
        user_id,
        "expired@example.com",
        settings=test_settings,
        expires_delta=timedelta(seconds=-10),
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(token, settings=test_settings)


def test_jwt_wrong_secret_rejected(test_settings: Settings) -> None:
    user_id = uuid.uuid4()
    token, _ = create_access_token(user_id, "alice@example.com", settings=test_settings)
    other_settings = Settings(
        jwt_secret_key="different-secret-key-at-least-32-characters-long"
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(token, settings=other_settings)


def test_secret_redaction_in_logs() -> None:
    fake_groq = "gsk_" + "testfake00000001"
    fake_tavily = "tvly-" + "testfake00000002"
    fake_litellm = "sk-" + "nexus-testfake0003"
    sample = (
        f"Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.def "
        f"groq={fake_groq} tavily={fake_tavily} litellm={fake_litellm}"
    )
    redacted = redact_secrets(sample)
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert fake_groq not in redacted
    assert fake_tavily not in redacted
    assert fake_litellm not in redacted
    assert "[REDACTED]" in redacted


def test_model_registry_resolution() -> None:
    aliases = {m.alias for m in list_models()}
    assert "nexus-chat" in aliases
    assert resolve_model_alias(None) == "nexus-chat"
    assert resolve_model_alias("nexus-chat") == "nexus-chat"
    assert resolve_model_alias("nexus-fast") == "nexus-fast"

    with pytest.raises(BadRequestError):
        resolve_model_alias("groq/llama-3.3-70b-versatile")
