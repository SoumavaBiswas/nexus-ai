"""Selective relevance-based user memory retrieval.

Avoids injecting the entire memory table into every prompt by scoring memories
against the current query, topic keywords, and always-applicable style preferences.
"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.memory import UserMemory
from app.db.repositories.memory_repo import MemoryRepository

_TOKEN_RE = re.compile(r"[a-z0-9]+")

_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "is",
        "a",
        "an",
        "to",
        "of",
        "in",
        "on",
        "for",
        "with",
        "and",
        "or",
        "my",
        "me",
        "i",
        "you",
        "what",
        "how",
        "can",
        "please",
        "help",
        "about",
        "this",
        "that",
    }
)

# Communication style preferences apply broadly across responses
ALWAYS_RELEVANT_KEYS: frozenset[tuple[str, str]] = frozenset(
    {
        ("preferences", "response_style"),
        ("preferences", "explanation_depth"),
        ("general", "preferred_name"),
        ("general", "language"),
    }
)

CATEGORY_HINT_KEYWORDS: dict[str, set[str]] = {
    "technical": {
        "code",
        "coding",
        "python",
        "typescript",
        "javascript",
        "fastapi",
        "nextjs",
        "react",
        "docker",
        "sql",
        "database",
        "api",
        "bug",
        "debug",
        "deploy",
        "script",
        "program",
        "programming",
        "framework",
        "library",
        "language",
        "cloud",
        "aws",
        "gcp",
    },
    "professional": {
        "career",
        "job",
        "interview",
        "resume",
        "role",
        "team",
        "manager",
        "promotion",
        "engineer",
        "architect",
        "work",
        "company",
        "goal",
    },
    "projects": {
        "project",
        "repo",
        "repository",
        "architecture",
        "build",
        "feature",
        "milestone",
        "roadmap",
        "app",
    },
    "learning": {
        "learn",
        "learning",
        "study",
        "explain",
        "tutorial",
        "course",
        "practice",
        "concept",
    },
    "preferences": {
        "prefer",
        "style",
        "format",
        "timezone",
        "time",
        "concise",
        "detailed",
        "brief",
    },
}


def _tokenize(text: str) -> set[str]:
    return {tok for tok in _TOKEN_RE.findall(text.lower()) if len(tok) > 1 and tok not in _STOPWORDS}


def score_memory_relevance(memory: dict[str, Any], query: str) -> float:
    """Compute a bounded relevance score for a stored memory given the user's query."""
    query_tokens = _tokenize(query)
    cat = str(memory.get("category", "")).lower()
    key = str(memory.get("key", "")).lower()
    val = memory.get("value")
    confidence = float(memory.get("confidence", 0.8))

    # Communication style preferences always carry a baseline score
    if (cat, key) in ALWAYS_RELEVANT_KEYS:
        return round(0.55 + 0.15 * confidence, 4)

    if not query_tokens:
        return 0.0

    # Check direct lexical overlap with key + value + category
    val_text = val if isinstance(val, str) else json.dumps(val, ensure_ascii=False)
    memory_tokens = _tokenize(f"{cat} {key.replace('_', ' ')} {val_text}")
    overlap = query_tokens & memory_tokens

    score = 0.0
    if overlap:
        score += min(0.75, 0.35 * len(overlap))

    # Check domain/category keyword affinity
    cat_hints = CATEGORY_HINT_KEYWORDS.get(cat, set())
    if query_tokens & cat_hints:
        score += 0.35

    # Explicit user self-reference ("about me", "remember", "my preference", "my stack")
    lower_q = query.lower()
    if any(
        phrase in lower_q
        for phrase in ("about me", "what do you know", "remember about me", "my preferences", "my background")
    ):
        score += 0.50

    if score <= 0.0:
        return 0.0

    return round(score * (0.7 + 0.3 * confidence), 4)


def select_relevant_memories(
    memories: list[dict[str, Any]],
    query: str,
    *,
    limit: int = 8,
    min_score: float = 0.25,
) -> list[dict[str, Any]]:
    """Filter and rank memories so only query-relevant records enter the prompt."""
    scored: list[tuple[float, dict[str, Any]]] = []
    for mem in memories:
        s = score_memory_relevance(mem, query)
        if s >= min_score:
            scored.append((s, mem))

    scored.sort(key=lambda pair: (pair[0], float(pair[1].get("confidence", 0.0))), reverse=True)
    return [mem for _score, mem in scored[:limit]]


class MemoryRetriever:
    """Implements MemoryRetrieverProtocol for the LangGraph retrieve_memories node."""

    async def retrieve_relevant(
        self,
        *,
        session: AsyncSession,
        user_id: str,
        query: str,
        limit: int = 8,
    ) -> list[dict[str, Any]]:
        repo = MemoryRepository(session)
        rows: list[UserMemory] = await repo.list_for_user(uuid.UUID(user_id), limit=200)
        if not rows:
            return []

        serialized = [
            {
                "id": str(row.id),
                "category": row.category,
                "key": row.key,
                "value": row.value,
                "confidence": row.confidence,
                "source_conversation_id": str(row.source_conversation_id)
                if row.source_conversation_id
                else None,
            }
            for row in rows
        ]
        return select_relevant_memories(serialized, query, limit=limit)
