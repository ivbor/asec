from asec.policies import (
    async_unblock_policy_outcome,
    failure_report_policy_outcome,
    make_policy_outcome,
    merge_readiness_policy_outcome,
    path_expansion_policy_outcome,
    policy_is_retryable,
    policy_kind,
    policy_owner,
    post_merge_validation_policy_outcome,
    reconciliation_policy_outcome,
    safe_review_policy_outcome,
    command_allowlist_policy_outcome,
    tool_execution_policy_outcome,
    tool_request_policy_outcome,
    worker_subloop_review_policy_outcome,
    worker_team_review_policy_outcome,
    worker_triage_policy_outcome,
)


def test_policy_outcome_defaults_retryability_by_kind():
    assert make_policy_outcome("request_changes", owner="team_lead", reason="fix evidence").retryable is True
    assert make_policy_outcome("hard_block", owner="engineering_lead", reason="blocked by related task").retryable is False
    assert make_policy_outcome("needs_operator", owner="operator", reason="manual decision").retryable is False


def test_policy_dict_helpers_accept_dataclass_and_dict():
    outcome = make_policy_outcome("retryable_block", owner="worker_team", reason="retry after correction")

    assert policy_kind(outcome) == "retryable_block"
    assert policy_owner(outcome) == "worker_team"
    assert policy_is_retryable(outcome) is True
    assert policy_kind(outcome.to_dict()) == "retryable_block"
    assert policy_owner(outcome.to_dict()) == "worker_team"
    assert policy_is_retryable(outcome.to_dict()) is True
    assert policy_kind(None) is None
    assert policy_owner({}) is None
    assert policy_is_retryable({}) is False


def test_worker_triage_policy_maps_existing_actions():
    cases = {
        "implementation_review": ("request_changes", "team_lead", True),
        "request_pm_clarification": ("needs_pm", "pm", True),
        "request_tool_policy_remediation": ("needs_capability", "engineering_lead", True),
        "blocked_by_existing_follow_up": ("hard_block", "engineering_lead", False),
        "reject_attempt": ("failed", "worker_team", False),
    }

    for action, expected in cases.items():
        outcome = worker_triage_policy_outcome(recommended_action=action, reason="reason")

        assert (outcome.kind, outcome.owner, outcome.retryable) == expected
        assert outcome.reason == "reason"


def test_worker_triage_policy_routes_unknown_actions_to_operator():
    outcome = worker_triage_policy_outcome(recommended_action="new_unmapped_action", reason="unexpected")

    assert outcome.to_dict() == {
        "kind": "needs_operator",
        "owner": "operator",
        "retryable": False,
        "reason": "unmapped worker triage action new_unmapped_action: unexpected",
    }


def test_worker_team_review_policy_maps_existing_actions():
    cases = {
        "accept": ("accept", "operator", False),
        "continue_some": ("retryable_block", "worker_team", True),
        "retry_some": ("retryable_block", "worker_team", True),
        "retry_all": ("retryable_block", "worker_team", True),
    }

    for action, expected in cases.items():
        outcome = worker_team_review_policy_outcome(recommended_action=action, reason="reason")

        assert (outcome.kind, outcome.owner, outcome.retryable) == expected
        assert outcome.reason == "reason"


def test_worker_team_review_policy_routes_unknown_actions_to_operator():
    outcome = worker_team_review_policy_outcome(recommended_action="invent", reason="unexpected")

    assert outcome.to_dict() == {
        "kind": "needs_operator",
        "owner": "operator",
        "retryable": False,
        "reason": "unmapped worker-team review action invent: unexpected",
    }


def test_worker_subloop_review_policy_maps_implementation_review_by_verdict():
    cases = {
        "approve": ("accept", "worker_team", False),
        "request_changes": ("request_changes", "worker_team", True),
        "block": ("hard_block", "engineering_lead", False),
    }

    for verdict, expected in cases.items():
        outcome = worker_subloop_review_policy_outcome(
            recommended_action="implementation_review",
            verdict=verdict,
            reason="reason",
        )

        assert (outcome.kind, outcome.owner, outcome.retryable) == expected
        assert outcome.reason == "reason"


