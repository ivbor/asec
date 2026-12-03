from __future__ import annotations

import pytest

from asec.benchmarking import metrics
from asec.benchmarking.brief_audit import build_brief_audit_prompt, normalize_brief_audit, summarize_brief_audits


def test_brief_audit_normalizes_only_published_criteria():
    fixture = {"task": "Build a durable service", "acceptance_criteria": ["persists records", "has a CLI"]}
    prompt = build_brief_audit_prompt(fixture)
    assert "Build a durable service" in prompt
    audit = normalize_brief_audit(
        {
            "score": 67, "verdict": "substantial_partial", "confidence": 0.8,
            "requirements": [
                {"requirement_index": 1, "status": "complete", "evidence": ["app/store.py"], "reason": "writes JSON"},
                {"requirement_index": 2, "status": "not_verifiable", "evidence": [], "reason": "not inspected"},
            ],
            "critical_gaps": ["CLI absent"],
        },
        criteria=fixture["acceptance_criteria"],
    )
    assert audit["requirements"] == [
        {"name": "persists records", "status": "complete", "evidence": ["app/store.py"], "reason": "writes JSON"},
        {"name": "has a CLI", "status": "not_verifiable", "evidence": [], "reason": "not inspected"},
    ]
    summary = summarize_brief_audits([{"brief_audit": audit}])
    assert summary["average_score"] == 67.0
    assert summary["requirement_statuses"] == {"complete": 1, "not_verifiable": 1}


def test_brief_audit_rejects_a_response_that_skips_a_published_criterion():
    with pytest.raises(ValueError, match="assess every published criterion"):
        normalize_brief_audit(
            {
                "score": 100, "verdict": "complete", "confidence": 1,
                "requirements": [
                    {"requirement_index": 1, "status": "complete", "evidence": ["store.py"], "reason": "implemented"},
                ],
                "critical_gaps": [],
            },
            criteria=["persistence", "CLI"],
        )
from asec.control.models import ProjectCreate
from asec.control.projects import create_project
from asec.model_clients.invocations import create_model_invocation_result
from asec.model_clients.models import ModelInvocationResultCreate


def test_benchmark_snapshot_aggregates_runs_and_changes(monkeypatch, config):
    monkeypatch.setattr(metrics, "list_worker_runs", lambda conn, clauses, params: [{"status": "accepted"}, {"status": "failed"}])
    monkeypatch.setattr(
        metrics,
        "_project_activity_metrics",
        lambda conn, project_id: {
            "model_calls": 4,
            "prompt_tokens": 40,
            "completion_tokens": 5,
            "total_tokens": 45,
            "model_duration_ms": 1200,
            "worker_rounds": {
                "round_count": 0,
                "worker_run_count": 0,
                "total_tokens": 0,
                "average_round_tokens": None,
                "max_round_tokens": 0,
                "total_duration_ms": 0,
                "rounds": [],
                "by_worker_run": [],
            },
            "tool_executions": 6,
            "tool_duration_ms": 700,
        },
    )
    monkeypatch.setattr(
        metrics,
        "list_accepted_change_costs",
        lambda conn, config, project_id, include_no_change: [
            {
                "change_kind": "code_change",
                "total_tokens_to_accept": 20,
                "model_calls_to_accept": 2,
                "tool_executions_to_accept": 3,
                "diff_lines_added": 4,
                "diff_lines_deleted": 1,
                "time_to_accept_ms": 100,
                "model_tokens_by_phase": {"worker_initial": 12, "worker_tool_round": 8},
            },
            {
                "change_kind": "no_code_change_or_missing_evidence",
                "total_tokens_to_accept": 5,
                "model_calls_to_accept": 1,
                "tool_executions_to_accept": 0,
                "diff_lines_added": None,
                "diff_lines_deleted": None,
                "time_to_accept_ms": 300,
                "model_tokens_by_phase": {"decomposition": 5},
            },
        ],
    )
    monkeypatch.setattr(
        metrics,
        "get_model_selection_calibration_report",
        lambda conn, project_id: {
            "invocation_count": 0,
            "selection_record_count": 0,
            "coverage": None,
            "by_tier": {},
            "by_effort": {},
            "by_model": {},
            "records": [],
            "measurement": {
                "source": "model_invocation_results.metadata",
                "status": "no_selection_metadata",
            },
        },
    )

    snapshot = metrics.get_project_benchmark_snapshot(object(), config, project_id="project-1")

    assert snapshot["worker_runs"] == {"total": 2, "by_status": {"accepted": 1, "failed": 1}}
    assert snapshot["project_activity"] == {
        "model_calls": 4,
        "prompt_tokens": 40,
        "completion_tokens": 5,
        "total_tokens": 45,
        "model_duration_ms": 1200,
        "worker_rounds": {
            "round_count": 0,
            "worker_run_count": 0,
            "total_tokens": 0,
            "average_round_tokens": None,
            "max_round_tokens": 0,
            "total_duration_ms": 0,
            "rounds": [],
            "by_worker_run": [],
        },
        "tool_executions": 6,
        "tool_duration_ms": 700,
    }
    assert snapshot["model_selection_calibration"]["measurement"]["status"] == "no_selection_metadata"
    assert snapshot["accepted_changes"] == {
        "accepted_runs": 2,
        "code_changes": 1,
        "no_code_change_or_missing_evidence": 1,
        "total_tokens": 25,
        "model_calls": 3,
        "tool_executions": 3,
        "diff_lines_added": 4,
        "diff_lines_deleted": 1,
        "model_tokens_by_phase": {"decomposition": 5, "worker_initial": 12, "worker_tool_round": 8},
        "average_time_to_accept_ms": 200,
    }


