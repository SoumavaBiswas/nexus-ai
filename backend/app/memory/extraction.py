"""Structured LLM user memory extraction with schema validation and PII safety filters."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from pydantic import ValidationError

from app.core.config import Settings
from app.llm.gateway import LLMGateway
from app.memory.prompts import MEMORY_EXTRACTION_SYSTEM_PROMPT
from app.memory.schemas import MemoryCandidate, MemoryExtractionPayload

logger = logging.getLogger(__name__)

MIN_EXTRACTION_CONFIDENCE = 0.65

# Privacy guard: reject keys or values containing sensitive PII or credentials
_SENSITIVE_KEY_TOKENS: frozenset[str] = frozenset(
    {
        "password",
        "passwd",
        "secret",
        "api_key",
        "token",
        "ssn",
        "social_security",
        "credit_card",
        "card_number",
        "cvv",
        "bank_account",
        "routing_number",
        "passport",
        "driver_license",
        "home_address",
        "street_address",
        "phone_number",
        "medical",
        "diagnosis",
        "health_condition",
        "religion",
        "political",
    }
)

_SENSITIVE_VALUE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),  # US SSN
    re.compile(r"\b(?:\d[ -]*?){13,16}\b"),  # Credit card-like digits
    re.compile(r"\b(?:sk-|gsk_|tvly-|lsv2_|ghp_|AKIA)[A-Za-z0-9_\-]{8,}\b"),  # API keys
]


def is_sensitive_memory(candidate: MemoryCandidate) -> bool:
    """Return True if a candidate memory appears to contain PII or credentials."""
    key_lower = candidate.key.lower()
    if any(token in key_lower for token in _SENSITIVE_KEY_TOKENS):
        return True

    value_str = (
        candidate.value
        if isinstance(candidate.value, str)
        else json.dumps(candidate.value, ensure_ascii=False)
    )
    if any(pattern.search(value_str) for pattern in _SENSITIVE_VALUE_PATTERNS):
        return True
    return False


def parse_extracted_memories(raw_output: str) -> list[MemoryCandidate]:
    """Parse, validate, and privacy-filter LLM memory extraction JSON output."""
    cleaned = raw_output.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        logger.warning("Memory extraction produced invalid JSON; skipping.")
        return []

    raw_items = data.get("memories") if isinstance(data, dict) else None
    if not isinstance(raw_items, list):
        return []

    # Validate item-by-item so one malformed item doesn't discard valid ones
    valid_candidates: list[MemoryCandidate] = []
    for item in raw_items:
        try:
            candidate = MemoryCandidate.model_validate(item)
        except ValidationError:
            continue
        if candidate.confidence < MIN_EXTRACTION_CONFIDENCE:
            continue
        if candidate.value is None or (isinstance(candidate.value, str) and not candidate.value.strip()):
            continue
        if is_sensitive_memory(candidate):
            logger.info("Filtered sensitive memory candidate key=%s", candidate.key)
            continue
        valid_candidates.append(candidate)

    # Validate full payload wrapper
    payload = MemoryExtractionPayload(memories=valid_candidates)
    return payload.memories


class MemoryExtractor:
    """Extracts structured durable facts/preferences from recent conversation turns."""

    def __init__(self, llm_gateway: LLMGateway, settings: Settings) -> None:
        self.llm_gateway = llm_gateway
        self.settings = settings

    async def extract_from_messages(
        self,
        messages: list[dict[str, Any]],
        existing_memories: list[dict[str, Any]] | None = None,
    ) -> list[MemoryCandidate]:
        """Run structured LLM extraction over recent user/assistant messages."""
        user_messages = [m for m in messages if m.get("role") == "user" and m.get("content")]
        if not user_messages:
            return []

        transcript_payload = {
            "existing_memories": existing_memories or [],
            "recent_conversation": messages[-8:],
        }
        try:
            raw = await self.llm_gateway.complete(
                messages=[
                    {"role": "system", "content": MEMORY_EXTRACTION_SYSTEM_PROMPT},
                    {"role": "user", "content": json.dumps(transcript_payload, ensure_ascii=False)},
                ],
                model_alias=self.settings.litellm_fast_model,
                temperature=0.0,
                max_tokens=512,
            )
        except Exception as exc:
            logger.warning("Memory extraction LLM call failed: %s", type(exc).__name__)
            return []

        return parse_extracted_memories(raw)
