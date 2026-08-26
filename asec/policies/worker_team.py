from __future__ import annotations

from .outcomes import PolicyOutcome, make_policy_outcome


_ACTION_OUTCOMES = {
    "accept": ("accept", "operator", False),
    "continue_some": ("retryable_block", "worker_team", True),
    "retry_some": ("retryable_block", "worker_team", True),
    "retry_all": ("retryable_block", "worker_team", True),
}


def worker_team_review_policy_outcome(*, recommended_action: str, reason: str) -> PolicyOutcome:
    mapping = _ACTION_OUTCOMES.get(recommended_action)
    if mapping is None:
        return make_policy_outcome(
            "needs_operator",
            owner="operator",
            retryable=False,
            reason=f"unmapped worker-team review action {recommended_action}: {reason}",
        )
    kind, owner, retryable = mapping
    return make_policy_outcome(kind, owner=owner, retryable=retryable, reason=reason)
