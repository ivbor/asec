import json

import pytest

from asec.monitoring.artifacts import read_artifact
from asec.monitoring.audit import list_events
from asec.review.failure_triage import create_failure_report, create_failure_reports_for_merge_readiness
from asec.review.failure_triage import get_failure_report, list_failure_reports
from asec.review.merge_readiness import create_deterministic_merge_readiness_check
from asec.review.models import FailureReportCreate
from asec.tools.models import ToolRequestCreate
from asec.worker.models import WorkerDecisionCreate, WorkerResultCreate
from asec.worker.models import WorkerReviewCreate
from asec.worker.models import WorkerRunCreate
from asec.control.projects import create_project
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.tasks import create_task
from asec.tools.executor import create_tool_request
from asec.worker.workers import create_worker_review, create_worker_run, decide_worker_run, submit_worker_result
from tests.review.test_merge_readiness import create_accepted_worker_run
from tests.worker.test_workers import create_ready_task_with_context


def test_failure_report_records_phase7_workflow_failure_package(conn, config):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
        conflict_paths=["pkg/module.py"],
    )

    report_id = create_failure_report(
        conn,
        config,
        FailureReportCreate(
            project_id=project_id,
            task_id=task_id,
            worker_run_id=run_id,
            merge_readiness_check_id=check_id,
            source_type="merge",
            failure_class="merge_conflict",
            severity="high",
            summary="Merge readiness found a conflict in pkg/module.py.",
            root_cause="Worker output overlaps another accepted change.",
            evidence_refs=[f"merge_readiness_check:{check_id}", f"worker_run:{run_id}"],
            recommended_action="create_reconciliation_task",
            operator_attention_required=["Review conflict before creating reconciliation work."],
            metadata={"conflict_paths": ["pkg/module.py"]},
        ),
        actor="engineering_lead",
    )

    report = get_failure_report(conn, report_id)
    assert report["project_id"] == project_id
    assert report["task_id"] == task_id
    assert report["worker_run_id"] == run_id
    assert report["merge_readiness_check_id"] == check_id
    assert report["source_type"] == "merge"
    assert report["failure_class"] == "merge_conflict"
    assert report["severity"] == "high"
    assert report["recommended_action"] == "create_reconciliation_task"
    assert report["policy_outcome"] == {
        "kind": "needs_capability",
        "owner": "engineering_lead",
        "retryable": True,
        "reason": "Merge readiness found a conflict in pkg/module.py.",
    }
    assert report["operator_attention_required"] == ["Review conflict before creating reconciliation work."]
    assert report["metadata"]["conflict_paths"] == ["pkg/module.py"]
    assert report["metadata"]["failure_triage"]["failure_class"] == "reconciliation_required"
    assert report["metadata"]["failure_report_triage_mapping"]["failure_class"] == "merge_conflict"
    assert list_failure_reports(conn, worker_run_id=run_id)[0]["id"] == report_id
    assert list_failure_reports(conn, merge_readiness_check_id=check_id)[0]["id"] == report_id
    assert list_failure_reports(conn, failure_class="merge_conflict")[0]["id"] == report_id
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (report["report_ref"],)).fetchone()
    assert artifact["artifact_type"] == "failure_report"
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["id"] == report_id
    assert payload["failure_class"] == "merge_conflict"
    event = next(event for event in list_events(conn) if event["event_type"] == "failure_report.created")
    assert event["target_id"] == report_id
    event_metadata = json.loads(event["metadata"])
    assert event_metadata["report_ref"] == report["report_ref"]
    assert event_metadata["policy_outcome"]["kind"] == "needs_capability"


def test_failure_report_rejects_invalid_phase7_values(conn, config):
    project_id, task_id, *_ = create_accepted_worker_run(conn, config)

    with pytest.raises(ValueError, match="invalid failure class"):
        create_failure_report(
            conn,
            config,
            FailureReportCreate(
                project_id=project_id,
                task_id=task_id,
                source_type="merge",
                failure_class="unknown",
                severity="high",
                summary="Bad class",
                recommended_action="block",
            ),
        )

    with pytest.raises(ValueError, match="invalid recommended action"):
        create_failure_report(
            conn,
            config,
            FailureReportCreate(
                project_id=project_id,
                task_id=task_id,
                source_type="merge",
                failure_class="merge_conflict",
                severity="high",
                summary="Bad action",
                recommended_action="invent",
            ),
        )


def test_failure_report_requires_linked_worker_run_to_match_task(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    other_project_id = create_project(conn, config, ProjectCreate("Other", "Other project", str(config.root)))
    other_task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=other_project_id,
            title="Other task",
            goal="Do other work",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["other work is done"],
        ),
    )
    conn.execute("UPDATE tasks SET context_bundle_id = ? WHERE id = ?", ("context-other", other_task_id))
    conn.execute("UPDATE tasks SET status = ? WHERE id = ?", ("ready", other_task_id))
    other_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=other_task_id), actor="worker")

    with pytest.raises(ValueError, match="worker run must match"):
        create_failure_report(
            conn,
            config,
            FailureReportCreate(
                project_id=project_id,
                task_id=task_id,
                worker_run_id=other_run_id,
                source_type="worker",
                failure_class="implementation_error",
                severity="medium",
                summary="Mismatched worker run",
                recommended_action="retry",
            ),
        )


