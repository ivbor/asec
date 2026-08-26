"""Structured intent policy for worker-team planning and local review."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TaskIntentClassification:
    requires_implementation: bool
    discovery_only: bool
    has_discovery_activity: bool
    file_location_only: bool
    audit_or_report: bool
    source: str = "metadata"


IMPLEMENTATION_DELIVERABLE_TYPES = {"code_change", "test_change", "docs_change", "tooling_change"}
ANALYSIS_DELIVERABLE_TYPES = {"analysis_report", "prose_answer", "no_change_decision", "blocker_report"}
FILE_LOCATION_TASK_KINDS = {"file_location", "context_discovery"}
IMPLEMENTATION_TASK_KINDS = {"implementation", "refactor", "bugfix", "test_change", "docs_change", "tooling_change"}
ANALYSIS_TASK_KINDS = {"analysis", "audit", "verification", "report"}


def task_intent_metadata(
    *,
    task_kind: str,
    deliverable_types: list[str],
    estimated_writes: int,
    requires_code_change: bool | None,
    allows_no_change: bool,
    requires_discovery: bool,
    scope_kind: str,
) -> dict[str, object]:
    normalized_deliverables = _normalized_values(deliverable_types)
    normalized_kind = task_kind.strip().lower()
    normalized_scope = scope_kind.strip().lower()
    requires_code_change = (
        requires_code_change
        if requires_code_change is not None
        else bool(estimated_writes > 0 or IMPLEMENTATION_DELIVERABLE_TYPES.intersection(normalized_deliverables))
    )
    intent = {
        "schema_version": 1,
        "task_kind": normalized_kind or "implementation",
        "deliverable_types": sorted(normalized_deliverables),
        "requires_code_change": bool(requires_code_change),
        "allows_no_change": bool(allows_no_change),
        "requires_discovery": bool(requires_discovery),
        "scope_kind": normalized_scope or "implementation_slice",
    }
    classification = classify_task_intent_metadata(intent)
    intent.update(
        {
            "requires_implementation": classification.requires_implementation,
            "discovery_only": classification.discovery_only,
            "file_location_only": classification.file_location_only,
            "audit_or_report": classification.audit_or_report,
        }
    )
    return intent


def classify_task_intent_metadata(metadata: dict[str, Any] | None) -> TaskIntentClassification:
    if not isinstance(metadata, dict):
        return TaskIntentClassification(
            requires_implementation=False,
            discovery_only=False,
            has_discovery_activity=False,
            file_location_only=False,
            audit_or_report=False,
            source="missing_metadata",
        )
    task_kind = str(metadata.get("task_kind") or "").strip().lower()
    scope_kind = str(metadata.get("scope_kind") or "").strip().lower()
    deliverable_types = _normalized_values(metadata.get("deliverable_types"))
    requires_code_change = bool(metadata.get("requires_code_change"))
    requires_discovery = bool(metadata.get("requires_discovery"))
    allows_no_change = bool(metadata.get("allows_no_change"))
    implementation_deliverable = bool(IMPLEMENTATION_DELIVERABLE_TYPES.intersection(deliverable_types))
    analysis_deliverable = bool(deliverable_types and deliverable_types.issubset(ANALYSIS_DELIVERABLE_TYPES))
    file_location_only = task_kind in FILE_LOCATION_TASK_KINDS or scope_kind == "file_location_only"
    requires_implementation = (
        requires_code_change
        or implementation_deliverable
        or task_kind in IMPLEMENTATION_TASK_KINDS
        or scope_kind in {"implementation_slice", "code_change"}
    )
    discovery_only = (
        not requires_implementation
        and (requires_discovery or analysis_deliverable or task_kind in ANALYSIS_TASK_KINDS or file_location_only)
        and not allows_no_change
    )
    return TaskIntentClassification(
        requires_implementation=requires_implementation,
        discovery_only=discovery_only,
        has_discovery_activity=requires_discovery or discovery_only,
        file_location_only=file_location_only,
        audit_or_report=analysis_deliverable or task_kind in {"analysis", "audit", "report"},
    )


def _normalized_values(value: object) -> set[str]:
    if not isinstance(value, list):
        return set()
    return {str(item).strip().lower() for item in value if str(item).strip()}
