from __future__ import annotations

from asec.failure_triage import triage_failure
from asec.escalations import blocked_escalation_payload
from asec.review.triage_policy import decide_worker_triage
from asec.worker.subloop_escalation import terminal_escalation_payload
from asec.policies import blocker_type_from_text, retry_policy_for_blocker


def test_ownership_boundary_requires_state_change_before_retry():
    triage = triage_failure(
        "The required package initializer is outside owned paths; path expansion required."
    )

    assert triage.failure_class == "ownership_boundary"
    assert triage.reason_code == "ownership_boundary_requires_repair"
    assert triage.same_slice_retry_allowed is False
    assert triage.requires_state_change_before_retry is True
    assert triage.recommended_action == "expand_owned_paths_or_replan_slice_ownership"


def test_retry_policy_uses_shared_ownership_triage():
    blocker = "ownership_violation: __init__.py export is outside this slice's owned paths"

    assert blocker_type_from_text(blocker) == "ownership_boundary_requires_repair"
    policy = retry_policy_for_blocker(blocker_text=blocker)

    assert policy.blocker_type == "ownership_boundary_requires_repair"
    assert policy.mode == "replan"
    assert policy.owner == "architect"


def test_worker_blocker_triage_carries_shared_failure_triage():
    decision = decide_worker_triage(
        {
            "blocker_report": {
                "blocker_type": "ownership_violation",
                "blocked_on": "billing_platform/__init__.py is outside owned paths",
                "why_worker_cannot_continue": "public API export repair is outside this slice",
                "recommended_repair": "expand owned paths or replan slice ownership",
                "evidence": ["ImportError: cannot import name BillingPlatform"],
            }
        },
        related_work_packet={"related_items": []},
        existing_follow_up=None,
        sprint_plan_id="sprint-1",
    )

    assert decision.recommended_action == "create_follow_up_candidate"
    assert decision.failure_triage["failure_class"] == "ownership_boundary"
    assert decision.failure_triage["requires_state_change_before_retry"] is True


def test_subloop_terminal_escalation_embeds_shared_triage():
    payload = terminal_escalation_payload(
        {
            "id": "subloop-1",
            "task_id": "task-1",
            "project_id": "project-1",
            "status": "blocked",
        },
        {
            "id": "attempt-1",
            "worker_run_id": "run-1",
            "attempt_number": 1,
            "status": "blocked",
            "critique": "Path expansion required because package root __init__.py is outside owned paths.",
        },
    )

    assert payload["failure_triage"]["failure_class"] == "ownership_boundary"
    assert payload["escalation"]["reason_code"] == "ownership_boundary_requires_repair"


def test_chaos_failure_classes_share_retry_and_escalation_contracts():
    cases = [
        ("unclear_requirements", "missing acceptance details", "requirements_gap", False),
        ("ownership_violation", "__init__.py outside owned paths", "ownership_boundary", False),
        ("dependency_blocked", "dependency service unavailable", "tool_capability", False),
        ("validation_contract_error", "validation obligation missing", "contract_validation", True),
        ("implementation_repair", "TypeError in focused parent spec", "implementation_repair", True),
        ("tool_contract_error", "schema_invalid in tool request", "execution_retry", True),
        ("merge_conflict", "merge conflict requires reconciliation", "reconciliation_required", False),
        ("scope_too_large", "scope too large for worker", "scope_replan", False),
    ]

    for blocker_type, text, expected_class, same_slice in cases:
        triage = triage_failure(text, blocker_type=blocker_type)
        policy = retry_policy_for_blocker(blocker_type, text)

        assert triage.failure_class == expected_class
        assert triage.same_slice_retry_allowed is same_slice
        if triage.requires_state_change_before_retry:
            assert policy.mode in {"capability", "pm_clarification", "reconciliation", "replan", "wait"}


def test_direct_blocked_escalations_also_embed_shared_triage():
    payload = blocked_escalation_payload(
        reason_code="team_decomposition_contract_invalid",
        reason="team lead decomposition failed validation: dependency graph has unknown dependency",
        owner="team_lead",
        recommended_action="repair_team_decomposition_contract",
        repair_path=["repair dependency graph"],
        retry_conditions=["dependencies resolve"],
        created_by="test",
    )

    assert payload["failure_triage"]["failure_class"] == "contract_validation"
    assert payload["failure_triage"]["retry_conditions"]
