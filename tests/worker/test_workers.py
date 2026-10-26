import json

import pytest

from asec.control.approvals import list_approvals
from asec.monitoring.artifacts import read_artifact
from asec.monitoring.audit import list_events
from asec.review.code_audits import list_code_audit_triggers
from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.tools.models import ToolRequestCreate
from asec.worker.models import WorkerDecisionCreate, WorkerResultCreate, WorkerReviewCreate, WorkerRunCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task, get_task
from asec.tools.executor import create_tool_request
from asec.worker.workers import decide_worker_run, create_worker_review
from asec.worker.workers import create_worker_run, get_worker_run, list_worker_reviews, list_worker_runs
from asec.worker.workers import submit_worker_result


def create_ready_task_with_context(conn, config):
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Worker Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update worker module",
            goal="Change worker module behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["worker module is updated"],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    context = assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    return project_id, task_id, context


def test_worker_run_can_be_created_for_ready_task_with_context(conn, config):
    project_id, task_id, context = create_ready_task_with_context(conn, config)

    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(
            task_id=task_id,
            plan={
                "summary": "Inspect ranked context and update the module.",
                "paths": ["pkg/module.py"],
            },
            started_by="worker",
            metadata={"mode": "manual"},
        ),
        actor="worker",
    )

    run = get_worker_run(conn, run_id)
    assert run["task_id"] == task_id
    assert run["project_id"] == project_id
    assert run["context_bundle_id"] == context["context_bundle_id"]
    assert run["status"] == "created"
    assert run["attempt_number"] == 1
    assert run["tool_request_ids"] == []
    assert run["model_invocation_ids"] == []
    assert run["started_by"] == "worker"
    assert run["metadata"] == {"mode": "manual"}
    assert get_task(conn, task_id)["status"] == "running"
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (run["plan_ref"],)).fetchone()
    assert artifact["artifact_type"] == "worker_plan"
    assert json.loads(read_artifact(config, artifact["content_ref"]))["paths"] == ["pkg/module.py"]
    event = next(event for event in list_events(conn) if event["event_type"] == "worker_run.created")
    assert event["target_id"] == run_id
    assert json.loads(event["metadata"])["context_bundle_id"] == context["context_bundle_id"]


def test_worker_run_attempt_number_increments_per_task(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)

    first_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    second_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))

    assert get_worker_run(conn, first_id)["attempt_number"] == 1
    assert get_worker_run(conn, second_id)["attempt_number"] == 2
    assert get_task(conn, task_id)["status"] == "running"
    assert [run["id"] for run in list_worker_runs(conn, task_id=task_id)] == [first_id, second_id]
    assert [run["id"] for run in list_worker_runs(conn, status="created")] == [first_id, second_id]


def test_worker_result_submission_stores_reviewable_result_package(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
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

    result_ref = submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            diff="--- pkg/module.py\n+++ pkg/module.py\n@@\n-old\n+new\n",
            tool_request_ids=[tool_request_id],
            tests_run=["pytest tests/test_workers.py"],
            test_status="passed",
            failures=[],
            acceptance_criteria_coverage=["worker module is updated"],
            notes="Updated worker module behavior.",
        ),
        actor="worker",
    )

    run = get_worker_run(conn, run_id)
    assert run["status"] == "submitted_for_review"
    assert get_task(conn, task_id)["status"] == "needs_review"
    assert run["result_ref"] == result_ref
    assert run["tool_request_ids"] == [tool_request_id]
    assert run["submitted_at"] is not None
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result_ref,)).fetchone()
    assert artifact["artifact_type"] == "worker_result"
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["worker_run_id"] == run_id
    assert payload["task_id"] == task_id
    assert payload["project_id"] == project_id
    assert payload["changed_files"] == ["pkg/module.py"]
    assert payload["diff_ref"]
    diff_artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (payload["diff_ref"],)).fetchone()
    assert diff_artifact["artifact_type"] == "diff"
    assert read_artifact(config, diff_artifact["content_ref"]).startswith("--- pkg/module.py")
    assert payload["tool_request_ids"] == [tool_request_id]
    assert payload["test_status"] == "passed"
    event = next(event for event in list_events(conn) if event["event_type"] == "worker_result.submitted")
    assert event["target_id"] == run_id
    assert json.loads(event["metadata"])["result_ref"] == result_ref


