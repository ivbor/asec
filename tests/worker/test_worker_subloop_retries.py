import json

import pytest

from asec.control.tasks import get_task
from asec.tools.allowlist import (
    approve_test_command_allowlist_request,
    ensure_test_command_allowlist_request,
    reject_test_command_allowlist_request,
)
from asec.worker.models import WorkerRunCreate
from asec.worker.worker_subloops import (
    create_worker_subloop,
    get_worker_subloop,
    list_worker_attempts,
    record_worker_attempt,
)
from asec.worker.workers import create_worker_run
from tests.review.test_reconciliation import sprint_plan_for_project
from tests.worker.test_worker_execution import EditingClient, _copy_worker_prompt
from tests.worker.test_worker_subloops import (
    SequenceClient,
    execute_worker_subloop_attempt,
    retry_worker_subloop_attempt,
    review_worker_subloop_attempt,
    run_worker_subloop_until_terminal,
)
from tests.worker.test_workers import create_ready_task_with_context


def test_worker_subloop_retry_executes_next_attempt_with_prior_critique(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    first_result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'needs-tests'\n"}),
        enforce_tool_loop=False,
    )
    review_worker_subloop_attempt(conn, config, attempt_id=first_result.worker_attempt_id)
    conn.execute(
        """
        UPDATE worker_attempts
        SET metadata = ?
        WHERE id = ?
        """,
        (
            json.dumps(
                {
                    "changed_files": ["pkg/module.py"],
                    "failures": ["tool request test-1 failed: AssertionError: expected retry repair"],
                }
            ),
            first_result.worker_attempt_id,
        ),
    )
    retry_content = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["retry addressed requested test evidence"],
                "notes": "Retry completed after local critique.",
            }
        }
    )
    retry_client = EditingClient(config.root, {}, content=retry_content)

    retry_result = retry_worker_subloop_attempt(
        conn,
        config,
        worker_subloop_id=first_result.worker_subloop_id,
        client=retry_client,
        plan={"summary": "Retry the local subloop attempt."},
        enforce_tool_loop=False,
    )

    attempts = list_worker_attempts(conn, first_result.worker_subloop_id)
    assert [attempt["attempt_number"] for attempt in attempts] == [1, 2]
    assert get_task(conn, task_id)["status"] == "needs_review"
    assert attempts[0]["status"] == "retry_requested"
    assert attempts[1]["id"] == retry_result.worker_attempt_id
    assert attempts[1]["status"] == "submitted"
    assert attempts[1]["metadata"]["retry_of_attempt_id"] == first_result.worker_attempt_id
    assert attempts[1]["metadata"]["prior_changed_files"] == ["pkg/module.py"]
    assert attempts[1]["metadata"]["implementation_pressure"] is True
    assert "AssertionError" in attempts[1]["metadata"]["repair_failure"]
    assert "Provide passing test evidence" in retry_client.requests[0].prompt
    assert "previous_changed_files" in retry_client.requests[0].prompt
    assert "pkg/module.py" in retry_client.requests[0].prompt
    assert "do not only rerun the same failing command" in retry_client.requests[0].prompt
    assert "subloop_retry" in retry_client.requests[0].prompt


def test_worker_subloop_retry_carries_prior_changed_files_forward(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    first_result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'attempt'\n"}),
        enforce_tool_loop=False,
    )
    review_worker_subloop_attempt(conn, config, attempt_id=first_result.worker_attempt_id)
    conn.execute(
        """
        UPDATE worker_attempts
        SET metadata = ?
        WHERE id = ?
        """,
        (
            json.dumps(
                {
                    "changed_files": [],
                    "prior_changed_files": ["pkg/module.py"],
                    "failures": ["SyntaxError: closing parenthesis does not match"],
                }
            ),
            first_result.worker_attempt_id,
        ),
    )
    retry_client = EditingClient(
        config.root,
        {},
        content=json.dumps(
            {
                "worker_result": {
                    "changed_files": [],
                    "tests_run": ["pytest tests/test_workers.py"],
                    "test_status": "passed",
                    "failures": [],
                    "acceptance_criteria_coverage": ["retry addressed requested test evidence"],
                    "notes": "Retry completed.",
                }
            }
        ),
    )

    retry_result = retry_worker_subloop_attempt(
        conn,
        config,
        worker_subloop_id=first_result.worker_subloop_id,
        client=retry_client,
        enforce_tool_loop=False,
    )

    attempts = list_worker_attempts(conn, first_result.worker_subloop_id)
    assert attempts[1]["id"] == retry_result.worker_attempt_id
    assert attempts[1]["metadata"]["prior_changed_files"] == ["pkg/module.py"]
    assert "pkg/module.py" in retry_client.requests[0].prompt
    assert "SyntaxError" in retry_client.requests[0].prompt


