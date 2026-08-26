from __future__ import annotations

from .outcomes import PolicyOutcome, make_policy_outcome


def tool_request_policy_outcome(
    *,
    status: str,
    permission_class: str,
    approval_required: bool,
    denied: bool,
    reason: str,
) -> PolicyOutcome:
    if denied:
        return make_policy_outcome("request_changes", owner="worker_team", retryable=True, reason=reason)
    if approval_required or status == "waiting_for_approval":
        return make_policy_outcome("needs_operator", owner="operator", retryable=True, reason=reason)
    return make_policy_outcome(
        "accept",
        owner="tool_executor",
        retryable=False,
        reason=f"{permission_class} tool request is ready for execution",
    )


def command_allowlist_policy_outcome(*, status: str, reason: str) -> PolicyOutcome:
    if status == "requested":
        return make_policy_outcome("needs_operator", owner="operator", retryable=True, reason=reason)
    if status == "approved":
        return make_policy_outcome("accept", owner="worker_team", retryable=False, reason=reason)
    if status == "rejected":
        return make_policy_outcome("request_changes", owner="worker_team", retryable=True, reason=reason)
    return make_policy_outcome(
        "needs_operator",
        owner="operator",
        retryable=False,
        reason=f"unmapped test-command allowlist status {status}: {reason}",
    )


def tool_execution_policy_outcome(
    *,
    status: str,
    error_class: str | None,
    allowlist_request_id: str | None,
    reason: str,
) -> PolicyOutcome:
    if status == "succeeded":
        return make_policy_outcome("accept", owner="worker_team", retryable=False, reason=reason)
    if error_class == "permission_denied" and allowlist_request_id:
        return make_policy_outcome("needs_operator", owner="operator", retryable=True, reason=reason)
    if error_class in {"permission_denied", "ownership_violation", "validation_error"}:
        return make_policy_outcome("request_changes", owner="worker_team", retryable=True, reason=reason)
    if error_class == "dependency_blocked":
        return make_policy_outcome(
            "needs_capability",
            owner="engineering_lead",
            retryable=True,
            reason=f"target environment is missing a required dependency; escalate installation or an approved runtime: {reason}",
        )
    if error_class == "timeout":
        return make_policy_outcome("retryable_block", owner="worker_team", retryable=True, reason=reason)
    return make_policy_outcome("retryable_block", owner="tool_executor", retryable=True, reason=reason)
