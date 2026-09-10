from __future__ import annotations

from asec.benchmarking import metrics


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

    snapshot = metrics.get_project_benchmark_snapshot(object(), config, project_id="project-1")

    assert snapshot["worker_runs"] == {"total": 2, "by_status": {"accepted": 1, "failed": 1}}
    assert snapshot["project_activity"] == {
        "model_calls": 4,
        "prompt_tokens": 40,
        "completion_tokens": 5,
        "total_tokens": 45,
        "model_duration_ms": 1200,
        "tool_executions": 6,
        "tool_duration_ms": 700,
    }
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
