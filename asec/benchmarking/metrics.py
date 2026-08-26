"""Project-level execution and accepted-change benchmark aggregation.

This module reports observed values from monitoring and worker records. It does
not execute commands, set quality gates, or decide whether work is acceptable.
Those policies remain owned by review and control-plane services.
"""

from __future__ import annotations

from statistics import mean
from typing import Any

from asec.monitoring.change_costs import list_accepted_change_costs
from asec.storage.types import DatabaseConnection
from asec.worker.storage.repositories.workers import list_worker_runs


def get_project_benchmark_snapshot(
    conn: DatabaseConnection,
    config: Any,
    *,
    project_id: str | None = None,
) -> dict[str, Any]:
    clauses = ["project_id = ?"] if project_id is not None else []
    params = [project_id] if project_id is not None else []
    runs = list_worker_runs(conn, clauses=clauses, params=params)
    changes = list_accepted_change_costs(conn, config, project_id=project_id, include_no_change=True)
    accepted_changes = [item for item in changes if item["change_kind"] == "code_change"]
    return {
        "project_id": project_id,
        "worker_runs": _run_counts(runs),
        "accepted_changes": _change_metrics(changes, accepted_changes),
        "measurement": {
            "source": "persisted_worker_runs_and_accepted_change_costs",
            "status": "observed",
            "benchmark_history": "not_persisted",
        },
    }


def _run_counts(runs: list[Any]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for run in runs:
        status = str(run["status"])
        counts[status] = counts.get(status, 0) + 1
    return {"total": len(runs), "by_status": dict(sorted(counts.items()))}


def _change_metrics(changes: list[dict[str, Any]], code_changes: list[dict[str, Any]]) -> dict[str, Any]:
    def total(key: str) -> int:
        return sum(int(item[key] or 0) for item in changes if item[key] is not None)

    durations = [item["time_to_accept_ms"] for item in changes if item["time_to_accept_ms"] is not None]
    return {
        "accepted_runs": len(changes),
        "code_changes": len(code_changes),
        "no_code_change_or_missing_evidence": len(changes) - len(code_changes),
        "total_tokens": total("total_tokens_to_accept"),
        "model_calls": total("model_calls_to_accept"),
        "tool_executions": total("tool_executions_to_accept"),
        "diff_lines_added": total("diff_lines_added"),
        "diff_lines_deleted": total("diff_lines_deleted"),
        "average_time_to_accept_ms": round(mean(durations)) if durations else None,
    }
