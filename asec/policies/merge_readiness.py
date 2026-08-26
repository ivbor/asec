from __future__ import annotations

from .outcomes import PolicyOutcome, make_policy_outcome


def merge_readiness_policy_outcome(*, status: str, blocking_reasons: list[str]) -> PolicyOutcome:
    reason = _reason(status, blocking_reasons)
    if status == "ready":
        return make_policy_outcome("accept", owner="engineering_lead", retryable=False, reason=reason)
    if status == "blocked":
        return make_policy_outcome("request_changes", owner="worker_team", retryable=True, reason=reason)
    if status == "needs_reconciliation":
        return make_policy_outcome("hard_block", owner="engineering_lead", retryable=False, reason=reason)
    if status == "pending":
        return make_policy_outcome("retryable_block", owner="engineering_lead", retryable=True, reason=reason)
    return make_policy_outcome(
        "needs_operator",
        owner="operator",
        retryable=False,
        reason=f"unmapped merge readiness status {status}: {reason}",
    )


def _reason(status: str, blocking_reasons: list[str]) -> str:
    if blocking_reasons:
        return "; ".join(blocking_reasons)
    return f"merge readiness status is {status}"