def test_failed_worker_team_result_submission_does_not_mark_parent_needs_review(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(
            task_id=task_id,
            metadata={"worker_team_id": "team-1", "worker_team_task_id": "slice-1"},
        ),
    )

    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=[],
            tests_run=["python -m pytest specs"],
            test_status="failed",
            failures=["result_contract_error: claimed change without recorded changed files"],
            failure_records=[
                {
                    "error_class": "result_contract_error",
                    "source": "result_control",
                    "retryable": True,
                    "operator_action": "request_changes",
                    "summary": "claimed change without recorded changed files",
                }
            ],
            acceptance_criteria_coverage=["worker module is updated"],
            notes="The result is not reviewable.",
        ),
        actor="worker",
    )

    assert get_task(conn, task_id)["status"] == "running"


def test_worker_result_submission_stores_blocker_report(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    blocker_report = {
        "blocker_type": "missing_owned_path",
        "blocked_on": "asec/new_module.py is outside task ownership",
        "evidence": ["write request would touch a non-owned path"],
        "why_worker_cannot_continue": "The current task owns only pkg.",
        "recommended_repair": "Create a follow-up task with the missing owned path.",
        "suggested_task_candidate": {
            "title": "Add missing owned path for worker repair",
            "goal": "Allow the repair module to be created safely.",
            "owner_role": "platform",
            "owned_paths": ["asec/new_module.py"],
            "acceptance_criteria": ["repair module path is represented in task scope"],
            "test_expectations": ["pytest tests/test_workers.py"],
            "dependencies": [f"source_task:{task_id}"],
            "required_capabilities": ["filesystem_write"],
            "risk_notes": ["scope expansion requires review"],
        },
    }

    result_ref = submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=["missing owned path"],
            blocker_report=blocker_report,
        ),
    )

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["blocker_report"] == blocker_report
    event = next(event for event in list_events(conn) if event["event_type"] == "worker_result.submitted")
    assert json.loads(event["metadata"])["has_blocker_report"] is True


def test_worker_result_submission_rejects_duplicate_results(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(conn, config, WorkerResultCreate(worker_run_id=run_id))

    with pytest.raises(ValueError, match="already been submitted"):
        submit_worker_result(conn, config, WorkerResultCreate(worker_run_id=run_id))


def test_worker_result_submission_rejects_tool_requests_for_other_tasks(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    other_task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Other task",
            goal="Do other work",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["other task works"],
        ),
    )
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    tool_request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            requesting_agent="worker",
            tool_name="read_file",
            arguments={"path": "pkg/module.py"},
            working_directory=".",
            project_id=project_id,
            task_id=other_task_id,
        ),
        actor="worker",
    )

    with pytest.raises(ValueError, match="do not belong"):
        submit_worker_result(
            conn,
            config,
            WorkerResultCreate(worker_run_id=run_id, tool_request_ids=[tool_request_id]),
        )


