import json

from asec.review.engineering_lead import build_related_work_packet, triage_worker_result
from asec.review.related_work import build_worker_run_summary
from asec.planning.models import SprintTaskCandidateCreate
from asec.control.models import TaskCreate
from asec.worker.models import WorkerResultCreate, WorkerRunCreate
from asec.planning.sprint_tasks import create_sprint_task_candidate
from asec.control.states import transition_task
from asec.control.tasks import create_task
from asec.code_intelligence import assemble_task_context
from asec.tools.allowlist import ensure_test_command_allowlist_request, reject_test_command_allowlist_request
from asec.worker.workers import create_follow_up_task_candidate_from_worker_blocker
from asec.worker.workers import create_worker_run, submit_worker_result
from asec.monitoring.artifacts import read_artifact
from tests.review.test_reconciliation import sprint_plan_for_project
from tests.worker.test_workers import create_ready_task_with_context


def blocker_report(task_id: str) -> dict:
    return {
        "blocker_type": "missing_owned_path",
        "blocked_on": "asec/worker_blockers.py",
        "evidence": ["task owned_paths omit the required new module"],
        "why_worker_cannot_continue": "The worker cannot create the focused module inside the task boundary.",
        "recommended_repair": "Add the focused module path to owned_paths.",
        "suggested_task_candidate": {
            "title": "Extract worker blocker follow-up conversion into focused module",
            "goal": "Move worker blocker conversion into a focused module.",
            "owner_role": "platform",
            "owned_paths": ["asec/workers.py", "asec/worker_blockers.py", "tests/test_workers.py"],
            "acceptance_criteria": ["blocker conversion lives in the focused module"],
            "test_expectations": ["pytest tests/test_workers.py"],
            "dependencies": [f"source_task:{task_id}"],
            "required_capabilities": ["filesystem_write", "pytest"],
            "risk_notes": ["preserve existing behavior"],
        },
    }


def test_related_work_packet_keeps_related_items_and_summarizes_unrelated(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            blocker_report=blocker_report(task_id),
        ),
    )
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)
    related_candidate_id = create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=sprint_plan_id,
            project_id=project_id,
            title="Extract worker blocker follow-up conversion into focused module",
            goal="Move worker blocker conversion into a focused module.",
            owner_role="platform",
            owned_paths=["asec/workers.py", "asec/worker_blockers.py", "tests/test_workers.py"],
            acceptance_criteria=["blocker conversion lives in the focused module"],
            test_expectations=["pytest tests/test_workers.py"],
            dependencies=[f"source_task:{task_id}"],
            required_capabilities=["filesystem_write", "pytest"],
            risk_notes=[f"source:worker_run:{run_id}", "blocker_type:missing_owned_path"],
        ),
    )
    unrelated_candidate_id = create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=sprint_plan_id,
            project_id=project_id,
            title="Update unrelated documentation",
            goal="Edit docs unrelated to worker blockers.",
            owner_role="docs",
            owned_paths=["docs/unrelated.md"],
            acceptance_criteria=["docs are updated"],
            test_expectations=["manual review"],
        ),
    )

    packet = build_related_work_packet(conn, config, worker_run_id=run_id)

    assert packet["subject"]["id"] == run_id
    assert packet["context_policy"]["bounded"] is True
    related = {item["id"]: item for item in packet["related_items"]}
    assert related[related_candidate_id]["relationship"] == "superseding"
    assert "explicitly references" in related[related_candidate_id]["reason"]
    assert packet["unrelated_summary"]["count"] == 1
    assert packet["unrelated_summary"]["sample"] == [
        {
            "kind": "sprint_task_candidate",
            "id": unrelated_candidate_id,
            "title": "Update unrelated documentation",
            "reason": "no lineage, blocker, title, or owned-path overlap",
        }
    ]


def test_related_work_packet_tolerates_missing_historical_result_artifact(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    historical_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    result_ref = submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=historical_run_id,
            test_status="passed",
            acceptance_criteria_coverage=["historical result exists"],
        ),
    )
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (result_ref,)).fetchone()
    artifact_path = config.root / artifact["content_ref"]
    assert read_artifact(config, artifact["content_ref"])
    artifact_path.unlink()
    current_task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update worker module follow-up",
            goal="Continue related worker module changes",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["worker module follow-up is updated"],
        ),
    )
    assemble_task_context(conn, config, current_task_id)
    transition_task(conn, config, task_id=current_task_id, new_status="ready")
    current_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=current_task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=current_run_id,
            test_status="blocked",
            blocker_report=blocker_report(current_task_id),
        ),
    )

    packet = build_related_work_packet(conn, config, worker_run_id=current_run_id)

    historical = [item for item in packet["related_items"] if item["id"] == historical_run_id][0]
    summary = build_worker_run_summary(conn, config, historical_run_id)
    assert summary["result"]["artifact_availability"] == {
        "available": False,
        "result_ref": result_ref,
        "reason": "missing_file",
        "content_ref": artifact["content_ref"],
    }
    assert "historical worker result unavailable" in summary["result"]["failures"][0]
    assert historical["relationship"] == "related"
    triage = triage_worker_result(conn, config, worker_run_id=historical_run_id)
    assert triage["recommended_action"] == "reject_attempt"
    assert triage["recommended_operator_decision"] == "reject"
    assert triage["reason"] == "historical worker result artifact is missing and cannot be reviewed"


