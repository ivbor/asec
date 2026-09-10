import asyncio
import json

import pytest

from asec.monitoring.audit import list_events
from asec.code_intelligence import assemble_task_context
from asec.control.models import TaskCreate
from asec.tools.allowlist import (
    approve_test_command_allowlist_request,
    ensure_test_command_allowlist_request,
    reject_test_command_allowlist_request,
)
from asec.tools.models import ToolRequestCreate
from asec.worker.models import WorkerDecisionCreate, WorkerResultCreate, WorkerReviewCreate, WorkerRunCreate
from asec.worker.path_expansions import (
    PathExpansionRequestCreate,
    approved_paths_for_task,
    create_path_expansion_request,
    get_path_expansion_request,
    revoke_path_expansion_request,
    review_path_expansion_request,
)
from asec.worker.subloop_reviews import classify_local_review_failure, local_review_from_triage
from asec.worker.task_intent import task_intent_metadata
from asec.control.states import transition_task
from asec.control.tasks import create_task, get_task
from asec.tools.executor import create_tool_request, run_tool_request
from asec.tracing import list_trace_events
from asec.worker.worker_subloops import (
    complete_worker_subloop,
    create_worker_subloop,
    escalate_worker_subloop_terminal,
    execute_worker_subloop_attempt_async,
    execute_worker_subloop_attempt,
    extend_worker_subloop_attempt_limit,
    get_worker_subloop,
    list_worker_attempts,
    list_worker_subloops,
    record_worker_attempt,
    review_worker_subloop_attempt,
    retry_worker_subloop_attempt,
    run_worker_subloop_until_terminal_async,
    run_worker_subloop_until_terminal,
    update_worker_attempt_review,
)
from asec.worker.workers import (
    create_worker_review,
    create_worker_run,
    decide_worker_run,
    get_worker_run,
    list_worker_reviews,
    submit_worker_result,
)
from asec.model_clients.base import ModelRequest, ModelResponse
from tests.review.test_reconciliation import sprint_plan_for_project
from tests.worker.test_worker_execution import EditingClient, FailingClient, ToolRequestClient, _copy_worker_prompt
from tests.worker.test_workers import create_ready_task_with_context


class SequenceClient:
    def __init__(self, contents: list[str], edits: list[dict[str, str]] | None = None, root=None) -> None:
        self.contents = contents
        self.edits = edits or []
        self.root = root
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        call_index = len(self.requests) - 1
        index = min(call_index, len(self.contents) - 1)
        if self.root is not None and self.edits:
            edit_index = min(call_index, len(self.edits) - 1)
            for relative_path, content in self.edits[edit_index].items():
                path = self.root / relative_path
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
        return ModelResponse(content=self.contents[index], exit_code=0, model="fake-worker")


