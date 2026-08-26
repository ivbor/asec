from __future__ import annotations

from .outcomes import PolicyOutcome, make_policy_outcome


def failure_report_policy_outcome(*, recommended_action: str, severity: str, status: str, reason: str) -> PolicyOutcome:
    if status != "open":
        return make_policy_outcome("accept", owner="engineering_lead", retryable=False, reason=reason)
    if recommended_action == "create_reconciliation_task":
        return make_policy_outcome("needs_capability", owner="engineering_lead", retryable=True, reason=reason)
    if recommended_action == "retry":
        return make_policy_outcome("retryable_block", owner="worker_team", retryable=True, reason=reason)
    if recommended_action == "ask_human":
        return make_policy_outcome("needs_operator", owner="operator", retryable=severity != "blocking", reason=reason)
    if recommended_action == "block":
        return make_policy_outcome("hard_block", owner="engineering_lead", retryable=False, reason=reason)
    return make_policy_outcome(
        "needs_operator",
        owner="operator",
        retryable=False,
        reason=f"unmapped failure report action {recommended_action}: {reason}",
    )
