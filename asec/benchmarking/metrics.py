"""Project-level execution and accepted-change benchmark aggregation.

This module reports observed values from monitoring and worker records. It does
not execute commands, set quality gates, or decide whether work is acceptable.
Those policies remain owned by review and control-plane services.
"""

from __future__ import annotations

import json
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
        "project_activity": _project_activity_metrics(conn, project_id=project_id),
        "accepted_changes": _change_metrics(changes, accepted_changes),
        "measurement": {
            "source": "persisted_worker_runs_and_accepted_change_costs",
            "status": "observed",
            "benchmark_history": "not_persisted",
        },
    }


def summarize_task_benchmark(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate deterministic task benchmark records into stable counters."""
    passed = sum(1 for record in records if record.get("passed") is True)
    failed = len(records) - passed
    return {
        "task_count": len(records),
        "passed": passed,
        "failed": failed,
        "pass_rate": round(passed / len(records), 4) if records else None,
        "by_kind": _task_counts_by_kind(records),
        "totals": {
            "model_invocations": _sum_record_int(records, "model_invocations"),
            "tool_requests": _sum_record_int(records, "tool_requests"),
            "changed_files": sum(len(record.get("changed_files") or []) for record in records),
        },
        "duration_ms": _duration_metrics(records),
        "measurement": {
            "source": "deterministic_task_records",
            "status": "observed",
        },
    }


def evaluate_phase_token_budgets(
    snapshot: dict[str, Any],
    budgets: dict[str, dict[str, int]],
) -> dict[str, Any]:
    """Evaluate token budgets for accepted-change phase totals."""
    phases = snapshot.get("accepted_changes", {}).get("model_tokens_by_phase", {})
    phases = phases if isinstance(phases, dict) else {}
    evaluations = {}
    worst_status = "pass"
    for phase, limits in sorted(budgets.items()):
        value = int(phases.get(phase, 0) or 0)
        warning = int(limits.get("warning", 0) or 0)
        fail = int(limits.get("fail", 0) or 0)
        status = "pass"
        if fail and value > fail:
            status = "fail"
        elif warning and value > warning:
            status = "warn"
        if status == "fail" or (status == "warn" and worst_status == "pass"):
            worst_status = status
        evaluations[phase] = {
            "tokens": value,
            "warning": warning or None,
            "fail": fail or None,
            "status": status,
        }
    return {
        "status": worst_status,
        "phases": evaluations,
    }


def _run_counts(runs: list[Any]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for run in runs:
        status = str(run["status"])
        counts[status] = counts.get(status, 0) + 1
    return {"total": len(runs), "by_status": dict(sorted(counts.items()))}


def _row_value(row: Any, key: str) -> Any:
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


def _project_activity_metrics(conn: DatabaseConnection, *, project_id: str | None) -> dict[str, Any]:
    clauses = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    invocations = conn.execute(
        "SELECT token_usage, duration_ms FROM model_invocation_results" + where,
        params,
    ).fetchall()
    tool_results = conn.execute(
        "SELECT duration_ms FROM tool_results"
        + (
            " WHERE tool_request_id IN (SELECT id FROM tool_requests WHERE project_id = ?)"
            if project_id is not None
            else ""
        ),
        params,
    ).fetchall()
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0
    model_duration_ms = 0
    for invocation in invocations:
        try:
            usage = json.loads(invocation["token_usage"] or "{}")
        except (TypeError, json.JSONDecodeError, KeyError, IndexError):
            usage = {}
        prompt = int(usage.get("prompt_tokens", usage.get("input_tokens", 0)) or 0)
        completion = int(usage.get("completion_tokens", usage.get("output_tokens", 0)) or 0)
        prompt_tokens += prompt
        completion_tokens += completion
        total_tokens += int(usage.get("total_tokens", prompt + completion) or 0)
        model_duration_ms += int(_row_value(invocation, "duration_ms") or 0)
    return {
        "model_calls": len(invocations),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "model_duration_ms": model_duration_ms,
        "tool_executions": len(tool_results),
        "tool_duration_ms": sum(int(_row_value(row, "duration_ms") or 0) for row in tool_results),
    }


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
        "model_tokens_by_phase": _phase_totals(changes, "model_tokens_by_phase"),
        "average_time_to_accept_ms": round(mean(durations)) if durations else None,
    }


def _phase_totals(changes: list[dict[str, Any]], key: str) -> dict[str, int]:
    totals: dict[str, int] = {}
    for item in changes:
        phases = item.get(key)
        if not isinstance(phases, dict):
            continue
        for phase, value in phases.items():
            totals[str(phase)] = totals.get(str(phase), 0) + int(value or 0)
    return dict(sorted(totals.items()))


def _task_counts_by_kind(records: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}
    for record in records:
        kind = str(record.get("kind") or "unknown")
        bucket = counts.setdefault(kind, {"total": 0, "passed": 0, "failed": 0})
        bucket["total"] += 1
        if record.get("passed") is True:
            bucket["passed"] += 1
        else:
            bucket["failed"] += 1
    return dict(sorted(counts.items()))


def _sum_record_int(records: list[dict[str, Any]], key: str) -> int:
    return sum(int(record.get(key) or 0) for record in records)


def _duration_metrics(records: list[dict[str, Any]]) -> dict[str, int | None]:
    durations = [int(record["duration_ms"]) for record in records if record.get("duration_ms") is not None]
    return {
        "min": min(durations) if durations else None,
        "max": max(durations) if durations else None,
        "average": round(mean(durations)) if durations else None,
    }
