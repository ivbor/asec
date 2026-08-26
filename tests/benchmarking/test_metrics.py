from __future__ import annotations

from asec.benchmarking import metrics


def test_benchmark_snapshot_aggregates_runs_and_changes(monkeypatch, config):
    monkeypatch.setattr(metrics, "list_worker_runs", lambda conn, clauses, params: [{"status": "accepted"}, {"status": "failed"}])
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
            },
            {
                "change_kind": "no_code_change_or_missing_evidence",
                "total_tokens_to_accept": 5,
                "model_calls_to_accept": 1,
                "tool_executions_to_accept": 0,
                "diff_lines_added": None,
                "diff_lines_deleted": None,
                "time_to_accept_ms": 300,
            },
        ],
    )

    snapshot = metrics.get_project_benchmark_snapshot(object(), config, project_id="project-1")

    assert snapshot["worker_runs"] == {"total": 2, "by_status": {"accepted": 1, "failed": 1}}
    assert snapshot["accepted_changes"] == {
        "accepted_runs": 2,
        "code_changes": 1,
        "no_code_change_or_missing_evidence": 1,
        "total_tokens": 25,
        "model_calls": 3,
        "tool_executions": 3,
        "diff_lines_added": 4,
        "diff_lines_deleted": 1,
        "average_time_to_accept_ms": 200,
    }
