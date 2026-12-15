"""Unit tests for memory extraction validation, PII filtering, deduplication, conflict resolution, and retrieval."""

from __future__ import annotations

import json

from app.memory.consolidation import (
    ExistingMemorySnapshot,
    deduplicate_candidates,
    plan_consolidation,
)
from app.memory.extraction import parse_extracted_memories
from app.memory.retrieval import select_relevant_memories
from app.memory.schemas import MemoryCandidate


def test_parse_extracted_memories_valid_and_filters_low_confidence_and_pii() -> None:
    fake_key = "sk-" + "live1234567890abcdef"
    raw = json.dumps(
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
                    "confidence": 0.9,
                },
                # Below threshold -> should be filtered
                {
                    "category": "general",
                    "key": "favorite_color",
                    "value": "blue",
                    "confidence": 0.4,
                },
                # Sensitive PII / credential -> MUST be blocked
                {
                    "category": "general",
                    "key": "ssn",
                    "value": "123-45-6789",
                    "confidence": 0.99,
                },
                {
                    "category": "technical",
                    "key": "openai_token",
                    "value": fake_key,
                    "confidence": 0.99,
                },
                # Invalid category -> ignored gracefully without failing valid items
                {
                    "category": "unsupported_bucket",
                    "key": "something",
                    "value": "abc",
                    "confidence": 0.9,
                },
            ]
        }
    )
    parsed = parse_extracted_memories(raw)
    assert len(parsed) == 2
    keys = {(m.category, m.key): m.value for m in parsed}
    assert keys[("technical", "preferred_programming_language")] == "Python"
    assert keys[("preferences", "response_style")] == "concise"


def test_parse_extracted_memories_malformed_json_returns_empty() -> None:
    assert parse_extracted_memories("completely invalid {json") == []


def test_memory_deduplication_and_conflict_handling() -> None:
    # Intra-batch deduplication keeps higher confidence
    batch = [
        MemoryCandidate(category="technical", key="preferred_programming_language", value="Go", confidence=0.7),
        MemoryCandidate(category="technical", key="preferred_programming_language", value="Python", confidence=0.95),
    ]
    deduped = deduplicate_candidates(batch)
    assert len(deduped) == 1
    assert deduped[0].value == "Python"

    existing = [
        ExistingMemorySnapshot(
            id="m1",
            category="technical",
            key="preferred_programming_language",
            value="Python",
            confidence=0.9,
        ),
        ExistingMemorySnapshot(
            id="m2",
            category="professional",
            key="career_goal",
            value="Senior Backend Engineer",
            confidence=0.95,
        ),
        ExistingMemorySnapshot(
            id="m3",
            category="preferences",
            key="response_style",
            value="detailed",
            confidence=0.8,
        ),
    ]

    candidates = [
        # Exact duplicate -> skip
        MemoryCandidate(category="technical", key="preferred_programming_language", value="python", confidence=0.9),
        # Lower-confidence conflicting guess against high-confidence memory -> skip
        MemoryCandidate(category="professional", key="career_goal", value="Product Manager", confidence=0.7),
        # Strong newer preference superseding outdated preference -> update
        MemoryCandidate(category="preferences", key="response_style", value="concise", confidence=0.95),
        # Brand new durable fact -> create
        MemoryCandidate(category="projects", key="current_project", value="Nexus AI", confidence=0.9),
    ]

    actions = {f"{a.candidate.category}.{a.candidate.key}": a for a in plan_consolidation(candidates, existing)}
    assert actions["technical.preferred_programming_language"].operation == "skip"
    assert actions["professional.career_goal"].operation == "skip"
    assert actions["professional.career_goal"].reason == "conflict_rejected_lower_confidence"
    assert actions["preferences.response_style"].operation == "update"
    assert actions["preferences.response_style"].reason == "conflict_superseded_by_newer_fact"
    assert actions["projects.current_project"].operation == "create"


def test_memory_retrieval_selects_only_relevant_memories() -> None:
    memories = [
        {"category": "preferences", "key": "response_style", "value": "concise", "confidence": 0.9},
        {"category": "technical", "key": "preferred_programming_language", "value": "Python", "confidence": 0.95},
        {"category": "professional", "key": "career_goal", "value": "Staff AI Engineer", "confidence": 0.9},
        {"category": "learning", "key": "hobby_instrument", "value": "guitar", "confidence": 0.85},
    ]

    coding_hits = select_relevant_memories(memories, "Write a FastAPI endpoint in my preferred language")
    coding_keys = {(m["category"], m["key"]) for m in coding_hits}
    assert ("technical", "preferred_programming_language") in coding_keys
    assert ("preferences", "response_style") in coding_keys
    assert ("learning", "hobby_instrument") not in coding_keys

    career_hits = select_relevant_memories(memories, "Help me prepare for a Staff Engineer interview")
    career_keys = {(m["category"], m["key"]) for m in career_hits}
    assert ("professional", "career_goal") in career_keys
    assert ("learning", "hobby_instrument") not in career_keys
