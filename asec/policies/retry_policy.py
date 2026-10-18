"""Derive retry behavior from the existing structured blocker categories.

The worker graph still decides *which* slices are affected. This module only
decides what kind of follow-up an affected slice needs, so blocker handling is
consistent across worker review and triage.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal

from asec.failure_triage import triage_failure


RetryMode = Literal[
    "same_slice",
    "implementation_repair",
    "validation_only",
    "replan",
    "wait",
    "pm_clarification",
    "capability",
    "reconciliation",
    "human_review",
]


@dataclass(frozen=True)
class RetryPolicy:
    blocker_type: str
    mode: RetryMode
    owner: str
    retryable: bool
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {
            "blocker_type": self.blocker_type,
            "mode": self.mode,
            "owner": self.owner,
            "retryable": self.retryable,
            "reason": self.reason,
        }


_BLOCKER_ALIASES = {
    "broken_tool": "tool_contract_error",
    "tool_failure": "tool_failure",
    "model_timeout": "timeout",
    "model_transport_failure": "transport_failure",
    "missing_owned_path": "missing_owned_path",
}

FAILURE_SUBTYPES = {
    "missing_export",
    "missing_import",
    "runtime_type_error",
    "assertion_failure",
    "environment_failure",
    "test_environment_setup",
    "test_command_missing",
    "validation_contract_error",
}


def retry_policy_for_blocker(
    blocker_type: str | None = None,
    blocker_text: str | None = None,
    *,
    prior_changes: bool = False,
    failure_subtype: str | None = None,
) -> RetryPolicy:
    """Return the default follow-up for a worker blocker.

    ``blocker_text`` is retained for old task rows created before structured
    blocker metadata was persisted. New callers should provide ``blocker_type``.
    """

    normalized = _normalize_blocker_type(failure_subtype or blocker_type or "", blocker_text or "")
    implementation_repair = failure_subtype in {
        "missing_export",
        "missing_import",
        "runtime_type_error",
        "assertion_failure",
        "test_environment_setup",
    }
    if failure_subtype == "environment_failure" and _looks_like_repo_local_test_setup(blocker_text or ""):
        implementation_repair = True
        normalized = "implementation_repair"
    elif failure_subtype is None and _looks_like_repo_local_test_setup(blocker_text or ""):
        implementation_repair = True
        normalized = "implementation_repair"
    if implementation_repair:
        normalized = "implementation_repair"
    elif failure_subtype in {"environment_failure", "test_command_missing"}:
        normalized = "dependency_blocked"
    triage = triage_failure(
        blocker_text,
        blocker_type=normalized,
        prior_changes=prior_changes,
        failure_subtype=failure_subtype,
    )
    if triage.failure_class == "ownership_boundary":
        return _policy(
            triage.reason_code,
            "replan",
            triage.owner,
            triage.retryable,
            "repair task ownership or expand owned paths before retry",
        )
    if normalized in {"unclear_requirements", "requirements_missing"}:
        return _policy(normalized, "pm_clarification", "pm", False, "requirements must be clarified before retry")
    if normalized in {"merge_conflict", "reconciliation_required"}:
        return _policy(normalized, "reconciliation", "engineering_lead", False, "reconcile conflicting changes before retry")
    if normalized in {"blocked_by_existing_follow_up", "dependency_wait"}:
        return _policy(normalized, "wait", "engineering_lead", True, "wait for the linked follow-up, then recheck the blocker")
    if normalized in {"dependency_blocked", "tool_policy_blocked", "missing_capability", "missing_owned_path"}:
        return _policy(normalized, "capability", "engineering_lead", True, "resolve the capability or scope dependency, then retry the affected slice")
    if normalized in {"architecture_conflict", "scope_too_large"}:
        return _policy(normalized, "replan", "team_lead", True, "replan the affected work before retrying")
    if normalized == "implementation_repair":
        return _policy(normalized, "implementation_repair", "worker_team", True, "repair the implementation contract, then run focused validation")
    if normalized == "validation_contract_error":
        return _policy(normalized, "validation_only", "worker_team", True, "repair the focused validation contract before expanding implementation scope")
    if normalized in {"test_failure", "validation_failure", "result_contract_error"}:
        mode: RetryMode = "validation_only" if prior_changes else "same_slice"
        return _policy(normalized, mode, "worker_team", True, "rerun focused validation before expanding the implementation scope")
    if normalized in {"context_missing", "read_budget_exhausted", "tool_contract_error", "tool_failure", "transport_failure", "timeout"}:
        return _policy(normalized, "same_slice", "worker_team", True, "retry the affected slice after correcting the execution condition")
    if normalized in {"implementation_error", "ownership_violation"}:
        return _policy(normalized, "replan", "team_lead", True, "replan the affected implementation slice with the failure evidence")
    return _policy(normalized or "unknown", "human_review", "operator", False, "blocker type is not recognized safely")


def _looks_like_repo_local_test_setup(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in (
        "appregistrynotready",
        "apps aren't loaded yet",
        "django.setup",
        "django_settings_module",
        "test settings",
        "pytest-django",
    ))


def blocker_type_from_text(text: str | None) -> str | None:
    """Extract a normalized blocker type from legacy failure strings."""

    if not text:
        return None
    match = re.search(r"(?:blocker_type:|error_class[:=])([A-Za-z0-9_.-]+)", text, re.IGNORECASE)
    if match:
        return _normalize_blocker_type(match.group(1), text)
    lowered = text.lower()
    if triage_failure(text).failure_class == "ownership_boundary":
        return "ownership_boundary_requires_repair"
    if (
        "worker model exited with code" in lowered
        or "model invocation ended before producing" in lowered
        or "model transport failure" in lowered
        or "incomplete model invocation" in lowered
    ):
        return "transport_failure"
    for candidate in (
        "unclear_requirements", "merge_conflict", "dependency_blocked", "test_failure",
        "implementation_error", "ownership_violation", "context_missing", "scope_too_large",
        "result_contract_error", "tool_contract_error", "tool_failure", "timeout",
    ):
        if candidate in lowered:
            return candidate
    if "read_file" in lowered and ("limit" in lowered or "budget" in lowered):
        return "read_budget_exhausted"
    if "command_failed" in lowered and (
        "0 selected" in lowered
        or "collected 0 items" in lowered
        or ("deselected" in lowered and "0 selected" in lowered)
    ):
        return "validation_contract_error"
    if "command_failed" in lowered and (
        "test suites:" in lowered
        or "tests:" in lowered
        or "fail " in lowered
        or "failed test" in lowered
    ):
        return "test_failure"
    if "command_failed" in lowered:
        return "tool_failure"
    if "schema_invalid" in lowered:
        return "tool_contract_error"
    return None


def _normalize_blocker_type(value: str, text: str) -> str:
    normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
    if not normalized:
        return blocker_type_from_text(text) or "unknown"
    return _BLOCKER_ALIASES.get(normalized, normalized)


def _policy(blocker_type: str, mode: RetryMode, owner: str, retryable: bool, reason: str) -> RetryPolicy:
    return RetryPolicy(blocker_type, mode, owner, retryable, reason)
