from __future__ import annotations

from .outcomes import PolicyOutcome, make_policy_outcome


_ACTION_OUTCOMES = {
    "reject_attempt": ("failed", "worker_team", False),
    "retry_model_invocation": ("retryable_block", "worker_team", True),
    "request_tool_contract_correction": ("request_changes", "worker_team", True),
    "request_result_contract_correction": ("request_changes", "worker_team", True),
    "request_denied_tool_command_correction": ("request_changes", "worker_team", True),
    "request_tool_policy_remediation": ("needs_capability", "engineering_lead", True),
    "needs_follow_up_candidate": ("needs_capability", "engineering_lead", True),
    "create_follow_up_candidate": ("needs_capability", "engineering_lead", True),
    "request_pm_clarification": ("needs_pm", "pm", True),
    "request_structured_blocker_or_follow_up": ("request_changes", "worker_team", True),
}

_VERDICT_OUTCOMES = {
    "approve": ("accept", "worker_team", False),
    "request_changes": ("request_changes", "worker_team", True),
    "needs_human": ("request_changes", "worker_team", True),
    "block": ("hard_block", "engineering_lead", False),
}


def worker_subloop_review_policy_outcome(
    *,
    recommended_action: str | None = None,
    verdict: str,
    reason: str,
) -> PolicyOutcome:
    if recommended_action == "implementation_review":
        return _outcome_from_verdict(verdict=verdict, reason=reason)
    if recommended_action is not None:
        mapping = _ACTION_OUTCOMES.get(recommended_action)
        if mapping is not None:
            kind, owner, retryable = mapping
            return make_policy_outcome(kind, owner=owner, retryable=retryable, reason=reason)
        return make_policy_outcome(
            "needs_operator",
            owner="operator",
            retryable=False,
            reason=f"unmapped worker-subloop action {recommended_action}: {reason}",
        )
    return _outcome_from_verdict(verdict=verdict, reason=reason)


def _outcome_from_verdict(*, verdict: str, reason: str) -> PolicyOutcome:
    mapping = _VERDICT_OUTCOMES.get(verdict)
    if mapping is None:
        return make_policy_outcome(
            "needs_operator",
            owner="operator",
            retryable=False,
            reason=f"unmapped worker-subloop verdict {verdict}: {reason}",
        )
    kind, owner, retryable = mapping
    return make_policy_outcome(kind, owner=owner, retryable=retryable, reason=reason)