def test_local_review_classifies_interrupted_model_as_retryable_transport_failure():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "test_expectations": ["pytest tests/test_models.py"],
                "result": {
                    "changed_files": ["pkg/models.py"],
                    "failures": ["worker model exited with code 130"],
                    "test_status": "not_run",
                    "tests_run": [],
                    "acceptance_criteria_coverage": [],
                    "deliverables": [],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "request_changes"
    assert any("invocation was interrupted before the result package was complete" in finding for finding in review.findings)
    assert any("Retry the interrupted worker slice" in change for change in review.required_changes)
    assert "pytest tests/test_models.py" in review.required_changes[-1]


def test_local_review_accepts_deferred_parent_validation_failure_for_changed_slice():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {"validation_scope": "deferred_parent"},
                "test_expectations": ["python -m pytest specs"],
                "result": {
                    "changed_files": ["todo_app/__main__.py"],
                    "failures": ["tool request test-1 failed (command_failed): stdout=full suite still needs later slices"],
                    "test_status": "failed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": ["CLI accepts metadata flags"],
                    "deliverables": [],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert any("parent-suite failures are deferred" in finding for finding in review.findings)


def test_local_review_defers_full_suite_failure_for_nonfinal_changed_slice():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {"validation_scope": "slice"},
                "test_expectations": ["focused slice validation"],
                "result": {
                    "changed_files": ["todo_app/core.py"],
                    "failures": ["tool request test-1 failed (command_failed): stdout=full parent suite still needs later slices"],
                    "test_status": "not_run",
                    "tests_run": [],
                    "acceptance_criteria_coverage": ["New tasks can store optional due_date and priority values."],
                    "deliverables": [],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert any("parent-suite failures are deferred" in finding for finding in review.findings)


def test_local_review_accepts_stale_blocker_for_deferred_parent_changed_slice():
    triage = {
        "recommended_action": "needs_follow_up_candidate",
        "reason": "structured blocker report needs an engineering-lead follow-up proposal",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {"validation_scope": "deferred_parent"},
                "test_expectations": ["python -m pytest specs"],
                "result": {
                    "changed_files": ["expense_splitter/__init__.py"],
                    "failures": [
                        "tool request test-1 failed (command_failed): stdout=settlements and CLI still need later slices"
                    ],
                    "test_status": "failed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": ["Balances are computed"],
                    "deliverables": [],
                    "blocker_report": {
                        "blocker_type": "other",
                        "blocked_on": "supervisor execution of requested tools",
                    },
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert any("parent-suite failures are deferred" in finding for finding in review.findings)


def test_local_review_does_not_defer_parent_validation_without_changed_files():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {"validation_scope": "deferred_parent"},
                "test_expectations": ["python -m pytest specs"],
                "result": {
                    "changed_files": [],
                    "failures": ["tool request test-1 failed (command_failed): stdout=full suite failed"],
                    "test_status": "failed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": [],
                    "deliverables": [],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "request_changes"
    assert any("Provide passing test evidence" in change for change in review.required_changes)


def test_local_review_does_not_defer_collection_import_errors():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {"validation_scope": "deferred_parent"},
                "test_expectations": ["python -m pytest specs"],
                "result": {
                    "changed_files": ["todo_app/core.py"],
                    "failures": [
                        "tool request test-1 failed (command_failed): ImportError while importing test module; "
                        "ERROR collecting specs/spec_todo_upgrade.py"
                    ],
                    "test_status": "failed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": ["core code changed"],
                    "deliverables": [],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "request_changes"
    assert any("Resolve worker-reported failures" in change for change in review.required_changes)


def test_local_review_accepts_deferred_no_change_verification_after_prior_slice():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker submitted structured deliverables for implementation review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {"validation_scope": "deferred_parent"},
                "test_expectations": ["python -m pytest specs"],
                "result": {
                    "changed_files": [],
                    "failures": [
                        "result_contract_error: deliverable D1 claimed satisfied code_change without recorded changed files",
                        "result_contract_error: deliverable D2 claimed satisfied test_change without recorded changed files",
                    ],
                    "test_status": "passed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": ["existing implementation already renders metadata"],
                    "deliverables": [
                        {
                            "id": "D1",
                            "type": "code_change",
                            "required": True,
                            "status": "unsatisfied",
                            "evidence": [],
                        }
                    ],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert "verification-only deferred slice" in review.architecture_alignment


class AsyncSequenceClient(SequenceClient):
    async def complete_async(self, request: ModelRequest) -> ModelResponse:
        return self.complete(request)


def test_local_review_failure_classifier_names_nonblocking_analysis_failures():
    result = {
        "changed_files": [],
        "deliverables": [
            {
                "id": "D1",
                "type": "analysis_report",
                "required": True,
                "status": "satisfied",
                "evidence": [{"type": "report", "status": "satisfied"}],
            }
        ],
    }

    classification = classify_local_review_failure(
        "No focused tests were run for successful analysis-only deliverables.",
        result,
    )

    assert classification.nonblocking_analysis_failure is True
    assert classification.has_changed_files is False
    assert classification.has_only_analysis_deliverables is True
    assert classification.matched_nonblocking_reason == "analysis_result_without_focused_tests"


def test_local_review_does_not_require_asec_coverage_for_external_repo_benchmark():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {
            "coverage": {
                "command": [],
                "status": "repo_specific_command_required",
                "minimum_percent": None,
            }
        },
        "related_work_packet": {
            "subject": {
                "result": {
                    "changed_files": ["pkg/module.py"],
                    "failures": [],
                    "test_status": "passed",
                    "tests_run": ["python -m pytest pkg -q"],
                    "acceptance_criteria_coverage": ["external module is updated"],
                    "deliverables": [
                        {
                            "id": "D1",
                            "type": "code_change",
                            "required": True,
                            "status": "satisfied",
                            "evidence": [
                                {"type": "changed_file", "ref": "pkg/module.py", "status": "passed"},
                                {"type": "test_result", "ref": "python -m pytest pkg -q", "status": "passed"},
                            ],
                        }
                    ],
                }
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert not any("--cov=asec" in change for change in review.required_changes)


def test_local_review_accepts_corrected_analysis_only_tool_contract_history():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "result": {
                    "changed_files": [],
                    "failures": [
                        "schema_invalid read_file request was corrected and not used as completion evidence",
                        "No focused tests were run for successful analysis-only deliverables.",
                    ],
                    "test_status": "blocked",
                    "tests_run": [],
                    "acceptance_criteria_coverage": ["repo maintainability findings were reported"],
                    "deliverables": [
                        {
                            "id": "D1",
                            "type": "analysis_report",
                            "required": True,
                            "status": "satisfied",
                            "evidence": [
                                {
                                    "type": "report",
                                    "ref": "worker_result.notes",
                                    "status": "satisfied",
                                    "summary": "Reported maintainability findings without changing code.",
                                }
                            ],
                        }
                    ],
                }
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert review.tests_reviewed == ["no tests run because no code changed"]


def test_local_review_accepts_assessment_report_without_code_or_tests():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "title": "Assess parser candidate files",
                "goal": "Locate files that may contain parser wiring and report the findings.",
                "result": {
                    "changed_files": [],
                    "failures": [],
                    "test_status": "not_run",
                    "tests_run": [],
                    "acceptance_criteria_coverage": ["candidate files are identified"],
                    "deliverables": [
                        {
                            "id": "D1",
                            "type": "analysis_report",
                            "required": True,
                            "status": "satisfied",
                            "evidence": [
                                {
                                    "type": "report",
                                    "ref": "worker_result.notes",
                                    "status": "satisfied",
                                    "summary": "Found pkg/parser.py as the candidate file.",
                                }
                            ],
                        }
                    ],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert review.tests_reviewed == ["no tests run because no code changed"]


def test_local_review_retries_discovery_only_no_change_for_implementation_slice():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "title": "Refactor parser candidate files",
                "goal": "Locate files that may contain parser wiring before implementing the parser refactor.",
                "metadata": {
                    "task_intent": task_intent_metadata(
                        task_kind="implementation",
                        deliverable_types=["code_change"],
                        estimated_writes=1,
                        requires_code_change=True,
                        allows_no_change=False,
                        requires_discovery=True,
                        scope_kind="implementation_slice",
                    )
                },
                "result": {
                    "changed_files": [],
                    "failures": [],
                    "test_status": "not_run",
                    "tests_run": [],
                    "acceptance_criteria_coverage": ["candidate files are identified"],
                    "deliverables": [
                        {
                            "id": "D1",
                            "type": "analysis_report",
                            "required": True,
                            "status": "satisfied",
                            "evidence": [
                                {
                                    "type": "report",
                                    "ref": "worker_result.notes",
                                    "status": "satisfied",
                                    "summary": "Found pkg/parser.py as the candidate file.",
                                }
                            ],
                        }
                    ],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "request_changes"
    assert any("Do not complete implementation/refactor work" in change for change in review.required_changes)


def path_expansion_approval_client() -> ToolRequestClient:
    return ToolRequestClient(
        json.dumps(
            {
                "decision": "approve",
                "reason": "The requested path is narrow, in-repo, non-conflicting, and tied to the deliverable evidence.",
                "feedback": [],
            }
        )
    )


def test_worker_subloop_groups_worker_run_attempts(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        started_by="orchestrator",
        metadata={"mode": "v2_subloop"},
    )
    first_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    first_attempt_id = record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=first_run_id,
        actor="orchestrator",
    )

    update_worker_attempt_review(
        conn,
        config,
        attempt_id=first_attempt_id,
        status="retry_requested",
        critique="Add regression test evidence before final submission.",
        actor="engineering_lead",
    )
    second_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    second_attempt_id = record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=second_run_id,
        status="submitted",
        actor="orchestrator",
    )
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=second_attempt_id,
        status="succeeded",
        critique="Attempt satisfies local review.",
        actor="engineering_lead",
    )
    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="succeeded", actor="orchestrator")

    subloop = get_worker_subloop(conn, subloop_id)
    assert subloop["project_id"] == project_id
    assert subloop["task_id"] == task_id
    assert subloop["status"] == "succeeded"
    assert subloop["max_attempts"] == 3
    assert subloop["metadata"] == {"mode": "v2_subloop"}
    assert subloop["completed_at"] is not None

    attempts = list_worker_attempts(conn, subloop_id)
    assert [attempt["worker_run_id"] for attempt in attempts] == [first_run_id, second_run_id]
    assert [attempt["attempt_number"] for attempt in attempts] == [1, 2]
    assert attempts[0]["status"] == "retry_requested"
    assert attempts[0]["critique"] == "Add regression test evidence before final submission."
    assert attempts[0]["completed_at"] is None
    assert attempts[1]["status"] == "succeeded"
    assert attempts[1]["completed_at"] is not None

    event_types = [event["event_type"] for event in list_events(conn)]
    assert "worker_subloop.created" in event_types
    assert "worker_attempt.recorded" in event_types
    assert "worker_attempt.reviewed" in event_types
    assert "worker_subloop.completed" in event_types


def test_worker_subloop_list_filters(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)

    assert [subloop["id"] for subloop in list_worker_subloops(conn, project_id=project_id)] == [subloop_id]
    assert [subloop["id"] for subloop in list_worker_subloops(conn, task_id=task_id)] == [subloop_id]
    assert [subloop["id"] for subloop in list_worker_subloops(conn, status="created")] == [subloop_id]

    with pytest.raises(ValueError, match="invalid worker subloop status"):
        list_worker_subloops(conn, status="unknown")


def test_worker_subloop_attempt_limit_is_enforced(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=1)
    first_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    second_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")

    record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=first_run_id)

    with pytest.raises(ValueError, match="worker subloop attempt limit reached"):
        record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=second_run_id)


def test_worker_subloop_rejects_attempt_for_other_task(conn, config):
    project_id, first_task_id, _ = create_ready_task_with_context(conn, config)
    second_task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update other module",
            goal="Change another module",
            owner_role="platform",
            owned_paths=["pkg/other.py"],
            acceptance_criteria=["other module is updated"],
        ),
    )
    assemble_task_context(conn, config, second_task_id)
    transition_task(conn, config, task_id=second_task_id, new_status="ready")
    subloop_id = create_worker_subloop(conn, config, task_id=first_task_id)
    other_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=second_task_id), actor="worker")

    with pytest.raises(ValueError, match="worker attempt run does not belong to subloop task"):
        record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=other_run_id)


def test_worker_subloop_schema_exists_after_init(conn):
    tables = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name LIKE 'worker_%'"
        ).fetchall()
    }

    assert "worker_subloops" in tables
    assert "worker_attempts" in tables


