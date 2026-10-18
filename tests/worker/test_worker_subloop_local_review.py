import json

from asec.monitoring.audit import list_events
from asec.worker.worker_subloops import list_worker_attempts
from asec.worker.workers import list_worker_reviews
from tests.worker.test_worker_execution import EditingClient, ToolRequestClient, _copy_worker_prompt
from tests.worker.test_worker_subloops import execute_worker_subloop_attempt, review_worker_subloop_attempt
from tests.worker.test_workers import create_ready_task_with_context


def test_worker_subloop_local_review_approves_verified_no_change_attempt(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module behavior is already covered"],
                "notes": "No change needed after inspection.",
            }
        }
    )
    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(config.root, {}, content=content),
        enforce_tool_loop=False,
    )

    review_id = review_worker_subloop_attempt(conn, config, attempt_id=result.worker_attempt_id)

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert attempts[0]["status"] == "succeeded"
    assert attempts[0]["review_id"] == review_id
    assert attempts[0]["completed_at"] is not None
    assert "no-change local subloop attempt" in attempts[0]["critique"]
    review = list_worker_reviews(conn, worker_run_id=attempts[0]["worker_run_id"])[0]
    assert review["policy_outcome"] == {
        "kind": "accept",
        "owner": "worker_team",
        "retryable": False,
        "reason": "worker completed a no-change task with acceptance evidence",
    }
    review_event = next(
        event
        for event in list_events(conn)
        if event["event_type"] == "worker_attempt.reviewed" and event["target_id"] == result.worker_attempt_id
    )
    assert json.loads(review_event["metadata"])["policy_outcome"] == {
        "kind": "accept",
        "owner": "worker_team",
        "retryable": False,
        "reason": "worker completed a no-change task with acceptance evidence",
    }


def test_worker_subloop_local_review_approves_no_change_selection_attempt(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["selected a bounded command group"],
                "notes": "Selection-only subtask; no code changed.",
            }
        }
    )
    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=ToolRequestClient(content),
    )

    review_id = review_worker_subloop_attempt(conn, config, attempt_id=result.worker_attempt_id)

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert attempts[0]["status"] == "succeeded"
    assert attempts[0]["review_id"] == review_id
    assert attempts[0]["completed_at"] is not None
    assert "no-change local subloop attempt" in attempts[0]["critique"]


def test_worker_subloop_local_review_rejects_contradictory_satisfied_deliverable(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": [
                    ".venv/bin/python -m pytest tests/interfaces/test_worker_review_cli.py::test_worker_review_cli_create_and_list_outputs_review -q"
                ],
                "test_status": "failed",
                "failures": ["focused test failed"],
                "acceptance_criteria_coverage": ["fixture is ready"],
                "deliverables": [
                    {
                        "id": "D1",
                        "type": "test_change",
                        "description": "Fix focused CLI fixture.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [
                            {
                                "type": "test_result",
                                "ref": ".venv/bin/python -m pytest tests/interfaces/test_worker_review_cli.py::test_worker_review_cli_create_and_list_outputs_review -q",
                                "status": "failed",
                            }
                        ],
                    }
                ],
            }
        }
    )
    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=ToolRequestClient(content),
    )

    review_id = review_worker_subloop_attempt(conn, config, attempt_id=result.worker_attempt_id, actor="team_lead")

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert attempts[0]["status"] == "retry_requested"
    assert attempts[0]["review_id"] == review_id
    assert "result_contract_error" in attempts[0]["critique"]
    assert "without recorded changed files" in attempts[0]["critique"]
    review = conn.execute("SELECT reviewer_role FROM reviews WHERE id = ?", (review_id,)).fetchone()
    assert review["reviewer_role"] == "team_lead"


def test_worker_subloop_local_review_accepts_validation_only_analysis_deliverables(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": [
                    ".venv/bin/python -m pytest tests/interfaces/test_worker_review_cli.py::test_worker_review_cli_create_and_list_outputs_review -q",
                    ".venv/bin/python -m pytest tests/interfaces/test_worker_review_cli.py -q",
                ],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["fixture is ready", "focused and file-level tests pass"],
                "deliverables": [
                    {
                        "id": "D1",
                        "type": "analysis_report",
                        "description": "Verify the focused CLI fixture behavior without editing files.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [
                            {
                                "type": "report",
                                "ref": "worker_result.notes",
                                "status": "satisfied",
                                "summary": "The requested fixture state is already present.",
                            },
                            {
                                "type": "test_result",
                                "ref": ".venv/bin/python -m pytest tests/interfaces/test_worker_review_cli.py -q",
                                "status": "passed",
                            },
                        ],
                    },
                    {
                        "id": "D2",
                        "type": "no_change_decision",
                        "description": "No edit was required in this validation slice.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [
                            {
                                "type": "inspected_fact",
                                "ref": "worker_result.changed_files",
                                "status": "satisfied",
                                "summary": "No files changed during this verification-only attempt.",
                            }
                        ],
                    },
                ],
                "notes": "Verified the task state and tests without changing files.",
            }
        }
    )
    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=ToolRequestClient(content),
    )

    review_id = review_worker_subloop_attempt(conn, config, attempt_id=result.worker_attempt_id, actor="team_lead")

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert attempts[0]["status"] == "succeeded"
    assert attempts[0]["review_id"] == review_id
    assert "no-change local subloop attempt" in attempts[0]["critique"]


def test_worker_subloop_local_review_requests_retry_for_incomplete_evidence(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'needs-tests'\n"}),
        enforce_tool_loop=False,
    )

    review_id = review_worker_subloop_attempt(conn, config, attempt_id=result.worker_attempt_id)

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert attempts[0]["status"] == "retry_requested"
    assert attempts[0]["review_id"] == review_id
    assert attempts[0]["completed_at"] is None
    assert "Provide passing test evidence" in attempts[0]["critique"]
