from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal


FailureClass = Literal[
    "requirements_gap",
    "ownership_boundary",
    "state_precondition",
    "environment_unavailable",
    "tool_capability",
    "contract_validation",
    "implementation_repair",
    "execution_retry",
    "reconciliation_required",
    "scope_replan",
    "unknown",
]


@dataclass(frozen=True)
class FailureTriage:
    failure_class: FailureClass
    reason_code: str
    reason: str
    owner: str
    recommended_action: str
    retry_mode: str
    retryable: bool
    same_slice_retry_allowed: bool
    requires_state_change_before_retry: bool
    repair_path: list[str]
    retry_conditions: list[str]
    evidence: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "failure_class": self.failure_class,
            "reason_code": self.reason_code,
            "reason": self.reason,
            "owner": self.owner,
            "recommended_action": self.recommended_action,
            "retry_mode": self.retry_mode,
            "retryable": self.retryable,
            "same_slice_retry_allowed": self.same_slice_retry_allowed,
            "requires_state_change_before_retry": self.requires_state_change_before_retry,
            "repair_path": self.repair_path,
            "retry_conditions": self.retry_conditions,
            "evidence": self.evidence,
        }


def triage_failure(
    reason: str | None,
    *,
    blocker_type: str | None = None,
    prior_changes: bool = False,
    failure_subtype: str | None = None,
    evidence: dict[str, Any] | None = None,
) -> FailureTriage:
    text = str(reason or "")
    lowered = text.lower()
    normalized = _normalize(blocker_type or failure_subtype or "")
    evidence_payload = dict(evidence or {})
    if blocker_type:
        evidence_payload["blocker_type"] = blocker_type
    if failure_subtype:
        evidence_payload["failure_subtype"] = failure_subtype
    if prior_changes:
        evidence_payload["prior_changes"] = True

    if _mentions_any(lowered, ("permission denied", "denied", "allowlist", "requires operator approval", "approval required")):
        return _triage(
            "tool_capability",
            "operator_permission_required",
            text,
            "operator",
            "approve_or_replace_denied_tool_request",
            "capability",
            False,
            False,
            True,
            [
                "review the denied or approval-required tool request",
                "approve the exact safe command/tool scope or replace it with an allowed validation path",
                "retry the blocked worker step after approval or replacement is recorded",
            ],
            [
                "required tool request is approved or replaced",
                "worker prompt includes the approved command/tool evidence",
            ],
            evidence_payload,
        )
    if _is_ownership_boundary(lowered, normalized):
        return _triage(
            "ownership_boundary",
            "ownership_boundary_requires_repair",
            text,
            "architect",
            "expand_owned_paths_or_replan_slice_ownership",
            "replan",
            True,
            False,
            True,
            [
                "inspect the required files, exports, or package surfaces named in the blocker",
                "expand the worker task owned_paths or split/reassign the slice so the required repair is owned",
                "retry only after the new ownership contract is persisted on the task",
            ],
            [
                "retry task owns every file or package surface required by the repair",
                "dependency graph and validation contract are regenerated for the repaired ownership boundary",
            ],
            evidence_payload,
        )
    if normalized in {"unclear_requirements", "requirements_missing"}:
        return _triage(
            "requirements_gap",
            normalized,
            text,
            "pm",
            "clarify_requirements_before_retry",
            "pm_clarification",
            False,
            False,
            True,
            ["collect the missing requirement or acceptance decision", "rewrite the affected task contract"],
            ["requirements and acceptance criteria are explicit"],
            evidence_payload,
        )
    if normalized in {"merge_conflict", "reconciliation_required"}:
        return _triage(
            "reconciliation_required",
            normalized,
            text,
            "engineering_lead",
            "reconcile_conflicting_changes",
            "reconciliation",
            False,
            False,
            True,
            ["inspect the conflicting changes", "merge or choose the authoritative implementation"],
            ["conflict is resolved and validation can run from a coherent tree"],
            evidence_payload,
        )
    if _mentions_any(lowered, ("missing_tool", "unsupported tool", "tool not found", "capability", "missing capability")):
        return _triage(
            "tool_capability",
            "missing_tool_capability",
            text,
            "operator",
            "install_or_register_required_tool_capability",
            "capability",
            True,
            False,
            True,
            ["identify the missing tool or capability", "install, register, or map an equivalent supported tool"],
            ["required tool appears in the available tool registry", "tool policy allows the requested operation"],
            evidence_payload,
        )
    if _mentions_any(lowered, ("not found", "no ready", "no pending", "invalid state", "dependency mismatch", "project_id must match")):
        return _triage(
            "state_precondition",
            "state_precondition_failed",
            text,
            "orchestrator",
            "repair_workflow_state_or_requeue",
            "wait",
            True,
            False,
            True,
            ["inspect the referenced state", "repair stale metadata, dependencies, or queue status"],
            ["referenced record exists and is in the expected state", "dependency and lineage checks pass"],
            evidence_payload,
        )
    if normalized in {"dependency_blocked", "tool_policy_blocked", "missing_capability", "missing_owned_path"}:
        return _triage(
            "tool_capability",
            normalized,
            text,
            "engineering_lead",
            "resolve_capability_or_scope_dependency",
            "capability",
            True,
            False,
            True,
            ["resolve the capability, policy, or scope dependency"],
            ["the blocking capability or scope precondition has changed"],
            evidence_payload,
        )
    if normalized in {
        "validation_contract_error",
        "contract_or_validation_gap",
        "team_decomposition_contract_invalid",
        "engineering_team_plan_contract_invalid",
        "missing_legacy_validation_contract",
    }:
        return _triage(
            "contract_validation",
            "contract_or_validation_gap",
            text,
            "architect",
            "repair_validation_contract",
            "validation_only",
            True,
            True,
            False,
            [
                "map the failed evidence back to the parent acceptance contract",
                "add or repair validation obligations for every uncovered acceptance item",
                "retry only the contract slice that remains unproven",
            ],
            [
                "validation obligations cover the blocked acceptance items",
                "retry task owns a precise subset of the parent contract",
            ],
            evidence_payload,
        )
    if _mentions_any(lowered, ("firefox", "not installed", "no such file", "file not found", "dependency", "service", "connection refused")):
        return _triage(
            "environment_unavailable",
            "environment_unavailable",
            text,
            "operator",
            "repair_runtime_environment",
            "capability",
            True,
            False,
            True,
            ["install or start the missing dependency/service", "verify it is reachable from the worker environment"],
            ["environment dependency check passes", "the previously failing command/tool can start"],
            evidence_payload,
        )
    if _is_implementation_repair(lowered, normalized, failure_subtype):
        return _triage(
            "implementation_repair",
            "implementation_repair",
            text,
            "worker_team",
            "repair_implementation_contract",
            "implementation_repair",
            True,
            True,
            False,
            ["make the smallest code change for the failing behavior", "run focused validation for that code path"],
            ["changed files and focused validation evidence are reported"],
            evidence_payload,
        )
    if normalized in {
        "architecture_conflict",
        "scope_too_large",
        "parent_split_required",
        "parent_split_contract_invalid",
        "parent_split_recursion_budget_exhausted",
    }:
        return _triage(
            "scope_replan",
            normalized,
            text,
            "team_lead",
            "replan_affected_work",
            "replan",
            True,
            False,
            True,
            ["decompose the affected work into smaller executable slices"],
            ["new slices have explicit ownership, dependencies, and validation"],
            evidence_payload,
        )
    if _mentions_any(lowered, ("did not complete", "stalled", "incomplete model invocation")):
        return _triage(
            "execution_retry",
            "context_missing",
            text,
            "worker_team",
            "correct_execution_condition_and_retry",
            "same_slice",
            True,
            True,
            False,
            ["inspect the incomplete execution evidence", "retry the affected slice with the missing context or budget repaired"],
            ["the execution has fresh evidence or a corrected runtime condition"],
            evidence_payload,
        )
    if _mentions_any(lowered, ("contract", "acceptance", "validation", "claimed", "coverage", "semantic")):
        return _triage(
            "contract_validation",
            "contract_or_validation_gap",
            text,
            "architect",
            "repair_validation_contract",
            "validation_only",
            True,
            True,
            False,
            [
                "map the failed evidence back to the parent acceptance contract",
                "add or repair validation obligations for every uncovered acceptance item",
                "retry only the contract slice that remains unproven",
            ],
            [
                "validation obligations cover the blocked acceptance items",
                "retry task owns a precise subset of the parent contract",
            ],
            evidence_payload,
        )
    if normalized in {"test_failure", "validation_failure", "result_contract_error"}:
        return _triage(
            "execution_retry",
            normalized,
            text,
            "worker_team",
            "rerun_focused_validation",
            "validation_only" if prior_changes else "same_slice",
            True,
            True,
            False,
            ["rerun focused validation and repair the reported evidence gap"],
            ["focused validation has fresh command output"],
            evidence_payload,
        )
    if normalized in {"context_missing", "read_budget_exhausted", "tool_contract_error", "tool_failure", "transport_failure", "timeout"}:
        return _triage(
            "execution_retry",
            normalized,
            text,
            "worker_team",
            "correct_execution_condition_and_retry",
            "same_slice",
            True,
            True,
            False,
            ["correct the execution condition identified by the blocker", "retry the affected slice"],
            ["the execution condition has been corrected or given a larger budget"],
            evidence_payload,
        )
    return _triage(
        "unknown",
        normalized or "operational_blocked",
        text,
        "operator",
        "inspect_and_route_blocker",
        "human_review",
        False,
        False,
        True,
        [
            "inspect the blocker evidence and classify the owner",
            "repair the missing state, environment, tool permission, or contract evidence",
            "retry only after the blocker has a concrete resolution",
        ],
        ["blocker owner and repair action are recorded", "the original failing precondition has changed"],
        evidence_payload,
    )