def test_worker_subloop_records_json_metadata(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, metadata={"source": "test"})
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    attempt_id = record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=run_id,
        metadata={"tool_rounds": 2},
    )

    raw_subloop = conn.execute("SELECT metadata FROM worker_subloops WHERE id = ?", (subloop_id,)).fetchone()
    raw_attempt = conn.execute("SELECT metadata FROM worker_attempts WHERE id = ?", (attempt_id,)).fetchone()
    assert json.loads(raw_subloop["metadata"]) == {"source": "test"}
    assert json.loads(raw_attempt["metadata"]) == {"tool_rounds": 2}


def test_worker_subloop_executes_single_attempt_and_records_worker_run(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    client = EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'subloop'\n"})

    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=client,
        plan={"summary": "Change module return value."},
        enforce_tool_loop=False,
    )

    assert result.attempt_status == "submitted"
    subloop = get_worker_subloop(conn, result.worker_subloop_id)
    assert subloop["status"] == "running"
    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert len(attempts) == 1
    assert attempts[0]["id"] == result.worker_attempt_id
    assert attempts[0]["worker_run_id"] == result.worker_execution.worker_run_id
    assert attempts[0]["status"] == "submitted"
    assert attempts[0]["metadata"]["changed_files"] == ["pkg/module.py"]
    assert attempts[0]["metadata"]["failure_count"] == 0
    assert result.to_dict()["worker_execution"]["changed_files"] == ["pkg/module.py"]


