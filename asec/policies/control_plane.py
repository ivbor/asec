from __future__ import annotations

from .outcomes import PolicyOutcome, make_policy_outcome


def safe_review_policy_outcome(*, verdict: str | None, applied: bool, reason: str) -> PolicyOutcome:
    if not applied:
        return make_policy_outcome("needs_operator", owner="operator", retryable=False, reason=reason)
    if verdict == "approve":
        return make_policy_outcome("accept", owner="autonomy", retryable=False, reason=reason)
    if verdict in {"request_changes", "needs_human", "block"}:
        return make_policy_outcome("request_changes", owner="worker", retryable=True, reason=reason)
    return make_policy_outcome(
        "needs_operator",
        owner="operator",
        retryable=False,
        reason=f"safe review policy applied unknown verdict {verdict}: {reason}",
    )