def test_worker_subloop_review_policy_maps_blocking_actions():
    cases = {
        "request_tool_policy_remediation": ("needs_capability", "engineering_lead", True),
        "request_pm_clarification": ("needs_pm", "pm", True),
        "request_tool_contract_correction": ("request_changes", "worker_team", True),
        "reject_attempt": ("failed", "worker_team", False),
    }

    for action, expected in cases.items():
        outcome = worker_subloop_review_policy_outcome(
            recommended_action=action,
            verdict="block",
            reason="reason",
        )

        assert (outcome.kind, outcome.owner, outcome.retryable) == expected


def test_worker_subloop_review_policy_routes_unknown_actions_to_operator():
    outcome = worker_subloop_review_policy_outcome(
        recommended_action="invent",
        verdict="block",
        reason="unexpected",
    )

    assert outcome.to_dict() == {
        "kind": "needs_operator",
        "owner": "operator",
        "retryable": False,
        "reason": "unmapped worker-subloop action invent: unexpected",
    }


def test_tool_request_policy_maps_permission_decisions():
    allowed = tool_request_policy_outcome(
        status="validated",
        permission_class="read_only",
        approval_required=False,
        denied=False,
        reason="allowed",
    )
    approval = tool_request_policy_outcome(
        status="waiting_for_approval",
        permission_class="network_access",
        approval_required=True,
        denied=False,
        reason="network access requires approval",
    )
    denied = tool_request_policy_outcome(
        status="denied",
        permission_class="destructive",
        approval_required=False,
        denied=True,
        reason="destructive actions are denied by default",
    )

    assert (allowed.kind, allowed.owner, allowed.retryable) == ("accept", "tool_executor", False)
    assert (approval.kind, approval.owner, approval.retryable) == ("needs_operator", "operator", True)
    assert (denied.kind, denied.owner, denied.retryable) == ("request_changes", "worker_team", True)


def test_test_command_allowlist_policy_maps_review_statuses():
    requested = command_allowlist_policy_outcome(status="requested", reason="allowlist needed")
    approved = command_allowlist_policy_outcome(status="approved", reason="allowed")
    rejected = command_allowlist_policy_outcome(status="rejected", reason="too broad")

    assert (requested.kind, requested.owner, requested.retryable) == ("needs_operator", "operator", True)
    assert (approved.kind, approved.owner, approved.retryable) == ("accept", "worker_team", False)
    assert (rejected.kind, rejected.owner, rejected.retryable) == ("request_changes", "worker_team", True)


def test_tool_execution_policy_maps_failure_classes():
    needs_operator = tool_execution_policy_outcome(
        status="failed",
        error_class="permission_denied",
        allowlist_request_id="allow-1",
        reason="allowlist required",
    )
    permanent_denial = tool_execution_policy_outcome(
        status="failed",
        error_class="permission_denied",
        allowlist_request_id=None,
        reason="permanently denied",
    )
    timeout = tool_execution_policy_outcome(
        status="failed",
        error_class="timeout",
        allowlist_request_id=None,
        reason="timed out",
    )
    dependency = tool_execution_policy_outcome(
        status="failed",
        error_class="dependency_blocked",
        allowlist_request_id=None,
        reason="required command dependency is unavailable",
    )

    assert (needs_operator.kind, needs_operator.owner, needs_operator.retryable) == ("needs_operator", "operator", True)
    assert (permanent_denial.kind, permanent_denial.owner, permanent_denial.retryable) == (
        "request_changes",
        "worker_team",
        True,
    )
    assert (timeout.kind, timeout.owner, timeout.retryable) == ("retryable_block", "worker_team", True)
    assert (dependency.kind, dependency.owner, dependency.retryable) == ("needs_capability", "engineering_lead", True)
    assert "escalate installation or an approved runtime" in dependency.reason