def test_worker_review_links_engineering_lead_review_to_submitted_worker_run(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            tests_run=["pytest tests/test_workers.py"],
            test_status="passed",
            acceptance_criteria_coverage=["worker module is updated"],
        ),
    )

    review_id = create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="approve",
            findings=["Implementation evidence is complete"],
            required_changes=[],
            tests_reviewed=["pytest tests/test_workers.py"],
            architecture_alignment="Aligned with task scope",
        ),
        actor="lead",
    )

    run = get_worker_run(conn, run_id)
    assert run["status"] == "reviewed"
    reviews = list_worker_reviews(conn, worker_run_id=run_id)
    assert reviews == [
        {
            "id": reviews[0]["id"],
            "worker_run_id": run_id,
            "review_id": review_id,
            "task_id": task_id,
            "reviewer_role": "engineering_lead",
            "verdict": "approve",
            "policy_outcome": {
                "kind": "accept",
                "owner": "worker_team",
                "retryable": False,
                "reason": "worker review verdict",
            },
            "findings": ["Implementation evidence is complete"],
            "required_changes": [],
            "tests_reviewed": ["pytest tests/test_workers.py"],
            "architecture_alignment": "Aligned with task scope",
            "created_at": reviews[0]["created_at"],
        }
    ]
    assert list_worker_reviews(conn, task_id=task_id)[0]["review_id"] == review_id
    event = next(event for event in list_events(conn) if event["event_type"] == "worker_review.created")
    assert event["target_id"] == run_id
    metadata = json.loads(event["metadata"])
    assert metadata["review_id"] == review_id
    assert metadata["policy_outcome"]["kind"] == "accept"


def test_worker_review_requires_submitted_result(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))

    with pytest.raises(ValueError, match="submitted_for_review"):
        create_worker_review(
            conn,
            config,
            WorkerReviewCreate(worker_run_id=run_id, verdict="approve"),
        )


def test_worker_review_rejects_duplicate_reviews(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(conn, config, WorkerResultCreate(worker_run_id=run_id))
    create_worker_review(conn, config, WorkerReviewCreate(worker_run_id=run_id, verdict="request_changes"))

    with pytest.raises(ValueError, match="submitted_for_review"):
        create_worker_review(conn, config, WorkerReviewCreate(worker_run_id=run_id, verdict="approve"))


def reviewed_worker_run(conn, config, *, verdict="approve"):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            tests_run=["pytest tests/test_workers.py"],
            test_status="passed",
        ),
    )
    review_id = create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict=verdict,
            findings=["reviewed"],
            tests_reviewed=["pytest tests/test_workers.py"],
        ),
    )
    return task_id, run_id, review_id


def test_operator_can_accept_reviewed_worker_run_with_approve_review(conn, config):
    task_id, run_id, review_id = reviewed_worker_run(conn, config, verdict="approve")

    approval_id = decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(
            worker_run_id=run_id,
            decision="accept",
            actor="operator",
            reason="review evidence is sufficient",
        ),
    )

    run = get_worker_run(conn, run_id)
    assert run["status"] == "accepted"
    assert get_task(conn, task_id)["status"] == "merged"
    assert run["completed_at"] is not None
    approvals = list_approvals(conn, target_type="worker_run", target_id=run_id)
    assert [approval["id"] for approval in approvals] == [approval_id]
    assert approvals[0]["decision"] == "approved"
    assert approvals[0]["task_id"] == task_id
    metadata = json.loads(approvals[0]["metadata"])
    assert metadata["worker_decision"] == "accept"
    assert metadata["review_id"] == review_id
    assert metadata["review_verdict"] == "approve"
    assert metadata["review_policy_outcome"]["kind"] == "accept"
    event = next(event for event in list_events(conn) if event["event_type"] == "worker_run.decided")
    assert event["target_id"] == run_id
    assert json.loads(event["metadata"])["approval_id"] == approval_id


def test_operator_accepting_worker_team_internal_run_keeps_parent_running_for_team_rollup(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(
            task_id=task_id,
            metadata={
                "worker_team_id": "team-1",
                "worker_team_task_id": "team-task-1",
            },
        ),
    )
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=[],
            tests_run=[],
            test_status="not_run",
            acceptance_criteria_coverage=["read-only audit slice accepted by team lead"],
        ),
    )
    create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="approve",
            findings=["read-only internal slice reviewed"],
            tests_reviewed=["no tests run because no code changed"],
        ),
    )

    approval_id = decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(
            worker_run_id=run_id,
            decision="accept",
            actor="operator",
            reason="accepted internal team slice",
        ),
    )

    assert get_worker_run(conn, run_id)["status"] == "accepted"
    assert get_task(conn, task_id)["status"] == "running"
    assert list_code_audit_triggers(conn, project_id=get_worker_run(conn, run_id)["project_id"]) == []
    approval = list_approvals(conn, target_type="worker_run", target_id=run_id)[0]
    assert approval["id"] == approval_id
    assert approval["decision"] == "approved"


