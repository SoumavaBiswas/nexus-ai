"""Memory deduplication and conflict resolution logic."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from app.memory.schemas import MemoryCandidate


@dataclass(frozen=True, slots=True)
class ExistingMemorySnapshot:
    id: str
    category: str
    key: str
    value: Any
    confidence: float


@dataclass(frozen=True, slots=True)
class ConsolidationAction:
    """Decision produced by consolidating a candidate against existing user memories."""

    operation: str  # "create" | "update" | "delete" | "skip"
    candidate: MemoryCandidate
    reason: str
    existing_id: str | None = None


def _normalize_value_for_compare(value: Any) -> str:
    if isinstance(value, str):
        return " ".join(value.strip().lower().split())
    return json.dumps(value, sort_keys=True, ensure_ascii=False).lower()


def deduplicate_candidates(candidates: list[MemoryCandidate]) -> list[MemoryCandidate]:
    """Deduplicate within a single extraction batch, keeping highest confidence / latest."""
    best_by_key: dict[tuple[str, str], MemoryCandidate] = {}
    for candidate in candidates:
        pair = (candidate.category, candidate.key)
        prev = best_by_key.get(pair)
        if prev is None or candidate.confidence >= prev.confidence:
            best_by_key[pair] = candidate
    return list(best_by_key.values())


def plan_consolidation(
    candidates: list[MemoryCandidate],
    existing: list[ExistingMemorySnapshot],
) -> list[ConsolidationAction]:
    """Resolve duplicates and conflicts between new candidates and stored memories.

    Policy:
    - Exact duplicate value -> skip (unless confidence jumped significantly >= +0.15).
    - Explicit delete action -> delete if existing record exists.
    - Conflicting value for same (category, key):
      * Update when new confidence >= existing.confidence - 0.10 (allows explicit newer facts
        to supersede outdated ones, while preventing weak low-confidence guesses from
        overwriting user-confirmed high-confidence facts).
      * Otherwise skip and preserve the established higher-confidence memory.
    """
    existing_map: dict[tuple[str, str], ExistingMemorySnapshot] = {
        (m.category, m.key): m for m in existing
    }
    deduped = deduplicate_candidates(candidates)
    actions: list[ConsolidationAction] = []

    for cand in deduped:
        pair = (cand.category, cand.key)
        prev = existing_map.get(pair)

        if cand.action == "delete":
            if prev is not None:
                actions.append(
                    ConsolidationAction(
                        operation="delete",
                        candidate=cand,
                        reason="retracted_by_user",
                        existing_id=prev.id,
                    )
                )
            else:
                actions.append(
                    ConsolidationAction(
                        operation="skip",
                        candidate=cand,
                        reason="nothing_to_delete",
                    )
                )
            continue

        if prev is None:
            actions.append(
                ConsolidationAction(
                    operation="create",
                    candidate=cand,
                    reason="new_memory",
                )
            )
            continue

        same_value = _normalize_value_for_compare(cand.value) == _normalize_value_for_compare(
            prev.value
        )
        if same_value:
            if cand.confidence >= prev.confidence + 0.15:
                actions.append(
                    ConsolidationAction(
                        operation="update",
                        candidate=cand,
                        reason="confidence_reinforced",
                        existing_id=prev.id,
                    )
                )
            else:
                actions.append(
                    ConsolidationAction(
                        operation="skip",
                        candidate=cand,
                        reason="duplicate_unchanged",
                        existing_id=prev.id,
                    )
                )
            continue

        # Conflict: different value for same (category, key)
        if cand.confidence + 0.10 >= prev.confidence:
            actions.append(
                ConsolidationAction(
                    operation="update",
                    candidate=cand,
                    reason="conflict_superseded_by_newer_fact",
                    existing_id=prev.id,
                )
            )
        else:
            actions.append(
                ConsolidationAction(
                    operation="skip",
                    candidate=cand,
                    reason="conflict_rejected_lower_confidence",
                    existing_id=prev.id,
                )
            )

    return actions