def test_blocker_triage_recommends_follow_up_and_recognizes_existing_candidate(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            blocker_report=blocker_report(task_id),
        ),
    )

    triage = triage_worker_result(conn, config, worker_run_id=run_id, sprint_plan_id=sprint_plan_id)
    assert triage["recommended_action"] == "create_follow_up_candidate"
    assert triage["recommended_operator_decision"] == "request_changes"

    candidate_id = create_follow_up_task_candidate_from_worker_blocker(
        conn,
        config,
        worker_run_id=run_id,
        sprint_plan_id=sprint_plan_id,
    )
    repeated = triage_worker_result(conn, config, worker_run_id=run_id, sprint_plan_id=sprint_plan_id)
    assert repeated["recommended_action"] == "blocked_by_existing_follow_up"
    assert repeated["related_work_packet"]["related_items"][0]["id"] == candidate_id


def test_blocker_triage_routes_unclear_requirements_to_pm_clarification(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            blocker_report={
                "blocker_type": "unclear_requirements",
                "blocked_on": "Whether CSV import should preserve formulas or only values.",
                "evidence": ["acceptance criteria says parse spreadsheets but not formula behavior"],
                "why_worker_cannot_continue": "Both choices change implementation and tests.",
                "recommended_repair": "Ask PM/client to clarify formula handling.",
            },
        ),
    )

    triage = triage_worker_result(conn, config, worker_run_id=run_id, sprint_plan_id="plan-id")

    assert triage["recommended_action"] == "request_pm_clarification"
    assert triage["recommended_operator_decision"] == "request_changes"


def test_blocker_triage_blocks_retry_when_relevancy_finds_manually_promoted_follow_up(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            blocker_report=blocker_report(task_id),
        ),
    )
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=sprint_plan_id,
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

    triage = triage_worker_result(conn, config, worker_run_id=run_id, sprint_plan_id=sprint_plan_id)

    assert triage["recommended_action"] == "blocked_by_existing_follow_up"
    assert triage["recommended_operator_decision"] == "request_changes"
    superseding = [
        item
        for item in triage["related_work_packet"]["related_items"]
        if item["id"] == candidate_id
    ][0]
    assert superseding["relationship"] == "superseding"


def test_blocker_triage_rechecks_blocker_after_linked_follow_up_is_merged(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            blocker_report=blocker_report(task_id),
        ),
    )
    candidate_id = create_follow_up_task_candidate_from_worker_blocker(
        conn,
        config,
        worker_run_id=run_id,
        sprint_plan_id=sprint_plan_id,
    )
    conn.execute(
        """
        INSERT INTO tasks
            (id, project_id, sprint_id, title, goal, owner_role, status, dependencies, owned_paths,
             allowed_tools, required_capabilities, acceptance_criteria, test_expectations,
             max_attempts, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, 'merged', '[]', '[]', '[]', '[]', '[]', '[]', 3, 'now', 'now')
        """,
        ("follow-up-task", project_id, sprint_plan_id, "Follow-up", "Resolve blocker", "platform"),
    )
    conn.execute(
        "UPDATE sprint_task_candidates SET status = 'promoted', promoted_task_id = ? WHERE id = ?",
        ("follow-up-task", candidate_id),
    )

    triage = triage_worker_result(conn, config, worker_run_id=run_id, sprint_plan_id=sprint_plan_id)

    assert triage["recommended_action"] == "recheck_blocker_after_follow_up_completion"
    assert triage["recommended_operator_decision"] == "request_changes"


def test_worker_triage_classifies_transport_and_pre_structured_ownership_failures(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    transport_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=transport_run_id,
            test_status="blocked",
            failures=["worker model exited with code 1"],
        ),
    )

    transport = triage_worker_result(conn, config, worker_run_id=transport_run_id)
    assert transport["recommended_action"] == "reject_attempt"
    assert transport["recommended_operator_decision"] == "reject"

    # Reset task status to allow a second attempt in the same compact fixture.
    conn.execute("UPDATE tasks SET status = 'ready' WHERE id = ?", (task_id,))
    ownership_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=ownership_run_id,
            test_status="not_run",
            failures=[
                "Blocked by ownership constraint: extracting into a focused module requires a non-owned path."
            ],
            notes="Implementation was not attempted because the requested extraction cannot be completed.",
        ),
    )

    ownership = triage_worker_result(conn, config, worker_run_id=ownership_run_id)
    assert ownership["recommended_action"] == "request_structured_blocker_or_follow_up"
    assert ownership["recommended_operator_decision"] == "request_changes"
    same_task = [
        item
        for item in ownership["related_work_packet"]["related_items"]
        if item["id"] == transport_run_id
    ][0]
    assert same_task["relationship"] == "same_task_attempt"