def test_failure_report_requires_merge_check_to_match_worker_run(conn, config):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
    )
    other_project_id = create_project(conn, config, ProjectCreate("Other", "Other project", str(config.root)))
    other_task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=other_project_id,
            title="Other task",
            goal="Do other work",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["other work is done"],
        ),
    )

    with pytest.raises(ValueError, match="merge readiness check must match report project and task"):
        create_failure_report(
            conn,
            config,
            FailureReportCreate(
                project_id=other_project_id,
                task_id=other_task_id,
                merge_readiness_check_id=check_id,
                source_type="merge",
                failure_class="merge_conflict",
                severity="high",
                summary="Mismatched check",
                recommended_action="create_reconciliation_task",
            ),
        )


def test_failure_report_list_rejects_invalid_failure_class(conn):
    with pytest.raises(ValueError, match="invalid failure class"):
        list_failure_reports(conn, failure_class="unknown")


def test_failure_triage_creates_no_reports_for_ready_merge_check(conn, config):
    _, _, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
    )

    assert create_failure_reports_for_merge_readiness(conn, config, merge_readiness_check_id=check_id) == []
    assert list_failure_reports(conn, merge_readiness_check_id=check_id) == []


def test_failure_triage_maps_merge_conflict_to_reconciliation_report(conn, config):
    _, _, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
        conflict_paths=["pkg/module.py"],
    )

    report_ids = create_failure_reports_for_merge_readiness(conn, config, merge_readiness_check_id=check_id)
    repeated_ids = create_failure_reports_for_merge_readiness(conn, config, merge_readiness_check_id=check_id)

    assert repeated_ids == report_ids
    assert len(report_ids) == 1
    report = get_failure_report(conn, report_ids[0])
    assert report["source_type"] == "merge"
    assert report["failure_class"] == "merge_conflict"
    assert report["severity"] == "high"
    assert report["recommended_action"] == "create_reconciliation_task"
    assert report["metadata"]["conflict_paths"] == ["pkg/module.py"]


def test_failure_triage_maps_missing_tests_to_test_failure(conn, config):
    _, _, run_id, review_id, approval_id = create_accepted_worker_run(
        conn,
        config,
        task_test_expectations=["pytest --version"],
        result_tests_run=[],
        result_test_status="not_run",
    )
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
    )

    report_ids = create_failure_reports_for_merge_readiness(conn, config, merge_readiness_check_id=check_id)

    assert len(report_ids) == 1
    report = get_failure_report(conn, report_ids[0])
    assert report["source_type"] == "test"
    assert report["failure_class"] == "test_failure"
    assert report["severity"] == "high"
    assert report["recommended_action"] == "retry"
    assert report["metadata"]["required_test_evidence"] == ["pytest --version"]


def test_failure_triage_maps_owned_path_violation_to_operator_attention(conn, config):
    _, _, run_id, review_id, approval_id = create_accepted_worker_run(
        conn,
        config,
        changed_files=["pkg/module.py", "outside/file.py"],
    )
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
    )

    report_ids = create_failure_reports_for_merge_readiness(conn, config, merge_readiness_check_id=check_id)

    assert len(report_ids) == 1
    report = get_failure_report(conn, report_ids[0])
    assert report["source_type"] == "merge"
    assert report["failure_class"] == "ownership_violation"
    assert report["severity"] == "blocking"
    assert report["recommended_action"] == "ask_human"
    assert report["operator_attention_required"] == [
        "Decide whether to reject, split, or explicitly waive the ownership boundary."
    ]
    assert report["metadata"]["ownership_review"]["violations"] == ["outside/file.py"]


def test_failure_triage_maps_unresolved_tool_failure_to_retry(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    tool_request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            requesting_agent="worker",
            tool_name="read_file",
            arguments={"path": "pkg/module.py"},
            working_directory=".",
            project_id=project_id,
            task_id=task_id,
        ),
        actor="worker",
    )
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            tool_request_ids=[tool_request_id],
            tests_run=["pytest tests/test_workers.py"],
            test_status="passed",
            acceptance_criteria_coverage=["worker module is updated"],
        ),
        actor="worker",
    )
    review_id = create_worker_review(
        conn,
        config,
        WorkerReviewCreate(worker_run_id=run_id, verdict="approve", tests_reviewed=["pytest tests/test_workers.py"]),
        actor="engineering_lead",
    )
    approval_id = decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(worker_run_id=run_id, decision="accept", actor="operator", reason="accepted"),
    )
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
    )

    report_ids = create_failure_reports_for_merge_readiness(conn, config, merge_readiness_check_id=check_id)

    assert len(report_ids) == 1
    report = get_failure_report(conn, report_ids[0])
    assert report["source_type"] == "tool"
    assert report["failure_class"] == "tool_failure"
    assert report["severity"] == "medium"
    assert report["recommended_action"] == "retry"
    assert report["metadata"]["tool_failure_review"]["unresolved_failures"] == [
        {
            "tool_request_id": tool_request_id,
            "reason": "request status validated",
            "policy_outcome": {
                "kind": "retryable_block",
                "owner": "tool_executor",
                "retryable": True,
                "reason": "request status validated",
            },
        }
    ]
