import json
import shlex

import pytest

from asec.monitoring.artifacts import now
from asec.monitoring.audit import list_events
from asec.review.merge_readiness import create_deterministic_merge_readiness_check, create_merge_readiness_check
from asec.review.merge_readiness import get_merge_readiness_check
from asec.review.merge_readiness import list_merge_readiness_checks
from asec.review.models import MergeReadinessCreate
from asec.tools.models import ToolRequestCreate
from asec.worker.models import WorkerDecisionCreate, WorkerResultCreate
from asec.worker.models import WorkerReviewCreate
from asec.worker.models import WorkerRunCreate
from asec.tools.executor import create_tool_request
from asec.worker.workers import create_worker_review, create_worker_run, decide_worker_run, get_worker_run
from asec.worker.workers import submit_worker_result
from tests.worker.test_workers import create_ready_task_with_context


def create_accepted_worker_run(
    conn,
    config,
    *,
    task_test_expectations=None,
    result_tests_run=None,
    result_test_status="passed",
    changed_files=None,
    tool_request_ids=None,
):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    if task_test_expectations is not None:
        conn.execute(
            "UPDATE tasks SET test_expectations = ? WHERE id = ?",
            (json.dumps(task_test_expectations), task_id),
        )
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    effective_tool_request_ids = list(tool_request_ids or [])
    if task_test_expectations:
        test_command = shlex.split(task_test_expectations[0])
        test_request_id = create_tool_request(
            conn,
            config,
            ToolRequestCreate(
                requesting_agent="worker",
                tool_name="test_command",
                arguments={"command": test_command},
                working_directory=".",
                project_id=project_id,
                task_id=task_id,
            ),
            actor="worker",
        )
        timestamp = now()
        conn.execute(
            "UPDATE tool_requests SET status = ?, started_at = ?, completed_at = ? WHERE id = ?",
            ("succeeded", timestamp, timestamp, test_request_id),
        )
        conn.execute(
            """
            INSERT INTO tool_results
                (tool_request_id, exit_code, stdout_ref, stderr_ref, result_summary,
                 artifacts, error_class, duration_ms, token_usage)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (test_request_id, 0, None, None, "test command passed", "[]", "none", 0, None),
        )
        effective_tool_request_ids.append(test_request_id)
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=changed_files or ["pkg/module.py"],
            tool_request_ids=effective_tool_request_ids,
            tests_run=result_tests_run if result_tests_run is not None else ["pytest tests/test_workers.py"],
            test_status=result_test_status,
            acceptance_criteria_coverage=["worker module is updated"],
        ),
        actor="worker",
    )
    review_id = create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="approve",
            findings=["Worker result is reviewable"],
            tests_reviewed=["pytest tests/test_workers.py"],
            architecture_alignment="Aligned with task scope",
        ),
        actor="engineering_lead",
    )
    approval_id = decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(
            worker_run_id=run_id,
            decision="accept",
            actor="operator",
            reason="approved for merge-readiness evaluation",
        ),
    )
    return project_id, task_id, run_id, review_id, approval_id


def test_merge_readiness_check_records_worker_review_and_operator_decision(conn, config):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)

    check_id = create_merge_readiness_check(
        conn,
        config,
        MergeReadinessCreate(
            worker_run_id=run_id,
            engineering_review_id=review_id,
            operator_decision_id=approval_id,
            status="pending",
            blocking_reasons=["deterministic gate has not run yet"],
            checks={"review": "present", "operator_decision": "present"},
            required_test_evidence=["pytest tests/test_workers.py"],
            ownership_review={"owned_paths": ["pkg"]},
            tool_failure_review={"unresolved_failures": []},
            conflict_review={"status": "not_checked"},
        ),
        actor="engineering_lead",
    )

    check = get_merge_readiness_check(conn, check_id)
    run = get_worker_run(conn, run_id)
    assert check["project_id"] == project_id
    assert check["task_id"] == task_id
    assert check["worker_run_id"] == run_id
    assert check["worker_result_artifact_id"] == run["result_ref"]
    assert check["engineering_review_id"] == review_id
    assert check["operator_decision_id"] == approval_id
    assert check["status"] == "pending"
    assert check["policy_outcome"] == {
        "kind": "retryable_block",
        "owner": "engineering_lead",
        "retryable": True,
        "reason": "deterministic gate has not run yet",
    }
    assert check["blocking_reasons"] == ["deterministic gate has not run yet"]
    assert check["checks"] == {"review": "present", "operator_decision": "present"}
    assert check["required_test_evidence"] == ["pytest tests/test_workers.py"]
    assert check["ownership_review"] == {"owned_paths": ["pkg"]}
    assert check["tool_failure_review"] == {"unresolved_failures": []}
    assert check["conflict_review"] == {"status": "not_checked"}
    assert list_merge_readiness_checks(conn, worker_run_id=run_id)[0]["id"] == check_id
    assert list_merge_readiness_checks(conn, task_id=task_id)[0]["id"] == check_id
    assert list_merge_readiness_checks(conn, project_id=project_id)[0]["id"] == check_id
    assert list_merge_readiness_checks(conn, status="pending")[0]["id"] == check_id
    event = next(event for event in list_events(conn) if event["event_type"] == "merge_readiness.created")
    assert event["target_id"] == check_id
    event_metadata = json.loads(event["metadata"])
    assert event_metadata["worker_run_id"] == run_id
    assert event_metadata["policy_outcome"]["kind"] == "retryable_block"


def test_merge_readiness_check_rejects_invalid_status(conn, config):
    _, _, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)

    with pytest.raises(ValueError, match="invalid merge readiness status"):
        create_merge_readiness_check(
            conn,
            config,
            MergeReadinessCreate(
                worker_run_id=run_id,
                engineering_review_id=review_id,
                operator_decision_id=approval_id,
                status="unknown",
            ),
        )


def test_merge_readiness_check_requires_worker_result(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")

    with pytest.raises(ValueError, match="requires worker result artifact"):
        create_merge_readiness_check(
            conn,
            config,
            MergeReadinessCreate(
                worker_run_id=run_id,
                engineering_review_id="review-1",
                operator_decision_id="approval-1",
            ),
        )


def test_merge_readiness_check_requires_matching_review_and_decision(conn, config):
    _, _, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)

    with pytest.raises(ValueError, match="requires engineering-lead review"):
        create_merge_readiness_check(
            conn,
            config,
            MergeReadinessCreate(
                worker_run_id=run_id,
                engineering_review_id="wrong-review",
                operator_decision_id=approval_id,
            ),
        )

    with pytest.raises(ValueError, match="requires operator decision"):
        create_merge_readiness_check(
            conn,
            config,
            MergeReadinessCreate(
                worker_run_id=run_id,
                engineering_review_id=review_id,
                operator_decision_id="wrong-approval",
            ),
        )


def test_merge_readiness_list_rejects_invalid_status(conn):
    with pytest.raises(ValueError, match="invalid merge readiness status"):
        list_merge_readiness_checks(conn, status="unknown")


def test_deterministic_merge_readiness_marks_clean_worker_run_ready(conn, config):
    _, _, run_id, review_id, approval_id = create_accepted_worker_run(
        conn,
        config,
        task_test_expectations=["pytest --version"],
        result_tests_run=["pytest --version"],
    )

    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
    )

    check = get_merge_readiness_check(conn, check_id)
    assert check["status"] == "ready"
    assert check["policy_outcome"] == {
        "kind": "accept",
        "owner": "engineering_lead",
        "retryable": False,
        "reason": "merge readiness status is ready",
    }
    assert check["blocking_reasons"] == []
    assert check["checks"] == {
        "conflicts": "passed",
        "engineering_review": "passed",
        "operator_decision": "passed",
        "ownership": "passed",
        "review_required_changes": "passed",
        "test_expectations": "passed",
        "tool_failures": "passed",
        "worker_run_status": "passed",
    }
    assert check["required_test_evidence"] == ["pytest --version"]
    assert check["ownership_review"]["violations"] == []


def test_deterministic_merge_readiness_accepts_structured_test_command_evidence(conn, config):
    _, _, run_id, review_id, approval_id = create_accepted_worker_run(
        conn,
        config,
        task_test_expectations=[".venv/bin/python -m pytest tests/test_workers.py"],
        result_tests_run=[
            "{'command': ['.venv/bin/python', '-m', 'pytest', 'tests/test_workers.py'], "
            "'status': 'passed', 'summary': '24 passed'}"
        ],
    )

    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
    )

    check = get_merge_readiness_check(conn, check_id)
    assert check["status"] == "ready"
    assert check["checks"]["test_expectations"] == "passed"
    assert check["blocking_reasons"] == []


def test_deterministic_merge_readiness_blocks_missing_required_tests(conn, config):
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

    check = get_merge_readiness_check(conn, check_id)
    assert check["status"] == "blocked"
    assert check["policy_outcome"]["kind"] == "request_changes"
    assert check["policy_outcome"]["owner"] == "worker_team"
    assert check["checks"]["test_expectations"] == "blocked"
    assert check["blocking_reasons"] == ["missing required test evidence: pytest --version"]


def test_deterministic_merge_readiness_blocks_owned_path_violations(conn, config):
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

    check = get_merge_readiness_check(conn, check_id)
    assert check["status"] == "blocked"
    assert check["checks"]["ownership"] == "blocked"
    assert check["ownership_review"]["violations"] == ["outside/file.py"]


def test_deterministic_merge_readiness_marks_conflicts_for_reconciliation(conn, config):
    _, _, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)

    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
        conflict_paths=["pkg/module.py"],
    )

    check = get_merge_readiness_check(conn, check_id)
    assert check["status"] == "needs_reconciliation"
    assert check["policy_outcome"]["kind"] == "hard_block"
    assert check["policy_outcome"]["owner"] == "engineering_lead"
    assert check["checks"]["conflicts"] == "needs_reconciliation"
    assert check["conflict_review"] == {"status": "conflicts_detected", "conflict_paths": ["pkg/module.py"]}


def test_deterministic_merge_readiness_blocks_unresolved_tool_failures(conn, config):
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

    check = get_merge_readiness_check(conn, check_id)
    assert check["status"] == "blocked"
    assert check["checks"]["tool_failures"] == "blocked"
    assert check["tool_failure_review"]["unresolved_failures"] == [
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


def test_deterministic_merge_readiness_includes_policy_for_failed_tool_result(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    tool_request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            requesting_agent="worker",
            tool_name="read_file",
            arguments={"path": "pkg/missing.py"},
            working_directory=".",
            project_id=project_id,
            task_id=task_id,
        ),
        actor="worker",
    )
    timestamp = now()
    conn.execute(
        "UPDATE tool_requests SET status = ?, started_at = ?, completed_at = ? WHERE id = ?",
        ("succeeded", timestamp, timestamp, tool_request_id),
    )
    conn.execute(
        """
        INSERT INTO tool_results
            (tool_request_id, exit_code, stdout_ref, stderr_ref, result_summary,
             artifacts, error_class, duration_ms, token_usage)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (tool_request_id, 1, None, None, "file not found", "[]", "file_not_found", 0, None),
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

    check = get_merge_readiness_check(conn, check_id)
    assert check["status"] == "blocked"
    assert check["tool_failure_review"]["unresolved_failures"] == [
        {
            "tool_request_id": tool_request_id,
            "reason": "tool result file_not_found exit 1",
            "policy_outcome": {
                "kind": "retryable_block",
                "owner": "tool_executor",
                "retryable": True,
                "reason": "file not found",
            },
        }
    ]
