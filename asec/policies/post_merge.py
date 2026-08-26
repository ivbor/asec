from __future__ import annotations

from .outcomes import PolicyOutcome, make_policy_outcome


def post_merge_validation_policy_outcome(*, status: str, failures: list[str], reason: str) -> PolicyOutcome:
    if status == "passed":
        return make_policy_outcome("accept", owner="operator", retryable=False, reason=reason)
    if status == "failed":
        failure_reason = "; ".join(failures) if failures else reason
        return make_policy_outcome("request_changes", owner="worker_team", retryable=True, reason=failure_reason)
    if status == "blocked":
        failure_reason = "; ".join(failures) if failures else reason
        return make_policy_outcome("hard_block", owner="operator", retryable=False, reason=failure_reason)
    return make_policy_outcome(
        "needs_operator",
        owner="operator",
        retryable=False,
        reason=f"unmapped post-merge validation status {status}: {reason}",
    )