def test_worker_triage_sends_verified_no_change_result_to_implementation_review(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="passed",
            acceptance_criteria_coverage=["task already satisfies acceptance criteria"],
        ),
    )

    triage = triage_worker_result(conn, config, worker_run_id=run_id)

    assert triage["recommended_action"] == "implementation_review"
    assert triage["reason"] == "worker completed a no-change task with acceptance evidence"
    assert triage["repo_regression_benchmarks"]["coverage"]["command"] == [
        ".venv/bin/python",
        "-m",
        "pytest",
        "--cov=asec",
        "--cov-report=term-missing:skip-covered",
        "-q",
    ]
    assert triage["repo_regression_benchmarks"]["coverage"]["minimum_percent"] == 88
    assert triage["repo_regression_benchmarks"]["coverage"]["timeout_seconds"] == 120
    assert triage["repo_regression_benchmarks"]["coverage"]["created_by"] == "engineering_lead"
    assert triage["repo_regression_benchmarks"]["coverage"]["lifecycle"] == "initial_scaffolding"


def test_worker_triage_does_not_treat_passing_owned_path_note_as_blocker(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="passed",
            failures=[],
            acceptance_criteria_coverage=["task is covered"],
            notes="Review should focus on owned paths and recorded tool evidence.",
        ),
    )

    triage = triage_worker_result(conn, config, worker_run_id=run_id)

    assert triage["recommended_action"] == "implementation_review"
    assert triage["recommended_operator_decision"] is None


def test_worker_triage_requests_changes_for_tool_contract_errors(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=[
                "tool_contract_error: tool request 0 invalid or failed: "
                "ValueError: edit_file has unsupported argument(s): instructions"
            ],
            notes="The worker needs to retry with the supported edit_file schema.",
        ),
    )

    triage = triage_worker_result(conn, config, worker_run_id=run_id)

    assert triage["recommended_action"] == "request_tool_contract_correction"
    assert triage["recommended_operator_decision"] == "request_changes"
    assert triage["reason"] == "worker used invalid supervised tool request schemas"


def test_worker_triage_requests_changes_for_result_contract_errors(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=[
                "result_contract_error: deliverable D1 claimed satisfied tooling_change "
                "without recorded changed files"
            ],
            deliverables=[
                {
                    "id": "D1",
                    "type": "tooling_change",
                    "description": "Add coverage command wiring.",
                    "required": True,
                    "status": "unsatisfied",
                    "evidence": [],
                }
            ],
            notes="The worker result claim was contradicted by deterministic execution evidence.",
        ),
    )

    triage = triage_worker_result(conn, config, worker_run_id=run_id)

    assert triage["recommended_action"] == "request_result_contract_correction"
    assert triage["recommended_operator_decision"] == "request_changes"
    assert triage["reason"] == "worker result package made a claim contradicted by deterministic execution evidence"


def test_worker_triage_requests_changes_for_permanently_denied_tool_command(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=[
                "tool_policy_blocker: tool request tool-1 denied by tool policy: "
                "permission denied: arbitrary interpreter evaluation commands are forbidden and cannot be allowlisted"
            ],
            notes="The worker must use a safer validation method.",
        ),
    )

    triage = triage_worker_result(conn, config, worker_run_id=run_id)

    assert triage["recommended_action"] == "request_denied_tool_command_correction"
    assert triage["recommended_operator_decision"] == "request_changes"
    assert triage["reason"] == "worker requested a denied supervised tool command that must be replaced"


def test_worker_triage_requests_changes_for_rejected_allowlist_request(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    request_id = ensure_test_command_allowlist_request(
        conn,
        config,
        command=["npm", "test"],
        project_id=project_id,
        task_id=task_id,
        tool_request_id=None,
        requested_by="worker",
        reason="worker requested a test_command that is not in the configured allowlist",
    )
    reject_test_command_allowlist_request(conn, config, request_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=[
                "tool_policy_blocker: tool request tool-1 denied by tool policy: "
                f"test_command is not in the configured allowlist; allowlist_request_id={request_id}"
            ],
            notes="The worker must use a different validation command.",
        ),
    )

    triage = triage_worker_result(conn, config, worker_run_id=run_id)

    assert triage["recommended_action"] == "request_denied_tool_command_correction"
    assert triage["recommended_operator_decision"] == "request_changes"
    assert triage["reason"] == "worker requested a denied supervised tool command that must be replaced"


def test_worker_triage_ignores_empty_placeholder_blocker_report(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            test_status="failed",
            failures=["focused test failed"],
            blocker_report={
                "blocker_type": "",
                "blocked_on": "",
                "evidence": [],
                "why_worker_cannot_continue": "",
                "recommended_repair": "",
                "suggested_task_candidate": {
                    "title": "",
                    "goal": "",
                    "owner_role": "",
                    "owned_paths": [],
                    "acceptance_criteria": [],
                    "test_expectations": [],
                    "dependencies": [],
                    "required_capabilities": [],
                    "risk_notes": [],
                },
            },
        ),
    )

    triage = triage_worker_result(conn, config, worker_run_id=run_id)

    assert triage["recommended_action"] == "implementation_review"
    assert triage["related_work_packet"]["subject"]["result"]["has_blocker_report"] is False
