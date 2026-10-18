import json

from asec.monitoring.artifacts import read_artifact, write_artifact
from asec.planning.models import SprintTaskCandidateCreate
from asec.planning.pm import list_interview_turns
from asec.planning.sprint_tasks import list_sprint_task_candidates
from asec.planning.sprint_tasks import create_sprint_task_candidate, promote_sprint_task_candidates
from asec.policies import product_mvp_scenarios, scenario_task
from asec.review.engineering_lead import ensure_worker_blocker_follow_up_relation
from asec.review.quality_benchmarks import regression_coverage_command_text
from asec.control.states import transition_task
from asec.control.tasks import get_task
from asec.worker.models import WorkerResultCreate, WorkerReviewCreate, WorkerRunCreate
from asec.worker.worker_subloops import (
    complete_worker_subloop,
    create_worker_subloop,
    get_worker_subloop,
    list_worker_attempts,
    record_worker_attempt,
    update_worker_attempt_review,
)
from asec.worker.workers import (
    create_follow_up_task_candidate_from_worker_blocker,
    create_worker_review,
    create_worker_run,
    get_worker_run,
    list_worker_reviews,
    submit_worker_result,
)
from tests.integration.test_main_tick import _approved_sprint_blocker_worker_run, _planned_task, run_main_tick


def test_main_tick_creates_engineering_lead_review_for_submitted_worker_result(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    scenario = product_mvp_scenarios()[0]
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(task_id=task_id, metadata=scenario_task(scenario)["metadata"]),
        actor="worker",
    )
    submit_worker_result(
        conn,
        config,
            WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            tests_run=[
                ".venv/bin/python -m pytest --cov=asec --cov-report=term-missing:skip-covered -q"
            ],
            test_status="passed",
            acceptance_criteria_coverage=["module is updated"],
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_review.create"].status == "done"
    assert actions["worker_review.create"].target_id == run_id
    policy_outcome = actions["worker_review.create"].metadata["policy_outcome"]
    assert policy_outcome["kind"] == "accept"
    assert policy_outcome["owner"] == "worker_team"
    assert policy_outcome["retryable"] is False
    assert policy_outcome["product_acceptance"]["status"] == "completed"
    run = get_worker_run(conn, run_id)
    assert run["status"] == "reviewed"
    reviews = list_worker_reviews(conn, worker_run_id=run_id)
    assert reviews[0]["verdict"] == "approve"
    assert reviews[0]["policy_outcome"] == actions["worker_review.create"].metadata["policy_outcome"]
    assert reviews[0]["tests_reviewed"] == [
        ".venv/bin/python -m pytest --cov=asec --cov-report=term-missing:skip-covered -q"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_requests_changes_for_product_false_success_worker_result(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    scenario = product_mvp_scenarios()[3]
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(task_id=task_id, metadata=scenario_task(scenario)["metadata"]),
        actor="worker",
    )
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=[],
            tests_run=["pytest tests/integration/test_main_tick.py"],
            test_status="passed",
            acceptance_criteria_coverage=["claimed feature completed"],
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_review.create"].status == "done"
    policy_outcome = actions["worker_review.create"].metadata["policy_outcome"]
    assert policy_outcome["product_acceptance"]["status"] == "false_success"
    reviews = list_worker_reviews(conn, worker_run_id=run_id)
    assert reviews[0]["verdict"] == "request_changes"
    assert reviews[0]["policy_outcome"]["product_acceptance"]["status"] == "false_success"
    assert any("without recorded code changes" in change for change in reviews[0]["required_changes"])


def test_main_tick_escalates_terminal_worker_subloop_once(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            tests_run=["pytest tests/integration/test_main_tick.py"],
            test_status="passed",
            acceptance_criteria_coverage=["module is already updated"],
        ),
        actor="worker",
    )
    create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="approve",
            findings=["ready for operator"],
            tests_reviewed=["pytest tests/integration/test_main_tick.py"],
        ),
    )
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    attempt_id = record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=run_id,
        status="submitted",
    )
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=attempt_id,
        status="succeeded",
        review_id=list_worker_reviews(conn, worker_run_id=run_id)[0]["review_id"],
    )
    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="succeeded")

    result = run_main_tick(conn, config, project_id=project_id)

    actions = [action for action in result.actions if action.action_type == "worker_subloop.escalate"]
    assert len(actions) == 1
    assert actions[0].status == "done"
    assert actions[0].metadata["worker_run_id"] == run_id
    assert actions[0].metadata["recommended_operator_decision"] == "accept"
    assert get_worker_subloop(conn, subloop_id)["metadata"]["escalation"]["worker_run_id"] == run_id

    repeated = run_main_tick(conn, config, project_id=project_id)

    assert [action for action in repeated.actions if action.action_type == "worker_subloop.escalate"] == []