def test_safe_review_policy_maps_known_verdicts():
    approved = safe_review_policy_outcome(verdict="approve", applied=True, reason="approved")
    changes = safe_review_policy_outcome(verdict="needs_human", applied=True, reason="needs changes")
    skipped = safe_review_policy_outcome(verdict=None, applied=False, reason="no review")

    assert (approved.kind, approved.owner, approved.retryable) == ("accept", "autonomy", False)
    assert (changes.kind, changes.owner, changes.retryable) == ("request_changes", "worker_team", True)
    assert (skipped.kind, skipped.owner, skipped.retryable) == ("needs_operator", "operator", False)


def test_async_unblock_policy_maps_actions():
    retry = async_unblock_policy_outcome(action="retry_async_dispatch_job", reason="retry")
    recover = async_unblock_policy_outcome(action="recover_async_dispatch_job", reason="recover")
    abandon = async_unblock_policy_outcome(action="abandon_async_dispatch_job", reason="abandon")

    assert (retry.kind, retry.owner, retry.retryable) == ("retryable_block", "worker_team", True)
    assert (recover.kind, recover.owner, recover.retryable) == ("retryable_block", "worker_team", True)
    assert (abandon.kind, abandon.owner, abandon.retryable) == ("failed", "operator", False)


def test_path_expansion_policy_maps_statuses():
    cases = {
        "requested": ("retryable_block", "team_lead", True),
        "approved": ("accept", "worker_team", False),
        "denied": ("request_changes", "worker_team", True),
        "operator_required": ("needs_operator", "operator", True),
        "expired": ("accept", "worker_team", False),
        "revoked": ("hard_block", "operator", False),
    }

    for status, expected in cases.items():
        outcome = path_expansion_policy_outcome(status=status, reason="reason")

        assert (outcome.kind, outcome.owner, outcome.retryable) == expected


def test_merge_readiness_policy_maps_statuses():
    cases = {
        "ready": ("accept", "engineering_lead", False),
        "blocked": ("request_changes", "worker_team", True),
        "needs_reconciliation": ("hard_block", "engineering_lead", False),
        "pending": ("retryable_block", "engineering_lead", True),
    }

    for status, expected in cases.items():
        outcome = merge_readiness_policy_outcome(status=status, blocking_reasons=["reason"])

        assert (outcome.kind, outcome.owner, outcome.retryable) == expected
        assert outcome.reason == "reason"


def test_failure_report_policy_maps_recommended_actions():
    cases = {
        "create_reconciliation_task": ("needs_capability", "engineering_lead", True),
        "retry": ("retryable_block", "worker_team", True),
        "ask_human": ("needs_operator", "operator", True),
        "block": ("hard_block", "engineering_lead", False),
    }

    for action, expected in cases.items():
        outcome = failure_report_policy_outcome(
            recommended_action=action,
            severity="high",
            status="open",
            reason="reason",
        )

        assert (outcome.kind, outcome.owner, outcome.retryable) == expected


def test_reconciliation_policy_maps_proposal_actions():
    created = reconciliation_policy_outcome(action="proposal_created", reason="created")
    existing = reconciliation_policy_outcome(action="existing_proposal", reason="exists")

    assert (created.kind, created.owner, created.retryable) == ("needs_operator", "operator", True)
    assert (existing.kind, existing.owner, existing.retryable) == ("retryable_block", "engineering_lead", True)


def test_post_merge_validation_policy_maps_statuses():
    passed = post_merge_validation_policy_outcome(status="passed", failures=[], reason="passed")
    failed = post_merge_validation_policy_outcome(status="failed", failures=["tests failed"], reason="failed")
    blocked = post_merge_validation_policy_outcome(status="blocked", failures=["manual check blocked"], reason="blocked")

    assert (passed.kind, passed.owner, passed.retryable) == ("accept", "operator", False)
    assert (failed.kind, failed.owner, failed.retryable) == ("request_changes", "worker_team", True)
    assert failed.reason == "tests failed"
    assert (blocked.kind, blocked.owner, blocked.retryable) == ("hard_block", "operator", False)