def test_worker_subloop_executes_attempt_for_existing_subloop(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    client = EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'existing'\n"})

    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        worker_subloop_id=subloop_id,
        client=client,
        enforce_tool_loop=False,
    )

    assert result.worker_subloop_id == subloop_id
    assert list_worker_attempts(conn, subloop_id)[0]["worker_run_id"] == result.worker_execution.worker_run_id


def test_worker_subloop_attempt_records_failed_model_execution(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)

    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=FailingClient(),
        enforce_tool_loop=False,
    )

    assert result.attempt_status == "failed"
    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert attempts[0]["status"] == "failed"
    assert attempts[0]["metadata"]["failure_count"] >= 1
    assert result.worker_execution.exit_code == 1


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


def test_worker_subloop_team_lead_model_approves_safe_path_expansion(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    content = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "path_expansion_requests": [
                    {
                        "requested_paths": ["pkg/helper.py"],
                        "reason": "The assigned deliverable requires a helper import because pkg/module.py should delegate reusable behavior.",
                        "deliverable_ids": ["D1"],
                        "evidence": ["pkg/module.py needs a focused helper to keep the change bounded"],
                    }
                ],
                "notes": "Blocked until helper path is writable.",
            }
        }
    )
    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=ToolRequestClient(content),
    )

    team_lead_client = path_expansion_approval_client()
    review_id = review_worker_subloop_attempt(
        conn,
        config,
        attempt_id=result.worker_attempt_id,
        actor="team_lead",
        team_lead_client=team_lead_client,
    )

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert attempts[0]["status"] == "retry_requested"
    assert attempts[0]["review_id"] == review_id
    assert "Path expansion approved locally" in attempts[0]["critique"]
    review_event = next(
        event
        for event in list_events(conn)
        if event["event_type"] == "worker_attempt.reviewed" and event["target_id"] == result.worker_attempt_id
    )
    assert json.loads(review_event["metadata"])["policy_outcome"] == {
        "kind": "request_changes",
        "owner": "worker_team",
        "retryable": True,
        "reason": "path expansion local review",
    }
    assert approved_paths_for_task(conn, task_id) == ["pkg/helper.py"]
    assert len(team_lead_client.requests) == 1
    review = conn.execute("SELECT reviewer_role FROM reviews WHERE id = ?", (review_id,)).fetchone()
    assert review["reviewer_role"] == "team_lead"
    traces = list_trace_events(conn, task_id=task_id, event_type="path_expansion.decision.recorded")
    assert len(traces) == 1
    assert traces[0]["source"] == "path_expansion.review"
    assert traces[0]["status"] == "approved"
    assert traces[0]["target_type"] == "path_expansion_request"
    assert traces[0]["metadata"]["requested_paths"] == ["pkg/helper.py"]
    assert traces[0]["metadata"]["used_model_review"] is True


