"""Intent heuristics for worker-team planning and local review.

These checks are intentionally conservative. They do not try to understand a
task fully; they only catch cases where an implementation/refactor parent is
split into pure discovery tasks that cannot satisfy the parent deliverable.
"""

from __future__ import annotations

from typing import Iterable


IMPLEMENTATION_TERMS = {
    "add",
    "change",
    "cleanup",
    "consolidate",
    "create",
    "delete",
    "edit",
    "extract",
    "fix",
    "implement",
    "merge",
    "migrate",
    "move",
    "refactor",
    "remove",
    "rename",
    "repair",
    "replace",
    "rewrite",
    "simplify",
    "split",
    "update",
}

DISCOVERY_ONLY_TERMS = {
    "assess",
    "catalog",
    "confirm",
    "discover",
    "find",
    "identify",
    "inspect",
    "inventory",
    "list",
    "locate",
    "map",
    "report",
    "review",
    "summarize",
    "trace",
    "verify",
}

FILE_LOCATION_TERMS = {
    "file",
    "files",
    "path",
    "paths",
    "module",
    "modules",
    "component",
    "components",
    "symbol",
    "symbols",
}

LOCATION_ACTION_TERMS = {
    "find",
    "identify",
    "list",
    "locate",
    "map",
}

NON_LOCATION_ANALYSIS_TERMS = {
    "behavior",
    "contract",
    "contracts",
    "decision",
    "design",
    "implementation",
    "maintainability",
    "risk",
    "risks",
    "semantics",
    "workflow",
}

AUDIT_TERMS = {
    "audit",
    "analysis",
    "analyze",
    "assess",
    "describe",
    "inventory",
    "map",
    "report",
    "review",
    "summarize",
}


def requires_implementation(text_parts: Iterable[str]) -> bool:
    text = _joined(text_parts)
    return any(term in text for term in IMPLEMENTATION_TERMS)


def is_discovery_only_task(text_parts: Iterable[str]) -> bool:
    text = _joined(text_parts)
    if not text:
        return False
    if any(term in text for term in IMPLEMENTATION_TERMS):
        return False
    if "blocker" in text or "blocked" in text or "block " in text:
        return False
    return any(term in text for term in DISCOVERY_ONLY_TERMS)


def has_discovery_activity(text_parts: Iterable[str]) -> bool:
    text = _joined(text_parts)
    return any(term in text for term in DISCOVERY_ONLY_TERMS)


def is_file_location_only_task(text_parts: Iterable[str]) -> bool:
    text = _joined(text_parts)
    if not text:
        return False
    if any(term in text for term in IMPLEMENTATION_TERMS):
        return False
    if any(term in text for term in NON_LOCATION_ANALYSIS_TERMS):
        return False
    return any(term in text for term in LOCATION_ACTION_TERMS) and any(term in text for term in FILE_LOCATION_TERMS)


def is_audit_or_report_task(text_parts: Iterable[str]) -> bool:
    text = _joined(text_parts)
    return any(term in text for term in AUDIT_TERMS) and not any(term in text for term in IMPLEMENTATION_TERMS)


def implementation_pressure_reason(parent_parts: Iterable[str], task_parts: Iterable[str]) -> str | None:
    if not requires_implementation(parent_parts):
        return None
    if not is_discovery_only_task(task_parts):
        return None
    return (
        "implementation/refactor parent tasks must not be decomposed into pure discovery-only worker tasks; "
        "the worker slice must include inspect, decide, and implement-or-block responsibility"
    )


def file_location_only_reason(task_parts: Iterable[str]) -> str | None:
    if not is_file_location_only_task(task_parts):
        return None
    return (
        "worker tasks must not be standalone file-location work; likely files and symbols must come from "
        "the code intelligence context bundle, while worker tasks must implement, verify, analyze a contract/risk, "
        "or report a concrete blocker"
    )


def _joined(parts: Iterable[str]) -> str:
    return " ".join(str(part or "").lower() for part in parts)
