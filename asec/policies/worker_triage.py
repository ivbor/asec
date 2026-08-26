from __future__ import annotations

from .outcomes import PolicyOutcome, make_policy_outcome


_ACTION_OUTCOMES = {
    "needs_result": ("retryable_block", "worker_team", True),
    "request_pm_clarification": ("needs_pm", "pm", True),
    "reject_attempt": ("failed", "worker_team", False),
    "retry_model_invocation": ("retryable_block", "worker_team", True),
    "request_structured_blocker_or_follow_up": ("request_changes", "worker_team", True),
    "request_denied_tool_command_correction": ("request_changes", "worker_team", True),
    "request_tool_policy_remediation": ("needs_capability", "engineering_lead", True),
    "request_tool_contract_correction": ("request_changes", "worker_team", True),
    "request_result_contract_correction": ("request_changes", "worker_team", True),
    "implementation_review": ("request_changes", "team_lead", True),
    "needs_human_review": ("needs_operator", "operator", False),
    "recheck_blocker_after_follow_up_completion": ("retryable_block", "worker_team", True),
    "blocked_by_existing_follow_up": ("hard_block", "engineering_lead", False),
    "create_follow_up_candidate": ("needs_capability", "engineering_lead", True),
    "needs_follow_up_candidate": ("needs_capability", "engineering_lead", True),
}


def worker_triage_policy_outcome(*, recommended_action: str, reason: str) -> PolicyOutcome:
    mapping = _ACTION_OUTCOMES.get(recommended_action)
    if mapping is None:
        return make_policy_outcome(
            "needs_operator",
            owner="operator",
            retryable=False,
            reason=f"unmapped worker triage action {recommended_action}: {reason}",
        )
    kind, owner, retryable = mapping
    return make_policy_outcome(kind, owner=owner, retryable=retryable, reason=reason)
