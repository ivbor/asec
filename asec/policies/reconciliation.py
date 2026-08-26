from __future__ import annotations

from .outcomes import PolicyOutcome, make_policy_outcome


def reconciliation_policy_outcome(*, action: str, reason: str) -> PolicyOutcome:
    if action == "proposal_created":
        return make_policy_outcome("needs_operator", owner="operator", retryable=True, reason=reason)
    if action == "existing_proposal":
        return make_policy_outcome("retryable_block", owner="engineering_lead", retryable=True, reason=reason)
    return make_policy_outcome(
        "needs_operator",
        owner="operator",
        retryable=False,
        reason=f"unmapped reconciliation action {action}: {reason}",
    )
