import json

from asec.monitoring.artifacts import read_artifact
from asec.monitoring.audit import list_events
from asec.review.failure_triage import create_failure_reports_for_merge_readiness, get_failure_report
from asec.review.merge_readiness import create_deterministic_merge_readiness_check, get_merge_readiness_check
from asec.review.models import PostMergeValidationCreate
from asec.review.post_merge import create_post_merge_validation, get_post_merge_validation
from asec.review.reconciliation import create_reconciliation_proposal_from_failure_report
from asec.planning.sprint_tasks import get_sprint_task_candidate
from tests.review.test_merge_readiness import create_accepted_worker_run
from tests.review.test_reconciliation import sprint_plan_for_project


def test_phase7_ready_worker_result_records_merge_readiness_and_post_merge_validation(conn, config):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)

    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
        actor="engineering_lead",
    )
    validation_id = create_post_merge_validation(
        conn,
        config,
        PostMergeValidationCreate(
            merge_readiness_check_id=check_id,
            commit_ref="merge-abc123",
            commands_run=["pytest tests/test_phase7_integration.py"],
            status="passed",
            artifact_refs=["artifact:phase7-validation-log"],
            metadata={"merge_target": "main"},
        ),
        actor="operator",
    )

    check = get_merge_readiness_check(conn, check_id)
    validation = get_post_merge_validation(conn, validation_id)
    assert check["project_id"] == project_id
    assert check["task_id"] == task_id
    assert check["worker_run_id"] == run_id
    assert check["status"] == "ready"
    assert check["blocking_reasons"] == []
    assert validation["project_id"] == project_id
    assert validation["task_id"] == task_id
    assert validation["worker_run_id"] == run_id
    assert validation["merge_readiness_check_id"] == check_id
    assert validation["status"] == "passed"
    assert validation["commands_run"] == ["pytest tests/test_phase7_integration.py"]
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (validation["report_ref"],)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert artifact["artifact_type"] == "post_merge_validation"
    assert payload["id"] == validation_id
    assert payload["merge_readiness_check_id"] == check_id
    event_types = [event["event_type"] for event in list_events(conn, limit=80)]
    assert "merge_readiness.created" in event_types
    assert "post_merge_validation.created" in event_types


def test_phase7_conflicted_worker_result_creates_failure_report_and_reconciliation_proposal(conn, config):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)

    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
        conflict_paths=["pkg/module.py"],
        actor="engineering_lead",
    )
    report_ids = create_failure_reports_for_merge_readiness(
        conn,
        config,
        merge_readiness_check_id=check_id,
        actor="engineering_lead",
    )
    candidate_id = create_reconciliation_proposal_from_failure_report(
        conn,
        config,
        failure_report_id=report_ids[0],
        sprint_plan_id=sprint_plan_id,
        actor="engineering_lead",
    )

    check = get_merge_readiness_check(conn, check_id)
    report = get_failure_report(conn, report_ids[0])
    candidate = get_sprint_task_candidate(conn, candidate_id)
    assert check["status"] == "needs_reconciliation"
    assert check["conflict_review"] == {"status": "conflicts_detected", "conflict_paths": ["pkg/module.py"]}
    assert report["project_id"] == project_id
    assert report["task_id"] == task_id
    assert report["worker_run_id"] == run_id
    assert report["merge_readiness_check_id"] == check_id
    assert report["failure_class"] == "merge_conflict"
    assert report["recommended_action"] == "create_reconciliation_task"
    assert candidate["project_id"] == project_id
    assert candidate["sprint_plan_id"] == sprint_plan_id
    assert candidate["status"] == "draft"
    assert json.loads(candidate["owned_paths"]) == ["pkg/module.py"]
    assert json.loads(candidate["dependencies"]) == [
        f"source_failure_report:{report_ids[0]}",
        f"source_worker_run:{run_id}",
    ]
    event_types = [event["event_type"] for event in list_events(conn, limit=100)]
    assert "merge_readiness.created" in event_types
    assert "failure_report.created" in event_types
    assert "reconciliation.proposal_created" in event_types