def test_main_tick_finalizes_exhausted_running_worker_subloop(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=3)
    review_ids: list[str] = []
    for _ in range(3):
        run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
        submit_worker_result(
            conn,
            config,
            WorkerResultCreate(
                worker_run_id=run_id,
                changed_files=["pkg/module.py"],
                tests_run=[],
                test_status="not_run",
                acceptance_criteria_coverage=["module changed"],
            ),
            actor="worker",
        )
        review_ids.append(
            create_worker_review(
                conn,
                config,
                WorkerReviewCreate(
                    worker_run_id=run_id,
                    verdict="request_changes",
                    findings=["missing regression evidence"],
                    required_changes=["run regression coverage"],
                ),
            )
        )
        attempt_id = record_worker_attempt(
            conn,
            config,
            worker_subloop_id=subloop_id,
            worker_run_id=run_id,
            status="submitted",
        )
        update_worker_attempt_review(
            conn,
            config,
            attempt_id=attempt_id,
            status="retry_requested",
            review_id=review_ids[-1],
            critique="run regression coverage",
        )
        if get_task(conn, task_id)["status"] == "needs_review":
            transition_task(conn, config, task_id=task_id, new_status="changes_requested")
        if get_task(conn, task_id)["status"] == "changes_requested":
            transition_task(conn, config, task_id=task_id, new_status="ready")
    assert get_worker_subloop(conn, subloop_id)["status"] == "running"

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_subloop.finalize_exhausted"].target_id == subloop_id
    assert actions["worker_subloop.escalate"].target_id == subloop_id
    assert get_worker_subloop(conn, subloop_id)["status"] == "failed"
    assert len(list_worker_attempts(conn, subloop_id)) == 3


