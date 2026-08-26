from __future__ import annotations

from .outcomes import PolicyOutcome, make_policy_outcome


def path_expansion_policy_outcome(*, status: str, reason: str) -> PolicyOutcome:
    if status == "requested":
        return make_policy_outcome("retryable_block", owner="team_lead", retryable=True, reason=reason)
    if status == "approved":
        return make_policy_outcome("accept", owner="worker_team", retryable=False, reason=reason)
    if status == "denied":
        return make_policy_outcome("request_changes", owner="worker_team", retryable=True, reason=reason)
    if status == "operator_required":
        return make_policy_outcome("needs_operator", owner="operator", retryable=True, reason=reason)
    if status == "expired":
        return make_policy_outcome("accept", owner="worker_team", retryable=False, reason=reason)
    if status == "revoked":
        return make_policy_outcome("hard_block", owner="operator", retryable=False, reason=reason)
    return make_policy_outcome(
        "needs_operator",
        owner="operator",
        retryable=False,
        reason=f"unmapped path expansion status {status}: {reason}",
    )