def test_worker_subloop_team_lead_model_can_approve_terse_path_expansion_argument(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    content = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "path_expansion_requests": [
                    {
                        "requested_paths": ["pkg/helper.py"],
                        "reason": "needed",
                        "deliverable_ids": ["D1"],
                        "evidence": ["pkg/module.py imports pkg/helper.py for the deliverable implementation"],
                    }
                ],
                "notes": "Blocked until helper path is writable.",
            }
        }
    )
    result = execute_worker_subloop_attempt(
        conn,
        config,
        task_id=task_id,
        client=ToolRequestClient(content),
    )
    team_lead_client = ToolRequestClient(
        json.dumps(
            {
                "decision": "approve",
                "reason": "The evidence connects pkg/helper.py to the assigned deliverable and the request is narrow.",
                "feedback": [],
            }
        )
    )

    review_worker_subloop_attempt(
        conn,
        config,
        attempt_id=result.worker_attempt_id,
        actor="team_lead",
        team_lead_client=team_lead_client,
    )

    assert approved_paths_for_task(conn, task_id) == ["pkg/helper.py"]
    assert len(team_lead_client.requests) == 1
    assert team_lead_client.requests[0].metadata["purpose"] == "path_expansion_argument_review"


def test_path_expansion_without_team_lead_model_requires_operator_review(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    expansion_id = create_path_expansion_request(
        conn,
        config,
        PathExpansionRequestCreate(
            task_id=task_id,
            worker_run_id=run_id,
            requested_paths=["pkg/helper.py"],
            reason="The assigned deliverable requires a helper import because pkg/module.py should delegate reusable behavior.",
            deliverable_ids=["D1"],
            evidence=["pkg/module.py needs a focused helper to keep the change bounded"],
        ),
    )

    reviewed = review_path_expansion_request(conn, config, expansion_id, actor="team_lead")

    assert reviewed["status"] == "operator_required"
    assert reviewed["review_reason"] == "Team lead model review is required to evaluate the path expansion argument."
    assert reviewed["policy_outcome"] == {
        "kind": "needs_operator",
        "owner": "operator",
        "retryable": True,
        "reason": "Team lead model review is required to evaluate the path expansion argument.",
    }
    traces = list_trace_events(conn, task_id=task_id, event_type="path_expansion.decision.recorded")
    assert traces[0]["metadata"]["used_model_review"] is False
    assert traces[0]["metadata"]["policy_outcome"]["kind"] == "needs_operator"


def test_tool_executor_allows_write_to_approved_expanded_path(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    expansion_id = create_path_expansion_request(
        conn,
        config,
        PathExpansionRequestCreate(
            task_id=task_id,
            worker_run_id=run_id,
            requested_paths=["pkg/helper.py"],
            reason="The implementation needs this helper because the assigned deliverable requires reusable behavior.",
            deliverable_ids=["D1"],
            evidence=["helper keeps pkg/module.py focused"],
        ),
    )
    reviewed = review_path_expansion_request(
        conn,
        config,
        expansion_id,
        actor="team_lead",
        team_lead_client=path_expansion_approval_client(),
    )
    assert reviewed["status"] == "approved"
    assert reviewed["policy_outcome"]["kind"] == "accept"
    assert reviewed["policy_outcome"]["owner"] == "worker_team"
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            requesting_agent="worker",
            tool_name="write_file",
            arguments={"path": "pkg/helper.py", "content": "def help():\n    return 1\n"},
            working_directory=".",
            project_id=get_worker_run(conn, run_id)["project_id"],
            task_id=task_id,
        ),
        actor="worker",
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    assert (config.root / "pkg" / "helper.py").read_text(encoding="utf-8") == "def help():\n    return 1\n"


def test_revoked_path_expansion_no_longer_extends_effective_owned_paths(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    expansion_id = create_path_expansion_request(
        conn,
        config,
        PathExpansionRequestCreate(
            task_id=task_id,
            worker_run_id=run_id,
            requested_paths=["pkg/helper.py"],
            reason="The implementation needs this helper because the assigned deliverable requires reusable behavior.",
            deliverable_ids=["D1"],
            evidence=["helper keeps pkg/module.py focused"],
        ),
    )
    assert (
        review_path_expansion_request(
            conn,
            config,
            expansion_id,
            actor="team_lead",
            team_lead_client=path_expansion_approval_client(),
        )["status"]
        == "approved"
    )

    revoked = revoke_path_expansion_request(
        conn,
        config,
        expansion_id,
        actor="operator",
        reason="scope no longer needed after team review",
    )

    assert revoked["status"] == "revoked"
    assert revoked["revoked_at"] is not None
    assert revoked["revocation_reason"] == "scope no longer needed after team review"
    assert revoked["policy_outcome"] == {
        "kind": "hard_block",
        "owner": "operator",
        "retryable": False,
        "reason": "scope no longer needed after team review",
    }
    assert approved_paths_for_task(conn, task_id) == []
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            requesting_agent="worker",
            tool_name="write_file",
            arguments={"path": "pkg/helper.py", "content": "def help():\n    return 1\n"},
            working_directory=".",
            project_id=get_worker_run(conn, run_id)["project_id"],
            task_id=task_id,
        ),
        actor="worker",
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 1
    assert "not in task owned_paths" in result.stderr


def test_successful_team_lead_subloop_expires_approved_path_expansions(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, started_by="orchestrator")
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    expansion_id = create_path_expansion_request(
        conn,
        config,
        PathExpansionRequestCreate(
            task_id=task_id,
            worker_run_id=run_id,
            requested_paths=["pkg/helper.py"],
            reason="The implementation needs this helper because the assigned deliverable requires reusable behavior.",
            deliverable_ids=["D1"],
            evidence=["helper keeps pkg/module.py focused"],
        ),
    )
    assert (
        review_path_expansion_request(
            conn,
            config,
            expansion_id,
            actor="team_lead",
            team_lead_client=path_expansion_approval_client(),
        )["status"]
        == "approved"
    )
    assert approved_paths_for_task(conn, task_id) == ["pkg/helper.py"]

    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="succeeded", actor="team_lead")

    assert approved_paths_for_task(conn, task_id) == []
    row = conn.execute("SELECT status, expired_at, expiration_reason FROM path_expansion_requests WHERE id = ?", (expansion_id,)).fetchone()
    assert row["status"] == "expired"
    assert row["expired_at"] is not None
    assert "worker task completed" in row["expiration_reason"]
    expired = get_path_expansion_request(conn, expansion_id)
    assert expired["policy_outcome"]["kind"] == "accept"
    assert expired["policy_outcome"]["owner"] == "worker_team"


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
    assert "Provide passing test evidence" in retry_client.requests[0].prompt
    assert "subloop_retry" in retry_client.requests[0].prompt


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