def legacy_failure_report_fields(triage: FailureTriage) -> dict[str, Any]:
    """Map the shared triage vocabulary onto persisted phase-7 report enums."""

    failure_class = {
        "requirements_gap": "unclear_requirements",
        "ownership_boundary": "ownership_violation",
        "state_precondition": "dependency_blocked",
        "environment_unavailable": "dependency_blocked",
        "tool_capability": "tool_failure",
        "contract_validation": "test_failure",
        "implementation_repair": "implementation_error",
        "execution_retry": "tool_failure",
        "reconciliation_required": "merge_conflict",
        "scope_replan": "scope_too_large",
        "unknown": "operator_escalation",
    }[triage.failure_class]
    recommended_action = {
        "pm_clarification": "ask_human",
        "reconciliation": "create_reconciliation_task",
        "replan": "split",
        "capability": "substitute",
        "wait": "block",
        "implementation_repair": "retry",
        "validation_only": "retry",
        "same_slice": "retry",
        "human_review": "ask_human",
    }.get(triage.retry_mode, "ask_human")
    severity = "blocking" if triage.requires_state_change_before_retry and not triage.same_slice_retry_allowed else "high"
    if triage.failure_class in {"execution_retry", "implementation_repair"}:
        severity = "medium"
    return {
        "failure_class": failure_class,
        "recommended_action": recommended_action,
        "severity": severity,
        "operator_attention_required": [] if triage.same_slice_retry_allowed else triage.retry_conditions,
        "metadata": {"failure_triage": triage.to_dict()},
    }