def test_worker_subloop_retry_includes_deliverable_evidence_checklist(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    first_result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'attempt'\n"}),
        enforce_tool_loop=False,
    )
    review_worker_subloop_attempt(conn, config, attempt_id=first_result.worker_attempt_id)
    conn.execute(
        """
        UPDATE worker_attempts
        SET critique = ?
        WHERE id = ?
        """,
        (
            "Required deliverable D2 lacks prose/report evidence\n"
            "Required deliverable D3 reports passing tests without tests_run evidence",
            first_result.worker_attempt_id,
        ),
    )
    retry_content = json.dumps(
        {
            "worker_result": {
                "changed_files": ["pkg/module.py"],
                "tests_run": ["pytest tests/test_worker_subloops.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["retry addressed local review"],
            }
        }
    )
    retry_client = EditingClient(config.root, {}, content=retry_content)

    retry_worker_subloop_attempt(
        conn,
        config,
        worker_subloop_id=first_result.worker_subloop_id,
        client=retry_client,
        enforce_tool_loop=False,
    )

    prompt = retry_client.requests[0].prompt
    assert "deliverable_evidence_checklist" in prompt
    assert "Resolve review finding: Required deliverable D2 lacks prose/report evidence" in prompt
    assert "For prose_answer or analysis_report deliverables" in prompt
    assert "passing code alone is not sufficient" in prompt


def test_worker_subloop_retry_requires_retry_requested_latest_attempt(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'done'\n"}),
        enforce_tool_loop=False,
    )

    with pytest.raises(ValueError, match="latest attempt status retry_requested"):
        retry_worker_subloop_attempt(
            conn,
            config,
            worker_subloop_id=result.worker_subloop_id,
            client=EditingClient(config.root, {}),
            enforce_tool_loop=False,
        )


def test_worker_subloop_retry_allows_approved_policy_only_blocker_past_attempt_limit(conn, config):
    _copy_worker_prompt(config)
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=1)
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(task_id=task_id, metadata={"worker_subloop_id": subloop_id}),
    )
    request_id = ensure_test_command_allowlist_request(
        conn,
        config,
        command=["python", "-m", "json.tool", ".asec/sprint_planning_context.json"],
        project_id=project_id,
        task_id=task_id,
        tool_request_id=None,
        requested_by="worker",
        reason="worker requested a test_command that is not in the configured allowlist",
    )
    record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=run_id,
        status="blocked",
        metadata={
            "failures": [
                "tool_policy_blocker: tool request tool-request-1 denied by tool policy: "
                f"test_command is not in the configured allowlist; allowlist_request_id={request_id}"
            ]
        },
    )
    approve_test_command_allowlist_request(conn, config, request_id)

    result = retry_worker_subloop_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        client=EditingClient(config.root, {}),
        enforce_tool_loop=False,
    )

    assert result.attempt_status == "submitted"
    attempts = list_worker_attempts(conn, subloop_id)
    assert [attempt["attempt_number"] for attempt in attempts] == [1, 2]


def test_worker_subloop_retry_allows_rejected_policy_only_blocker_for_correction(conn, config):
    _copy_worker_prompt(config)
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=1)
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(task_id=task_id, metadata={"worker_subloop_id": subloop_id}),
    )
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
    record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=run_id,
        status="blocked",
        metadata={
            "failures": [
                "tool_policy_blocker: tool request tool-request-1 denied by tool policy: "
                f"test_command is not in the configured allowlist; allowlist_request_id={request_id}"
            ]
        },
    )
    reject_test_command_allowlist_request(conn, config, request_id)

    result = retry_worker_subloop_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        client=EditingClient(config.root, {}),
        enforce_tool_loop=False,
    )

    assert result.attempt_status == "submitted"
    attempts = list_worker_attempts(conn, subloop_id)
    assert [attempt["attempt_number"] for attempt in attempts] == [1, 2]


def test_worker_subloop_retry_excludes_legacy_policy_blocker_shape_from_attempt_limit(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=1)
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(task_id=task_id, metadata={"worker_subloop_id": subloop_id}),
    )
    record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=run_id,
        status="retry_requested",
        metadata={"changed_files": [], "exit_code": 0, "failure_count": 1},
    )

    result = retry_worker_subloop_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        client=EditingClient(config.root, {}),
        enforce_tool_loop=False,
    )

    assert result.attempt_status == "submitted"
    attempts = list_worker_attempts(conn, subloop_id)
    assert [attempt["attempt_number"] for attempt in attempts] == [1, 2]


def test_worker_subloop_run_retries_until_local_success(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    incomplete = json.dumps(
        {
            "worker_result": {
                "changed_files": ["pkg/module.py"],
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
            }
        }
    )
    complete = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["retry addressed local review"],
            }
        }
    )
    client = SequenceClient(
        [incomplete, complete],
        edits=[{"pkg/module.py": "def run():\n    return 'attempt-1'\n"}, {}],
        root=config.root,
    )

    result = run_worker_subloop_until_terminal(
        conn,
        config,
        task_id=task_id,
        client=client,
        plan={"summary": "Run local worker subloop."},
        enforce_tool_loop=False,
    )

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert result.status == "succeeded"
    assert len(result.attempt_results) == 2
    assert len(result.review_ids) == 2
    assert [attempt["status"] for attempt in attempts] == ["retry_requested", "succeeded"]
    assert get_worker_subloop(conn, result.worker_subloop_id)["status"] == "succeeded"
    assert "Provide passing test evidence" in client.requests[1].prompt
    assert "subloop_retry" in client.requests[1].prompt