def test_worker_subloop_run_async_retries_until_local_success(conn, config):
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
    client = AsyncSequenceClient(
        [incomplete, complete],
        edits=[{"pkg/module.py": "def run():\n    return 'attempt-1'\n"}, {}],
        root=config.root,
    )

    result = asyncio.run(
        run_worker_subloop_until_terminal_async(
            conn,
            config,
            task_id=task_id,
            client=client,
            plan={"summary": "Run async local worker subloop."},
            enforce_tool_loop=False,
        )
    )

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert result.status == "succeeded"
    assert len(result.attempt_results) == 2
    assert len(result.review_ids) == 2
    assert [attempt["status"] for attempt in attempts] == ["retry_requested", "succeeded"]
    assert attempts[0]["metadata"]["execution_mode"] == "async"
    assert get_worker_subloop(conn, result.worker_subloop_id)["status"] == "succeeded"
    assert "Provide passing test evidence" in client.requests[1].prompt
    assert "subloop_retry" in client.requests[1].prompt
    trace_events = list_trace_events(conn, task_id=task_id)
    async_attempt_events = [
        event for event in trace_events if event["source"] == "worker_subloop.async_attempt"
    ]
    assert [event["event_type"] for event in async_attempt_events] == [
        "worker_subloop.attempt.started",
        "worker_subloop.attempt.finished",
        "worker_subloop.attempt.started",
        "worker_subloop.attempt.finished",
    ]
    assert [event["metadata"]["execution_mode"] for event in async_attempt_events] == ["async"] * 4