def _triage(
    failure_class: FailureClass,
    reason_code: str,
    reason: str,
    owner: str,
    recommended_action: str,
    retry_mode: str,
    retryable: bool,
    same_slice_retry_allowed: bool,
    requires_state_change_before_retry: bool,
    repair_path: list[str],
    retry_conditions: list[str],
    evidence: dict[str, Any],
) -> FailureTriage:
    return FailureTriage(
        failure_class=failure_class,
        reason_code=reason_code,
        reason=reason,
        owner=owner,
        recommended_action=recommended_action,
        retry_mode=retry_mode,
        retryable=retryable,
        same_slice_retry_allowed=same_slice_retry_allowed,
        requires_state_change_before_retry=requires_state_change_before_retry,
        repair_path=repair_path,
        retry_conditions=retry_conditions,
        evidence=evidence,
    )


def _normalize(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def _mentions_any(text: str, needles: tuple[str, ...]) -> bool:
    return any(needle in text for needle in needles)


def _is_ownership_boundary(text: str, normalized: str) -> bool:
    if normalized in {
        "ownership_violation",
        "ownership_boundary",
        "ownership_boundary_requires_repair",
        "path_expansion_required",
    }:
        return True
    ownership_markers = (
        "outside owned paths",
        "outside owned path",
        "outside ownership boundary",
        "outside authorized scope",
        "outside this slice",
        "not in owned paths",
        "not within owned paths",
        "path expansion required",
        "requires path expansion",
        "owned_paths do not include",
    )
    if _mentions_any(text, ownership_markers):
        return True
    package_surface = (
        "package root",
        "package initializer",
        "__init__.py",
        "public api",
        "entrypoint",
        "export",
    )
    return _mentions_any(text, package_surface) and _mentions_any(text, ("outside", "owned", "scope", "authorized"))


def _is_implementation_repair(text: str, normalized: str, failure_subtype: str | None) -> bool:
    if normalized in {"implementation_repair", "implementation_error"}:
        return True
    if failure_subtype in {
        "missing_export",
        "missing_import",
        "runtime_type_error",
        "assertion_failure",
        "test_environment_setup",
    }:
        return True
    if failure_subtype == "environment_failure" and _looks_like_repo_local_test_setup(text):
        return True
    return _looks_like_repo_local_test_setup(text)


def _looks_like_repo_local_test_setup(text: str) -> bool:
    return _mentions_any(
        text,
        (
            "appregistrynotready",
            "apps aren't loaded yet",
            "django.setup",
            "django_settings_module",
            "test settings",
            "pytest-django",
        ),
    )