def test_operator_can_request_changes_after_worker_review(conn, config):
    _, run_id, review_id = reviewed_worker_run(conn, config, verdict="request_changes")

    approval_id = decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(
            worker_run_id=run_id,
            decision="request_changes",
            actor="operator",
            reason="review requested changes",
        ),
    )

    run = get_worker_run(conn, run_id)
    assert run["status"] == "changes_requested"
    assert get_task(conn, run["task_id"])["status"] == "changes_requested"
    approval = list_approvals(conn, target_type="worker_run", target_id=run_id)[0]
    assert approval["id"] == approval_id
    assert approval["decision"] == "rejected"
    metadata = json.loads(approval["metadata"])
    assert metadata["worker_decision"] == "request_changes"
    assert metadata["review_id"] == review_id
    assert metadata["review_policy_outcome"]["kind"] == "request_changes"


def test_operator_acceptance_requires_approve_review(conn, config):
    _, run_id, _ = reviewed_worker_run(conn, config, verdict="request_changes")

    with pytest.raises(ValueError, match="accept worker review policy outcome"):
        decide_worker_run(
            conn,
            config,
            WorkerDecisionCreate(
                worker_run_id=run_id,
                decision="accept",
                actor="operator",
                reason="operator override is not supported in this pass",
            ),
        )


def test_operator_can_reject_reviewed_worker_run_and_mark_task_failed(conn, config):
    task_id, run_id, _ = reviewed_worker_run(conn, config, verdict="block")

    decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(
            worker_run_id=run_id,
            decision="reject",
            actor="operator",
            reason="review found a blocking implementation issue",
        ),
    )

    assert get_worker_run(conn, run_id)["status"] == "rejected"
    assert get_task(conn, task_id)["status"] == "failed"


def test_operator_decision_requires_reviewed_worker_run(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))

    with pytest.raises(ValueError, match="status reviewed"):
        decide_worker_run(
            conn,
            config,
            WorkerDecisionCreate(
                worker_run_id=run_id,
                decision="reject",
                actor="operator",
                reason="not reviewed yet",
            ),
        )


def test_worker_run_requires_ready_or_running_task_with_context(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Blocked Worker", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Task",
            goal="Do it",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["works"],
        ),
    )

    with pytest.raises(ValueError, match="task-scoped tool execution requires task status ready or running"):
        create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))

    conn.execute("UPDATE tasks SET status = 'ready' WHERE id = ?", (task_id,))
    with pytest.raises(ValueError, match="assembled code intelligence context bundle"):
        create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))


def test_worker_run_schema_exists_after_init(conn):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(worker_runs)").fetchall()}
    assert {
        "id",
        "task_id",
        "project_id",
        "context_bundle_id",
        "status",
        "attempt_number",
        "plan_ref",
        "result_ref",
        "tool_request_ids",
        "model_invocation_ids",
        "started_by",
        "started_at",
        "metadata",
    } <= columns


def test_worker_reviews_schema_exists_after_init(conn):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(worker_reviews)").fetchall()}
    assert {"id", "worker_run_id", "review_id", "created_at"} <= columns


def test_worker_review_follow_up_task_candidate_schema_exists_after_init(conn):
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(worker_review_follow_up_task_candidates)").fetchall()
    }
    assert {
        "id",
        "worker_review_id",
        "sprint_task_candidate_id",
        "required_change_index",
        "created_at",
    } <= columns


def test_worker_blocker_follow_up_task_candidate_schema_exists_after_init(conn):
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(worker_blocker_follow_up_task_candidates)").fetchall()
    }
    assert {
        "id",
        "worker_run_id",
        "sprint_task_candidate_id",
        "blocker_key",
        "created_at",
    } <= columns