def test_worker_subloop_attempt_async_runs_supervised_tool_loop(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'async subloop tool'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
            },
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
                "notes": "Async supervised tool completed.",
            },
        }
    )

    result = asyncio.run(
        execute_worker_subloop_attempt_async(
            conn,
            config,
            task_id=task_id,
            client=AsyncSequenceClient([content, final_content]),
            enforce_tool_loop=True,
        )
    )

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert result.attempt_status == "submitted"
    assert attempts[0]["status"] == "submitted"
    assert attempts[0]["metadata"]["changed_files"] == ["pkg/module.py"]
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'async subloop tool'\n"
    tool_request_ids = get_worker_run(conn, result.worker_execution.worker_run_id)["tool_request_ids"]
    tool_traces = [
        trace for trace in list_trace_events(conn, tool_execution_id=tool_request_ids[0]) if trace["event_type"].startswith("tool.execution.")
    ]
    assert [trace["metadata"]["execution_mode"] for trace in tool_traces] == ["async", "async"]


def test_worker_subloop_run_async_supervised_tool_loop_retries_until_success(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    first_tool = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'first async tool'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
            },
        }
    )
    first_final = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["implementation changed"],
                "notes": "First async tool execution completed.",
            },
        }
    )
    second_tool = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'final async tool'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["retry addressed local review"],
            },
        }
    )
    second_final = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["retry addressed local review"],
                "notes": "Second async tool execution completed.",
            },
        }
    )

    result = asyncio.run(
        run_worker_subloop_until_terminal_async(
            conn,
            config,
            task_id=task_id,
            client=AsyncSequenceClient([first_tool, first_final, second_tool, second_final]),
            plan={"summary": "Run async supervised local worker subloop."},
            enforce_tool_loop=True,
        )
    )

    attempts = list_worker_attempts(conn, result.worker_subloop_id)
    assert result.status == "succeeded"
    assert [attempt["status"] for attempt in attempts] == ["retry_requested", "retry_requested", "succeeded"]
    assert len(result.attempt_results) == 3
    assert len(result.review_ids) == 3
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'final async tool'\n"
    trace_events = list_trace_events(conn, task_id=task_id)
    async_attempt_events = [event for event in trace_events if event["source"] == "worker_subloop.async_attempt"]
    assert [event["event_type"] for event in async_attempt_events] == [
        "worker_subloop.attempt.started",
        "worker_subloop.attempt.finished",
        "worker_subloop.attempt.started",
        "worker_subloop.attempt.finished",
        "worker_subloop.attempt.started",
        "worker_subloop.attempt.finished",
    ]
    tool_events = [event for event in trace_events if event["event_type"].startswith("tool.execution.")]
    assert [event["metadata"]["execution_mode"] for event in tool_events] == ["async"] * 4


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


def test_worker_subloop_escalates_success_to_operator_gate(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    complete = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["task is already satisfied"],
            }
        }
    )
    result = run_worker_subloop_until_terminal(
        conn,
        config,
        task_id=task_id,
        client=SequenceClient([complete]),
        enforce_tool_loop=False,
    )

    escalation = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=result.worker_subloop_id)

    assert escalation.status == "succeeded"
    assert escalation.recommended_next_action == "operator_worker_decision"
    assert escalation.recommended_operator_decision == "accept"
    assert escalation.operator_decision_options == ["accept", "request_changes", "reject"]
    assert escalation.worker_run_id == result.attempt_results[-1].worker_execution.worker_run_id
    assert escalation.already_escalated is False
    subloop = get_worker_subloop(conn, result.worker_subloop_id)
    assert subloop["metadata"]["escalation"]["worker_run_id"] == escalation.worker_run_id
    assert "worker_subloop.escalated" in [event["event_type"] for event in list_events(conn)]

    repeated = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=result.worker_subloop_id)

    assert repeated.to_dict() == {**escalation.to_dict(), "already_escalated": True}


def test_worker_subloop_escalates_after_operator_acceptance(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    complete = json.dumps(
        {
            "worker_result": {
                "changed_files": [],
                "tests_run": ["pytest tests/test_workers.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["task is already satisfied"],
            }
        }
    )
    result = run_worker_subloop_until_terminal(
        conn,
        config,
        task_id=task_id,
        client=SequenceClient([complete]),
        enforce_tool_loop=False,
    )
    worker_run_id = result.attempt_results[-1].worker_execution.worker_run_id
    decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(
            worker_run_id=worker_run_id,
            decision="accept",
            actor="operator",
            reason="local review approved before subloop escalation",
        ),
    )

    escalation = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=result.worker_subloop_id)

    assert escalation.status == "succeeded"
    assert escalation.worker_run_id == worker_run_id
    assert escalation.recommended_operator_decision == "accept"


