import json

import pytest

from asec.planning.architecture_versions import create_architecture_package_revision
from asec.monitoring.audit import list_events
from asec.review.failure_triage import create_failure_report, create_failure_reports_for_merge_readiness
from asec.review.merge_readiness import create_deterministic_merge_readiness_check
from asec.planning.models import ArchitecturePackageRevisionCreate
from asec.review.models import FailureReportCreate
from asec.review.reconciliation import create_reconciliation_proposal_from_failure_report
from asec.review.reconciliation import list_reconciliation_proposals
from asec.planning.sprint_plans import create_sprint_plan
from asec.planning.sprint_tasks import get_sprint_task_candidate
from tests.planning.test_architecture import approve_project_requirements
from tests.planning.test_architecture_versions import make_approved_package, make_approved_package_for_project
from tests.review.test_merge_readiness import create_accepted_worker_run
from tests.planning.test_sprint_plans import sprint_plan_create


def sprint_plan_for_project(conn, config, project_id: str) -> str:
    approve_project_requirements(conn, config, project_id)
    package_id = make_approved_package_for_project(conn, config, project_id)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    return create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))


def test_reconciliation_proposal_creates_draft_task_candidate_from_merge_conflict(conn, config):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
        conflict_paths=["pkg/module.py"],
    )
    failure_report_id = create_failure_reports_for_merge_readiness(
        conn,
        config,
        merge_readiness_check_id=check_id,
        actor="engineering_lead",
    )[0]

    candidate_id = create_reconciliation_proposal_from_failure_report(
        conn,
        config,
        failure_report_id=failure_report_id,
        sprint_plan_id=sprint_plan_id,
        actor="engineering_lead",
    )
    repeated_id = create_reconciliation_proposal_from_failure_report(
        conn,
        config,
        failure_report_id=failure_report_id,
        sprint_plan_id=sprint_plan_id,
        actor="engineering_lead",
    )

    assert repeated_id == candidate_id
    candidate = get_sprint_task_candidate(conn, candidate_id)
    assert candidate["project_id"] == project_id
    assert candidate["sprint_plan_id"] == sprint_plan_id
    assert candidate["status"] == "draft"
    assert candidate["owner_role"] == "platform"
    assert json.loads(candidate["owned_paths"]) == ["pkg/module.py"]
    assert json.loads(candidate["test_expectations"]) == ["re-run merge readiness check after reconciliation"]
    assert json.loads(candidate["dependencies"]) == [
        f"source_failure_report:{failure_report_id}",
        f"source_worker_run:{run_id}",
    ]
    assert f"source:failure_report:{failure_report_id}" in json.loads(candidate["risk_notes"])
    assert list_reconciliation_proposals(conn, failure_report_id=failure_report_id)[0][
        "sprint_task_candidate_id"
    ] == candidate_id
    assert list_reconciliation_proposals(conn, failure_report_id=failure_report_id)[0]["policy_outcome"] == {
        "kind": "needs_operator",
        "owner": "operator",
        "retryable": True,
        "reason": "reconciliation proposal exists and awaits promotion",
    }
    event = next(event for event in list_events(conn) if event["event_type"] == "reconciliation.proposal_created")
    assert event["target_id"] == failure_report_id
    event_metadata = json.loads(event["metadata"])
    assert event_metadata["sprint_task_candidate_id"] == candidate_id
    assert event_metadata["policy_outcome"]["kind"] == "needs_operator"
    reused_event = next(event for event in list_events(conn) if event["event_type"] == "reconciliation.proposal_reused")
    reused_metadata = json.loads(reused_event["metadata"])
    assert reused_metadata["sprint_task_candidate_id"] == candidate_id
    assert reused_metadata["policy_outcome"] == {
        "kind": "retryable_block",
        "owner": "engineering_lead",
        "retryable": True,
        "reason": "reconciliation proposal already exists; retry after proposal promotion or rejection",
    }


def test_reconciliation_proposal_requires_reconciliation_recommendation(conn, config):
    project_id, task_id, *_ = create_accepted_worker_run(conn, config)
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)
    report_id = create_failure_report(
        conn,
        config,
        FailureReportCreate(
            project_id=project_id,
            task_id=task_id,
            source_type="test",
            failure_class="test_failure",
            severity="high",
            summary="Tests did not run.",
            recommended_action="retry",
        ),
    )

    with pytest.raises(ValueError, match="create_reconciliation_task"):
        create_reconciliation_proposal_from_failure_report(
            conn,
            config,
            failure_report_id=report_id,
            sprint_plan_id=sprint_plan_id,
        )


def test_reconciliation_proposal_rejects_sprint_plan_project_mismatch(conn, config):
    project_id, _, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    other_project_id, other_package_id = make_approved_package(conn, config)
    other_revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=other_package_id),
    )
    other_plan_id = create_sprint_plan(
        conn,
        config,
        sprint_plan_create(other_project_id, other_package_id, other_revision_id),
    )
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
        conflict_paths=["pkg/module.py"],
    )
    failure_report_id = create_failure_reports_for_merge_readiness(
        conn,
        config,
        merge_readiness_check_id=check_id,
    )[0]

    with pytest.raises(ValueError, match="project must match"):
        create_reconciliation_proposal_from_failure_report(
            conn,
            config,
            failure_report_id=failure_report_id,
            sprint_plan_id=other_plan_id,
        )

    assert list_reconciliation_proposals(conn, failure_report_id=failure_report_id) == []