def test_worker_subloop_run_stops_when_attempt_limit_is_reached(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    incomplete = json.dumps(
        {
            "worker_result": {
                "changed_files": ["pkg/module.py"],
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
            }
        }
    )

    result = run_worker_subloop_until_terminal(
        conn,
        config,
        task_id=task_id,
        client=SequenceClient(
            [incomplete],
            edits=[
                {"pkg/module.py": "def run():\n    return 'attempt-1'\n"},
                {"pkg/module.py": "def run():\n    return 'attempt-2'\n"},
                {"pkg/module.py": "def run():\n    return 'attempt-3'\n"},
            ],
            root=config.root,
        ),
        metadata={"source": "limit-test"},
        enforce_tool_loop=False,
    )

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert result.status == "failed"
    assert len(attempts) == 3
    assert [attempt["status"] for attempt in attempts] == [
        "retry_requested",
        "retry_requested",
        "retry_requested",
    ]
    assert get_worker_subloop(conn, result.worker_subloop_id)["status"] == "failed"


def test_worker_subloop_classifies_structured_follow_up_blocker_as_blocked(conn, config):
    _copy_worker_prompt(config)
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    blocker_report = {
        "blocker_type": "missing_owned_path",
        "blocked_on": "asec/interfaces/cli/code_audit.py",
        "evidence": ["the task requires a focused module that is outside owned_paths"],
        "why_worker_cannot_continue": "creating the focused module would exceed the approved task scope",
        "recommended_repair": "add asec/interfaces/cli/code_audit.py to owned_paths before retry",
        "suggested_task_candidate": {
            "title": "Authorize focused inspection CLI module extraction",
            "goal": "Add the focused module path for inspection CLI extraction.",
            "owner_role": "cli_refactor_worker",
            "owned_paths": ["asec/cli.py", "asec/interfaces/cli/code_audit.py", "tests/interfaces/test_code_audit_cli.py"],
            "acceptance_criteria": ["inspection commands are extracted without behavior changes"],
            "test_expectations": ["pytest tests/interfaces/test_code_audit_cli.py"],
            "required_capabilities": ["filesystem_write", "pytest"],
        },
    }
    blocked = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": [],
                "test_status": "blocked",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "blocker_report": blocker_report,
            }
        }
    )
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)

    result = run_worker_subloop_until_terminal(
        conn,
        config,
        task_id=task_id,
        client=SequenceClient([blocked]),
        sprint_plan_id=sprint_plan_id,
        enforce_tool_loop=False,
    )

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert result.status == "blocked"
    assert [attempt["status"] for attempt in attempts] == ["blocked"]
    assert get_worker_subloop(conn, result.worker_subloop_id)["status"] == "blocked"


def test_worker_subloop_blocks_tool_policy_failure_without_local_retries(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    blocked = json.dumps(
        {
            "tool_execution_requests": [
                {
                        "tool_name": "test_command",
                        "arguments": {"command": ["npm", "start"], "timeout_seconds": 30},
                        "working_directory": ".",
                }
            ],
            "worker_result": {
                    "tests_run": ["npm start"],
                "test_status": "blocked",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Need frontend test execution.",
            },
        }
    )

    result = run_worker_subloop_until_terminal(conn, config, task_id=task_id, client=SequenceClient([blocked]))

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert result.status == "blocked"
    assert [attempt["status"] for attempt in attempts] == ["blocked"]
    assert "add the needed command to the allowlist" in attempts[0]["critique"]


def test_worker_subloop_retries_permanently_denied_test_command_with_feedback(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    blocked = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "test_command",
                    "arguments": {"command": ["python", "-c", "print('metadata validation')"], "timeout_seconds": 30},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": ["python -c metadata validation"],
                "test_status": "blocked",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Need metadata validation.",
            },
        }
    )
    corrected = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "changed_files": [],
                "tests_run": [],
                "test_status": "not_applicable",
                "failures": [],
                "acceptance_criteria_coverage": ["metadata was described with prose evidence instead of python -c"],
                "notes": "Corrected validation method after permanent command denial.",
                "deliverables": [
                    {
                        "id": "D1",
                        "type": "analysis_report",
                        "required": True,
                        "status": "satisfied",
                        "description": "Metadata validation summary.",
                        "evidence": [
                            {
                                "type": "report",
                                "ref": "worker_result.notes",
                                "status": "satisfied",
                                "summary": "Used prose evidence instead of arbitrary python execution.",
                            }
                        ],
                    }
                ],
            },
        }
    )

    result = run_worker_subloop_until_terminal(conn, config, task_id=task_id, client=SequenceClient([blocked, corrected]))

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert result.status == "succeeded"
    assert [attempt["status"] for attempt in attempts] == ["retry_requested", "succeeded"]
    assert "instead of arbitrary shell, interpreter eval, generic utility, or inline-script execution" in attempts[0]["critique"]
