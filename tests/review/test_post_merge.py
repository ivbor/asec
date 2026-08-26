import json

import pytest

from asec.monitoring.artifacts import read_artifact
from asec.monitoring.audit import list_events
from asec.review.merge_readiness import create_deterministic_merge_readiness_check
from asec.review.models import PostMergeValidationCreate
from asec.review.post_merge import create_post_merge_validation, get_post_merge_validation
from asec.review.post_merge import list_post_merge_validations
from tests.review.test_merge_readiness import create_accepted_worker_run


def ready_merge_check(conn, config):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
    )
    return project_id, task_id, run_id, check_id


def test_post_merge_validation_records_passing_validation_package(conn, config):
    project_id, task_id, run_id, check_id = ready_merge_check(conn, config)

    validation_id = create_post_merge_validation(
        conn,
        config,
        PostMergeValidationCreate(
            merge_readiness_check_id=check_id,
            commit_ref="abc123",
            commands_run=["pytest tests/test_post_merge.py"],
            status="passed",
            failures=[],
            artifact_refs=["artifact:test-log"],
            follow_up_recommendation=None,
            metadata={"merge_target": "main"},
        ),
        actor="operator",
    )

    validation = get_post_merge_validation(conn, validation_id)
    assert validation["project_id"] == project_id
    assert validation["task_id"] == task_id
    assert validation["worker_run_id"] == run_id
    assert validation["merge_readiness_check_id"] == check_id
    assert validation["commit_ref"] == "abc123"
    assert validation["commands_run"] == ["pytest tests/test_post_merge.py"]
    assert validation["status"] == "passed"
    assert validation["policy_outcome"] == {
        "kind": "accept",
        "owner": "operator",
        "retryable": False,
        "reason": "post-merge validation status is passed",
    }
    assert validation["failures"] == []
    assert validation["artifact_refs"] == ["artifact:test-log"]
    assert validation["metadata"] == {"merge_target": "main"}
    assert list_post_merge_validations(conn, project_id=project_id)[0]["id"] == validation_id
    assert list_post_merge_validations(conn, task_id=task_id)[0]["id"] == validation_id
    assert list_post_merge_validations(conn, worker_run_id=run_id)[0]["id"] == validation_id
    assert list_post_merge_validations(conn, merge_readiness_check_id=check_id)[0]["id"] == validation_id
    assert list_post_merge_validations(conn, status="passed")[0]["id"] == validation_id
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (validation["report_ref"],)).fetchone()
    assert artifact["artifact_type"] == "post_merge_validation"
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["id"] == validation_id
    assert payload["status"] == "passed"
    event = next(event for event in list_events(conn) if event["event_type"] == "post_merge_validation.created")
    assert event["target_id"] == validation_id
    event_metadata = json.loads(event["metadata"])
    assert event_metadata["report_ref"] == validation["report_ref"]
    assert event_metadata["policy_outcome"]["kind"] == "accept"


def test_post_merge_validation_records_failed_validation_package(conn, config):
    _, _, _, check_id = ready_merge_check(conn, config)

    validation_id = create_post_merge_validation(
        conn,
        config,
        PostMergeValidationCreate(
            merge_readiness_check_id=check_id,
            commands_run=["pytest"],
            status="failed",
            failures=["tests failed after merge"],
            follow_up_recommendation="Create a post-merge regression follow-up.",
        ),
    )

    validation = get_post_merge_validation(conn, validation_id)
    assert validation["status"] == "failed"
    assert validation["policy_outcome"]["kind"] == "request_changes"
    assert validation["policy_outcome"]["owner"] == "worker_team"
    assert validation["failures"] == ["tests failed after merge"]
    assert validation["follow_up_recommendation"] == "Create a post-merge regression follow-up."


def test_post_merge_validation_requires_ready_merge_check(conn, config):
    _, _, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
        conflict_paths=["pkg/module.py"],
    )

    with pytest.raises(ValueError, match="requires ready merge-readiness check"):
        create_post_merge_validation(
            conn,
            config,
            PostMergeValidationCreate(
                merge_readiness_check_id=check_id,
                commands_run=["pytest"],
                status="passed",
            ),
        )


def test_post_merge_validation_rejects_invalid_status(conn, config):
    _, _, _, check_id = ready_merge_check(conn, config)

    with pytest.raises(ValueError, match="invalid post-merge validation status"):
        create_post_merge_validation(
            conn,
            config,
            PostMergeValidationCreate(
                merge_readiness_check_id=check_id,
                commands_run=["pytest"],
                status="unknown",
            ),
        )


def test_post_merge_validation_model_requires_evidence_for_status():
    with pytest.raises(ValueError, match="commands_run"):
        PostMergeValidationCreate(merge_readiness_check_id="check-1", status="passed").validate()
    with pytest.raises(ValueError, match="failures"):
        PostMergeValidationCreate(merge_readiness_check_id="check-1", status="failed").validate()