def test_model_selection_calibration_report_buckets_selection_outcomes(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Calibration project", "Measure model choices", "."))
    other_project_id = create_project(conn, config, ProjectCreate("Other project", "Ignore this one", "."))
    for invocation in [
        ModelInvocationResultCreate(
            project_id=project_id,
            role="general_software_engineer",
            model="fast-model",
            exit_code=0,
            error_class="none",
            retryable=False,
            resolution_strategy="continue",
            token_usage={"prompt_tokens": 8, "completion_tokens": 2, "total_tokens": 10},
            duration_ms=100,
            metadata={
                "model_tier": "fast",
                "reasoning_effort": "low",
                "selected_model": "fast-model",
                "model_selection_confidence": "0.70",
                "model_selection_score": "0",
                "model_selection_reasons": "small-task signals: docs",
            },
        ),
        ModelInvocationResultCreate(
            project_id=project_id,
            role="general_software_engineer",
            model="deep-model",
            exit_code=1,
            error_class="timeout",
            retryable=True,
            resolution_strategy="retry_same_task",
            token_usage={"prompt_tokens": 50, "completion_tokens": 25, "total_tokens": 75},
            duration_ms=900,
            metadata={
                "model_tier": "deep",
                "reasoning_effort": "high",
                "selected_model": "deep-model",
                "model_selection_confidence": "0.88",
                "model_selection_score": "7",
                "model_selection_reasons": "high-complexity signals: architecture",
            },
        ),
        ModelInvocationResultCreate(
            project_id=project_id,
            role="pm",
            model="legacy-model",
            exit_code=0,
            error_class="none",
            retryable=False,
            resolution_strategy="continue",
            token_usage={"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            duration_ms=50,
            metadata={},
        ),
        ModelInvocationResultCreate(
            project_id=other_project_id,
            role="general_software_engineer",
            model="deep-model",
            exit_code=0,
            error_class="none",
            retryable=False,
            resolution_strategy="continue",
            token_usage={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            duration_ms=200,
            metadata={"model_tier": "deep", "reasoning_effort": "high"},
        ),
    ]:
        create_model_invocation_result(conn, config, invocation)

    report = metrics.get_model_selection_calibration_report(conn, project_id=project_id)

    assert report["invocation_count"] == 3
    assert report["selection_record_count"] == 2
    assert report["coverage"] == 0.6667
    assert report["by_tier"]["fast"] == {
        "invocations": 1,
        "failed": 0,
        "retryable": 0,
        "failure_rate": 0.0,
        "total_tokens": 10,
        "average_tokens": 10,
        "max_tokens": 10,
        "total_duration_ms": 100,
        "average_duration_ms": 100,
    }
    assert report["by_tier"]["deep"]["failed"] == 1
    assert report["by_tier"]["deep"]["retryable"] == 1
    assert report["by_effort"]["high"]["average_tokens"] == 75
    assert report["by_model"]["deep-model"]["failure_rate"] == 1.0
    assert report["records"][1]["selection_score"] == 7
    assert report["measurement"]["status"] == "observed"


def test_task_benchmark_summary_aggregates_e2e_records():
    summary = metrics.summarize_task_benchmark(
        [
            {
                "kind": "bugfix",
                "passed": True,
                "duration_ms": 100,
                "model_invocations": 2,
                "tool_requests": 3,
                "changed_files": ["pkg/a.py"],
            },
            {
                "kind": "upgrade",
                "passed": False,
                "duration_ms": 300,
                "model_invocations": 1,
                "tool_requests": 2,
                "changed_files": ["pkg/b.py", "pkg/c.py"],
            },
        ]
    )

    assert summary["task_count"] == 2
    assert summary["passed"] == 1
    assert summary["failed"] == 1
    assert summary["pass_rate"] == 0.5
    assert summary["by_kind"] == {
        "bugfix": {"total": 1, "passed": 1, "failed": 0},
        "upgrade": {"total": 1, "passed": 0, "failed": 1},
    }
    assert summary["totals"] == {"model_invocations": 3, "tool_requests": 5, "changed_files": 3}
    assert summary["duration_ms"] == {"min": 100, "max": 300, "average": 200}


def test_task_calibration_reports_observed_ranges_only_after_three_successful_trials():
    calibration = metrics.summarize_task_calibration(
        [
            {"fixture_id": "migration", "passed": True, "tokens": 40, "duration_ms": 400},
            {"fixture_id": "migration", "passed": True, "tokens": 20, "duration_ms": 200},
            {"fixture_id": "migration", "passed": True, "tokens": 30, "duration_ms": 300},
            {"fixture_id": "incident", "passed": True, "tokens": 100, "duration_ms": 1000},
        ]
    )

    assert calibration["fixtures"] == {
        "incident": {
            "trials": 1,
            "passed": 1,
            "status": "insufficient_trials",
            "tokens": {"min": 100, "median": 100, "max": 100},
            "duration_ms": {"min": 1000, "median": 1000, "max": 1000},
        },
        "migration": {
            "trials": 3,
            "passed": 3,
            "status": "ready_for_comparison",
            "tokens": {"min": 20, "median": 30, "max": 40},
            "duration_ms": {"min": 200, "median": 300, "max": 400},
        },
    }
    assert calibration["measurement"]["status"] == "observed"


def test_project_activity_metrics_reports_worker_rounds(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Benchmark project", "Measure worker rounds", "."))
    other_project_id = create_project(conn, config, ProjectCreate("Other project", "Ignore this one", "."))
    for invocation in [
        ModelInvocationResultCreate(
            project_id=project_id,
            role="general_software_engineer",
            exit_code=0,
            error_class="none",
            retryable=False,
            resolution_strategy="continue",
            token_usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            duration_ms=100,
            metadata={"worker_run_id": "worker-1", "tool_round": 1},
        ),
        ModelInvocationResultCreate(
            project_id=project_id,
            role="general_software_engineer",
            exit_code=0,
            error_class="none",
            retryable=False,
            resolution_strategy="continue",
            token_usage={"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
            duration_ms=200,
            metadata={"worker_run_id": "worker-1", "tool_round": "2"},
        ),
        ModelInvocationResultCreate(
            project_id=other_project_id,
            role="general_software_engineer",
            exit_code=0,
            error_class="none",
            retryable=False,
            resolution_strategy="continue",
            token_usage={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            duration_ms=300,
            metadata={"worker_run_id": "worker-2", "tool_round": 1},
        ),
    ]:
        create_model_invocation_result(conn, config, invocation)

    activity = metrics._project_activity_metrics(conn, project_id=project_id)

    assert activity["model_calls"] == 2
    assert activity["total_tokens"] == 45
    assert activity["worker_rounds"] == {
        "round_count": 2,
        "worker_run_count": 1,
        "total_tokens": 45,
        "average_round_tokens": 22,
        "max_round_tokens": 30,
        "total_duration_ms": 300,
        "rounds": [
            {
                "role": "general_software_engineer",
                "worker_run_id": "worker-1",
                "tool_round": 1,
                "tokens": 15,
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "duration_ms": 100,
                "created_at": activity["worker_rounds"]["rounds"][0]["created_at"],
            },
            {
                "role": "general_software_engineer",
                "worker_run_id": "worker-1",
                "tool_round": 2,
                "tokens": 30,
                "prompt_tokens": 20,
                "completion_tokens": 10,
                "duration_ms": 200,
                "created_at": activity["worker_rounds"]["rounds"][1]["created_at"],
            },
        ],
        "by_worker_run": [
            {
                "worker_run_id": "worker-1",
                "round_count": 2,
                "tokens": 45,
                "duration_ms": 300,
                "max_round_tokens": 30,
            }
        ],
    }


def test_phase_token_budget_evaluation_flags_worker_regression():
    evaluation = metrics.evaluate_phase_token_budgets(
        {
            "accepted_changes": {
                "model_tokens_by_phase": {
                    "worker_initial": 12_000,
                    "worker_tool_round": 31_000,
                }
            }
        },
        {
            "worker_initial": {"warning": 20_000, "fail": 40_000},
            "worker_tool_round": {"warning": 25_000, "fail": 30_000},
        },
    )

    assert evaluation == {
        "status": "fail",
        "phases": {
            "worker_initial": {"tokens": 12000, "warning": 20000, "fail": 40000, "status": "pass"},
            "worker_tool_round": {"tokens": 31000, "warning": 25000, "fail": 30000, "status": "fail"},
        },
    }