def test_worker_subloop_escalates_failed_attempt_limit_to_operator_gate(conn, config):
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
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=1)
    result = run_worker_subloop_until_terminal(
        conn,
        config,
        worker_subloop_id=subloop_id,
        client=SequenceClient([incomplete], edits=[{"pkg/module.py": "def run():\n    return 'attempt'\n"}], root=config.root),
        metadata={"source": "limit-test"},
        enforce_tool_loop=False,
    )

    escalation = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=result.worker_subloop_id)

    assert escalation.status == "failed"
    assert escalation.recommended_next_action == "operator_worker_decision"
    assert escalation.recommended_operator_decision == "request_changes"
    assert escalation.operator_decision_options == ["request_changes", "reject"]


def test_worker_subloop_escalates_blocked_terminal_state(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=["missing approved dependency"],
            acceptance_criteria_coverage=["worker identified the blocker"],
        ),
        actor="worker",
    )
    review_id = create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="block",
            findings=["dependency is unavailable"],
            required_changes=["approve or replace dependency"],
        ),
    )
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    attempt_id = record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=run_id, status="blocked")
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=attempt_id,
        status="blocked",
        review_id=review_id,
        critique="approve or replace dependency",
    )
    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="blocked")

    escalation = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=subloop_id)

    assert escalation.status == "blocked"
    assert escalation.summary == "Subloop ended on a blocker; operator should decide whether to repair scope/tooling or reject."
    assert escalation.recommended_operator_decision == "request_changes"


def test_worker_subloop_escalates_needs_operator_terminal_state(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            tests_run=["pytest tests/test_worker_subloops.py"],
            test_status="passed",
            acceptance_criteria_coverage=["operator approval is required"],
        ),
        actor="worker",
    )
    review_id = create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="needs_human",
            findings=["permission decision is required"],
        ),
    )
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    attempt_id = record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=run_id, status="blocked")
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=attempt_id,
        status="blocked",
        review_id=review_id,
        critique="permission decision is required",
    )
    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="needs_operator")

    escalation = escalate_worker_subloop_terminal(conn, config, worker_subloop_id=subloop_id)

    assert escalation.status == "needs_operator"
    assert escalation.recommended_next_action == "operator_intervention"
    assert escalation.summary == "Subloop requires operator intervention before further execution."


def test_worker_subloop_escalation_rejects_nonterminal_or_unreviewed_state(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)

    with pytest.raises(ValueError, match="not terminal"):
        escalate_worker_subloop_terminal(conn, config, worker_subloop_id=subloop_id)

    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="failed")
    with pytest.raises(ValueError, match="requires at least one attempt"):
        escalate_worker_subloop_terminal(conn, config, worker_subloop_id=subloop_id)

    other_subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    record_worker_attempt(conn, config, worker_subloop_id=other_subloop_id, worker_run_id=run_id, status="submitted")
    complete_worker_subloop(conn, config, worker_subloop_id=other_subloop_id, status="succeeded")
    with pytest.raises(ValueError, match="final worker run status reviewed or accepted"):
        escalate_worker_subloop_terminal(conn, config, worker_subloop_id=other_subloop_id)

    with pytest.raises(ValueError, match="worker subloop not found"):
        escalate_worker_subloop_terminal(conn, config, worker_subloop_id="missing")

    with pytest.raises(ValueError, match="invalid terminal"):
        complete_worker_subloop(conn, config, worker_subloop_id=other_subloop_id, status="running")

    with pytest.raises(ValueError, match="worker subloop not found"):
        complete_worker_subloop(conn, config, worker_subloop_id="missing", status="failed")


def test_worker_subloop_creation_validation(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)

    with pytest.raises(ValueError, match="max_attempts must be at least 1"):
        create_worker_subloop(conn, config, task_id=task_id, max_attempts=0)

    with pytest.raises(ValueError, match="task not found"):
        create_worker_subloop(conn, config, task_id="missing")


def test_worker_subloop_attempt_limit_can_be_extended_while_active(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=3)

    updated = extend_worker_subloop_attempt_limit(
        conn,
        config,
        worker_subloop_id=subloop_id,
        max_attempts=5,
        actor="operator",
    )

    assert updated["max_attempts"] == 5
    assert get_worker_subloop(conn, subloop_id)["max_attempts"] == 5
    event = next(event for event in list_events(conn) if event["event_type"] == "worker_subloop.max_attempts_extended")
    assert event["target_id"] == subloop_id
    assert json.loads(event["metadata"])["previous_max_attempts"] == 3


def test_worker_subloop_attempt_limit_extension_rejects_lower_or_terminal_subloops(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=3)

    with pytest.raises(ValueError, match="greater than current value 3"):
        extend_worker_subloop_attempt_limit(conn, config, worker_subloop_id=subloop_id, max_attempts=3)

    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="failed")
    with pytest.raises(ValueError, match="can only be extended while active"):
        extend_worker_subloop_attempt_limit(conn, config, worker_subloop_id=subloop_id, max_attempts=4)