def test_main_tick_requests_changes_for_code_without_regression_coverage(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            tests_run=["pytest tests/integration/test_main_tick.py"],
            test_status="passed",
            acceptance_criteria_coverage=["module is updated"],
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_review.create"].status == "done"
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "request_changes"
    assert review["required_changes"] == [
        "Run repo regression coverage benchmark for changed code: "
        ".venv/bin/python -m pytest --cov=asec --cov-report=term-missing:skip-covered -q "
        "with coverage at or above 88%"
    ]


def test_main_tick_approves_verified_no_change_worker_result(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            tests_run=["pytest tests/integration/test_main_tick.py"],
            test_status="passed",
            acceptance_criteria_coverage=["module is already updated"],
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_review.create"].status == "done"
    reviews = list_worker_reviews(conn, worker_run_id=run_id)
    assert reviews[0]["verdict"] == "approve"


def test_main_tick_creates_follow_up_candidate_for_structured_worker_blocker(conn, config):
    project_id, task_id, run_id, plan_id = _approved_sprint_blocker_worker_run(conn, config)

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_blocker.follow_up_candidate.create"].status == "done"
    assert actions["worker_blocker.follow_up_candidate.create"].metadata["action_label"] == "follow_up_candidate_required"
    assert actions["worker_blocker.follow_up_candidate.create"].target_id == run_id
    assert actions["worker_review.triage"].status == "done"
    assert actions["worker_review.triage"].metadata["action_label"] == "follow_up_candidate_required"
    assert actions["worker_review.triage"].target_id == run_id
    draft_candidates = [
        candidate for candidate in list_sprint_task_candidates(conn, sprint_plan_id=plan_id) if candidate["status"] == "draft"
    ]
    assert len(draft_candidates) == 1
    assert draft_candidates[0]["title"] == "Add missing owned path for worker repair"
    run = get_worker_run(conn, run_id)
    assert run["status"] == "reviewed"
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "block"
    assert review["required_changes"] == [
        "Promote or revise the scoped follow-up task before retrying this worker result"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_routes_unclear_requirements_blocker_to_pm_clarification(conn, config):
    project_id, task_id, run_id, plan_id = _approved_sprint_blocker_worker_run(conn, config)
    conn.execute("DELETE FROM worker_blocker_follow_up_task_candidates WHERE worker_run_id = ?", (run_id,))
    conn.execute("DELETE FROM sprint_task_candidates WHERE sprint_plan_id = ?", (plan_id,))
    worker_run = get_worker_run(conn, run_id)
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (worker_run["result_ref"],)).fetchone()
    result_payload = json.loads(read_artifact(config, artifact["content_ref"]))
    result_payload["blocker_report"] = {
        "blocker_type": "unclear_requirements",
        "blocked_on": "Whether the parser must preserve spreadsheet formulas or only final values.",
        "evidence": ["task acceptance criteria says parse spreadsheets but does not define formula behavior"],
        "why_worker_cannot_continue": "The implementation and regression tests differ depending on this product decision.",
        "recommended_repair": "Ask PM/client to clarify formula preservation requirements.",
    }
    updated_ref = write_artifact(
        conn,
        config,
        "worker_result",
        result_payload,
        created_by="worker",
        project_id=project_id,
        task_id=task_id,
    )
    conn.execute("UPDATE worker_runs SET result_ref = ? WHERE id = ?", (updated_ref, run_id))

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["pm_interview.clarification.create"].status == "done"
    assert actions["pm_interview.clarification.create"].target_id == run_id
    assert actions["worker_review.triage"].status == "done"
    assert "worker_blocker.follow_up_candidate.create" not in actions
    turns = list_interview_turns(conn, project_id)
    assert len(turns) == 1
    assert turns[0]["source"] == f"engineering_lead:{run_id}"
    assert "formula preservation" in turns[0]["question"]
    assert list_sprint_task_candidates(conn, sprint_plan_id=plan_id) == []
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "block"
    assert review["required_changes"] == [
        "Wait for the PM clarification answer, update requirements if needed, then retry with clarified scope"
    ]


def test_main_tick_blocks_worker_retry_when_follow_up_already_exists(conn, config):
    project_id, task_id, run_id, plan_id = _approved_sprint_blocker_worker_run(conn, config)
    create_follow_up_task_candidate_from_worker_blocker(
        conn,
        config,
        worker_run_id=run_id,
        sprint_plan_id=plan_id,
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions[run_id].status == "done"
    assert get_worker_run(conn, run_id)["status"] == "reviewed"
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "block"
    assert review["required_changes"] == [
        "Complete the linked blocker follow-up before retrying this worker result"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_links_manual_superseding_candidate_as_worker_blocker(conn, config):
    project_id, task_id, run_id, plan_id = _approved_sprint_blocker_worker_run(conn, config)
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            title="Add line-range read support for worker tool context",
            goal="Allow workers to read focused source slices without overloading context.",
            owner_role="platform",
            owned_paths=["asec/tools/executor.py", "asec/tools/schemas.py", "tests/test_tool_executor.py"],
            acceptance_criteria=["read_file supports bounded line ranges"],
            test_expectations=["pytest tests/test_tool_executor.py"],
            dependencies=[f"source_worker_run:{run_id}"],
            risk_notes=["manual promotion from worker blocker"],
        ),
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions[run_id].status == "done"
    link = conn.execute(
        """
        SELECT *
        FROM worker_blocker_follow_up_task_candidates
        WHERE worker_run_id = ? AND sprint_task_candidate_id = ?
        """,
        (run_id, candidate_id),
    ).fetchone()
    assert link["blocker_key"] == "relevancy_superseding_follow_up"


def test_main_tick_does_not_recheck_completed_blocker_as_top_level_retry_edge(conn, config):
    project_id, task_id, run_id, plan_id = _approved_sprint_blocker_worker_run(conn, config)
    create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="block",
            findings=["worker is blocked by missing tool context"],
            required_changes=["complete linked blocker follow-up"],
        ),
    )
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            title="Add line-range read support for worker tool context",
            goal="Allow workers to read focused source slices without overloading context.",
            owner_role="platform",
            owned_paths=["asec/tools/executor.py", "tests/test_tool_executor.py"],
            acceptance_criteria=["read_file supports bounded line ranges"],
            test_expectations=["pytest tests/test_tool_executor.py"],
            dependencies=[f"source_worker_run:{run_id}"],
        ),
    )
    follow_up_task_id = promote_sprint_task_candidates(conn, config, plan_id)[-1]
    conn.execute("UPDATE tasks SET status = 'merged' WHERE id = ?", (follow_up_task_id,))
    ensure_worker_blocker_follow_up_relation(
        conn,
        config,
        worker_run_id=run_id,
        sprint_task_candidate_id=candidate_id,
    )

    result = run_main_tick(conn, config, project_id=project_id)

    assert [action for action in result.actions if action.action_type == "worker_blocker.recheck"] == []
    assert [action for action in result.actions if action.action_type == "worker_blocker.retry.ready"] == []
    assert get_worker_run(conn, run_id)["status"] == "reviewed"
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_creates_triage_review_for_transport_failure(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    transport_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=transport_run_id,
            test_status="failed",
            failures=["worker model exited with code 1"],
            failure_records=[
                {
                    "error_class": "model_transport_failure",
                    "source": "model_client",
                    "retryable": False,
                }
            ],
            notes="Codex CLI failed before returning usable output.",
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions.get(transport_run_id) is not None
    assert actions[transport_run_id].status == "done"
    assert actions[transport_run_id].metadata["policy_outcome"] == {
        "kind": "failed",
        "owner": "worker_team",
        "retryable": False,
        "reason": "model transport/init failure produced no implementation or blocker evidence",
    }
    assert get_worker_run(conn, transport_run_id)["status"] == "reviewed"
    transport_review = list_worker_reviews(conn, worker_run_id=transport_run_id)[0]
    assert transport_review["verdict"] == "block"
    assert transport_review["required_changes"] == [
        "Retry the task after resolving the worker transport or initialization failure"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_creates_triage_review_for_pre_structured_ownership_blocker(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    ownership_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=ownership_run_id,
            test_status="blocked",
            failures=["Blocked by ownership constraint before structured blockers existed"],
            failure_records=[
                {
                    "error_class": "ownership_violation",
                    "source": "tool_execution",
                    "retryable": True,
                    "operator_action": "request_structured_blocker_or_follow_up",
                }
            ],
            notes="Needs owned path expansion.",
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions[ownership_run_id].status == "done"
    assert get_worker_run(conn, ownership_run_id)["status"] == "reviewed"
    ownership_review = list_worker_reviews(conn, worker_run_id=ownership_run_id)[0]
    assert ownership_review["verdict"] == "request_changes"
    assert ownership_review["required_changes"] == [
        "Submit a structured blocker report or create a scoped follow-up task before retrying"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_creates_request_changes_review_for_tool_contract_error(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=[
                "tool_contract_error: tool request 1 invalid or failed: "
                "ValueError: test_command.command must be a non-empty list"
            ],
            failure_records=[
                {
                    "error_class": "tool_contract_error",
                    "source": "tool_execution",
                    "retryable": True,
                    "operator_action": "request_tool_contract_correction",
                }
            ],
            notes="Worker returned an invalid tool schema.",
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions[run_id].status == "done"
    assert actions[run_id].metadata["action_label"] == "tool_contract_correction_required"
    assert actions[run_id].metadata["policy_outcome"] == {
        "kind": "request_changes",
        "owner": "worker_team",
        "retryable": True,
        "reason": "worker used invalid supervised tool request schemas",
    }
    assert get_worker_run(conn, run_id)["status"] == "reviewed"
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "request_changes"
    assert review["required_changes"] == [
        "Retry with valid supervised tool schemas: edit_file requires path, old, and new; "
        "test_command requires command as a non-empty argv list"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_blocks_tool_policy_failure_for_engineering_lead_remediation(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=[
                "tool_policy_blocker: tool request abc denied by tool policy: "
                "test_command is not in the configured allowlist"
            ],
            failure_records=[
                {
                    "error_class": "permission_denied",
                    "source": "tool_execution",
                    "retryable": True,
                    "operator_action": "request_tool_policy_remediation",
                }
            ],
            notes="Worker reached validation but the command is not allowed.",
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions[run_id].status == "done"
    assert actions[run_id].metadata["policy_outcome"] == {
        "kind": "needs_capability",
        "owner": "engineering_lead",
        "retryable": True,
        "reason": "worker is blocked by supervised tool policy or allowlist configuration",
    }
    assert get_worker_run(conn, run_id)["status"] == "reviewed"
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "block"
    assert review["required_changes"] == [
        "Engineering lead must either add the required command to the tool allowlist "
        "or replan the task to use an already allowed validation command"
    ]
    assert "tool-policy configuration" in review["architecture_alignment"]
