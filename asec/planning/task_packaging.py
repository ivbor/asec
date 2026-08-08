from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Literal


PackagingDecision = Literal["group", "split", "review"]

HIGH_RISK_TERMS = {
    "breaking",
    "migration",
    "security",
    "data loss",
    "public api",
    "contract",
    "cross-cutting",
    "high risk",
    "high-risk",
}


@dataclass(frozen=True)
class TaskPackagingDecision:
    decision: PackagingDecision
    reasons: list[str]


@dataclass(frozen=True)
class TaskPackagingIssue:
    left_index: int
    right_index: int
    decision: PackagingDecision
    reasons: list[str]


def assess_task_packaging(first: Any, second: Any) -> TaskPackagingDecision:
    """Classify whether two task candidates should be packaged together."""
    left = _normalize_candidate(first)
    right = _normalize_candidate(second)
    split_reasons = _split_reasons(left, right)
    if split_reasons:
        return TaskPackagingDecision("split", split_reasons)

    review_reasons = _review_reasons(left, right)
    if review_reasons:
        return TaskPackagingDecision("review", review_reasons)

    return TaskPackagingDecision(
        "group",
        [
            "same owner role",
            "owned paths overlap or share a parent",
            "required capabilities match",
            "test expectations match",
            "acceptance criteria describe one coherent outcome",
        ],
    )


def validate_split_task_fallback(candidates: list[Any]) -> list[TaskPackagingIssue]:
    """Find candidate pairs that should not be promoted as separate tasks yet."""
    issues: list[TaskPackagingIssue] = []
    for left_index, left in enumerate(candidates):
        for right_index in range(left_index + 1, len(candidates)):
            right = candidates[right_index]
            decision = assess_task_packaging(left, right)
            if decision.decision == "group" and not _has_split_rationale(left, right):
                issues.append(
                    TaskPackagingIssue(
                        left_index=left_index,
                        right_index=right_index,
                        decision=decision.decision,
                        reasons=["groupable candidates need consolidation or explicit split rationale"]
                        + decision.reasons,
                    )
                )
            elif decision.decision == "review":
                issues.append(
                    TaskPackagingIssue(
                        left_index=left_index,
                        right_index=right_index,
                        decision=decision.decision,
                        reasons=decision.reasons,
                    )
                )
    return issues


def _split_reasons(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    if left["owner_role"] != right["owner_role"]:
        reasons.append("owner roles differ")
    if left["required_capabilities"] != right["required_capabilities"]:
        reasons.append("required capabilities differ")
    if left["dependencies"] or right["dependencies"]:
        reasons.append("dependencies require ordering review")
    if left["test_expectations"] and right["test_expectations"] and left["test_expectations"] != right["test_expectations"]:
        reasons.append("validation commands differ")
    if _has_high_risk_note(left["risk_notes"]) or _has_high_risk_note(right["risk_notes"]):
        reasons.append("risk notes require a smaller review boundary")
    if not _paths_are_related(left["owned_paths"], right["owned_paths"]):
        reasons.append("owned paths are unrelated")
    return reasons


def _review_reasons(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    if not left["test_expectations"] or not right["test_expectations"]:
        reasons.append("validation command set is incomplete")
    if not _acceptance_criteria_are_related(left["acceptance_criteria"], right["acceptance_criteria"]):
        reasons.append("acceptance criteria do not clearly describe one outcome")
    return reasons


def _normalize_candidate(candidate: Any) -> dict[str, Any]:
    if hasattr(candidate, "__dataclass_fields__"):
        data = {name: getattr(candidate, name) for name in candidate.__dataclass_fields__}
    elif hasattr(candidate, "keys"):
        data = dict(candidate)
    else:
        raise TypeError("task candidate must be a mapping or dataclass")
    return {
        "owner_role": str(data.get("owner_role") or "").strip(),
        "owned_paths": _normalize_list(data.get("owned_paths")),
        "acceptance_criteria": _normalize_list(data.get("acceptance_criteria")),
        "test_expectations": _normalize_list(data.get("test_expectations")),
        "dependencies": _normalize_list(data.get("dependencies")),
        "required_capabilities": sorted(_normalize_list(data.get("required_capabilities"))),
        "risk_notes": _normalize_list(data.get("risk_notes")),
    }


def _normalize_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("["):
            try:
                decoded = json.loads(stripped)
            except json.JSONDecodeError:
                return [stripped] if stripped else []
            return _normalize_list(decoded)
        return [value.strip()] if value.strip() else []
    return [str(item).strip() for item in value if str(item).strip()]


def _has_split_rationale(first: Any, second: Any) -> bool:
    notes = _normalize_candidate(first)["risk_notes"] + _normalize_candidate(second)["risk_notes"]
    text = " ".join(notes).lower()
    return "split rationale" in text or "keep separate" in text


def _has_high_risk_note(notes: list[str]) -> bool:
    text = " ".join(notes).lower()
    return any(term in text for term in HIGH_RISK_TERMS)


def _paths_are_related(left_paths: list[str], right_paths: list[str]) -> bool:
    return any(_path_pair_is_related(left, right) for left in left_paths for right in right_paths)


def _path_pair_is_related(left: str, right: str) -> bool:
    left_path = PurePosixPath(left)
    right_path = PurePosixPath(right)
    if left_path == right_path:
        return True
    left_parts = left_path.parts
    right_parts = right_path.parts
    return (
        left_parts[: len(right_parts)] == right_parts
        or right_parts[: len(left_parts)] == left_parts
        or left_path.parent == right_path.parent
    )


def _acceptance_criteria_are_related(left: list[str], right: list[str]) -> bool:
    left_terms = _meaningful_terms(left)
    right_terms = _meaningful_terms(right)
    return bool(left_terms and right_terms and left_terms.intersection(right_terms))


def _meaningful_terms(items: list[str]) -> set[str]:
    stop_words = {"the", "and", "or", "with", "for", "can", "be", "is", "are", "to", "a", "an"}
    terms: set[str] = set()
    for item in items:
        normalized = "".join(char.lower() if char.isalnum() else " " for char in item)
        terms.update(term for term in normalized.split() if len(term) > 3 and term not in stop_words)
    return terms
