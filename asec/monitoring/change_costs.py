"""Cost reporting for accepted worker changes.

An accepted worker run is the reporting unit. A task can therefore have more
than one row when multiple attempts were accepted as separate changes.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from .artifacts import try_read_artifact
from .storage.repositories.artifacts import get_artifact
from ..model_clients.invocations import get_model_invocation_result
from ..model_clients.token_usage import estimate_token_usage
from ..runtime.config import Config
from ..tools.storage.repositories.tools import get_tool_result
from ..worker.storage.repositories.workers import get_task, list_worker_runs


def list_accepted_change_costs(
    conn: Any,
    config: Config,
    *,
    project_id: str | None = None,
    include_no_change: bool = False,
) -> list[dict[str, Any]]:
    """Return token and tool cost data for every accepted worker run."""
    clauses = ["status = ?"]
    params: list[str] = ["accepted"]
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)

    rows = list_worker_runs(conn, clauses=clauses, params=params)
    reports = [_accepted_change_cost(conn, config, row) for row in rows]
    if include_no_change:
        return reports
    return [report for report in reports if report["change_kind"] == "code_change"]


def _accepted_change_cost(conn: Any, config: Config, worker_run: Any) -> dict[str, Any]:
    accepted_activity = _run_activity_cost(conn, worker_run)
    previous_runs = list_worker_runs(
        conn,
        clauses=["task_id = ?", "attempt_number <= ?"],
        params=[worker_run["task_id"], str(worker_run["attempt_number"])],
    )
    cumulative_activity = _cumulative_activity_cost(conn, previous_runs)
    warnings: list[str] = []
    warnings.extend(accepted_activity.pop("warnings"))
    warnings.extend(cumulative_activity.pop("warnings"))

    result_payload = _result_payload(conn, config, worker_run["result_ref"])
    if result_payload is None:
        warnings.append("missing worker result artifact")
    changed_files = _changed_files(result_payload)
    diff_metrics = _diff_metrics(conn, config, result_payload)
    task = get_task(conn, worker_run["task_id"])
    return {
        "accepted_change_id": worker_run["id"],
        "task_id": worker_run["task_id"],
        "task_title": task["title"] if task is not None else None,
        "attempt_number": worker_run["attempt_number"],
        "accepted_at": worker_run["completed_at"],
        "changed_files": changed_files,
        "change_kind": "code_change" if changed_files else "no_code_change_or_missing_evidence",
        "model_calls": accepted_activity["model_calls"],
        "prompt_tokens": accepted_activity["prompt_tokens"],
        "completion_tokens": accepted_activity["completion_tokens"],
        "total_tokens": accepted_activity["total_tokens"],
        "model_duration_ms": accepted_activity["model_duration_ms"],
        "tool_executions": accepted_activity["tool_executions"],
        "tool_duration_ms": accepted_activity["tool_duration_ms"],
        "model_tokens_by_phase": accepted_activity["model_tokens_by_phase"],
        "time_to_accept_ms": _time_to_accept_ms(previous_runs, worker_run),
        "total_tokens_to_accept": cumulative_activity["total_tokens"],
        "model_calls_to_accept": cumulative_activity["model_calls"],
        "model_duration_to_accept_ms": cumulative_activity["model_duration_ms"],
        "tool_executions_to_accept": cumulative_activity["tool_executions"],
        "tool_duration_to_accept_ms": cumulative_activity["tool_duration_ms"],
        **diff_metrics,
        "attribution_warnings": sorted(set(warnings)),
    }


def _run_activity_cost(conn: Any, worker_run: Any) -> dict[str, Any]:
    invocation_ids = _json_list(worker_run["model_invocation_ids"])
    tool_request_ids = _json_list(worker_run["tool_request_ids"])
    result = {
        "model_calls": len(invocation_ids),
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "model_duration_ms": 0,
        "tool_executions": len(tool_request_ids),
        "tool_duration_ms": 0,
        "model_tokens_by_phase": {},
        "warnings": [],
    }
    for invocation_id in invocation_ids:
        invocation = get_model_invocation_result(conn, invocation_id)
        if invocation is None or not invocation["token_usage"]:
            result["warnings"].append(f"missing model usage: {invocation_id}")
        else:
            usage = json.loads(invocation["token_usage"])
            prompt_tokens = int(usage.get("prompt_tokens", usage.get("input_tokens", 0)))
            completion_tokens = int(usage.get("completion_tokens", usage.get("output_tokens", 0)))
            total_tokens = int(usage.get("total_tokens", prompt_tokens + completion_tokens))
            result["prompt_tokens"] += prompt_tokens
            result["completion_tokens"] += completion_tokens
            result["total_tokens"] += total_tokens
            phase = _model_invocation_phase(invocation)
            result["model_tokens_by_phase"][phase] = result["model_tokens_by_phase"].get(phase, 0) + total_tokens
        duration_ms = _row_value(invocation, "duration_ms")
        if duration_ms is not None:
            result["model_duration_ms"] += int(duration_ms)
    for request_id in tool_request_ids:
        tool = get_tool_result(conn, request_id)
        if tool is None:
            result["warnings"].append(f"missing tool result: {request_id}")
        else:
            result["tool_duration_ms"] += int(tool["duration_ms"] or 0)
    return result


def _cumulative_activity_cost(conn: Any, worker_runs: list[Any]) -> dict[str, Any]:
    result = {
        "model_calls": 0,
        "total_tokens": 0,
        "model_duration_ms": 0,
        "tool_executions": 0,
        "tool_duration_ms": 0,
        "warnings": [],
    }
    for worker_run in worker_runs:
        activity = _run_activity_cost(conn, worker_run)
        for key in ("model_calls", "total_tokens", "model_duration_ms", "tool_executions", "tool_duration_ms"):
            result[key] += activity[key]
        result["warnings"].extend(activity["warnings"])
    return result


def _time_to_accept_ms(worker_runs: list[Any], accepted_run: Any) -> int | None:
    starts = [_row_value(run, "started_at") for run in worker_runs]
    starts = [value for value in starts if value]
    completed = _row_value(accepted_run, "completed_at")
    if not starts or not completed:
        return None
    try:
        start = min(datetime.fromisoformat(value) for value in starts)
        end = datetime.fromisoformat(completed)
    except ValueError:
        return None
    return max(0, round((end - start).total_seconds() * 1000))


def _row_value(row: Any, key: str) -> Any:
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


def _result_payload(conn: Any, config: Config, result_ref: str | None) -> dict[str, Any] | None:
    if result_ref is None:
        return None
    artifact = get_artifact(conn, result_ref)
    if artifact is None:
        return None
    result = try_read_artifact(config, artifact["content_ref"])
    if not result.available or result.content is None:
        return None
    try:
        payload = json.loads(result.content)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _diff_metrics(conn: Any, config: Config, payload: dict[str, Any] | None) -> dict[str, Any]:
    if payload is None or not payload.get("diff_ref"):
        return {
            "diff_lines_added": None,
            "diff_lines_deleted": None,
            "diff_tokens": None,
            "diff_metrics_status": "unavailable_no_diff_artifact",
        }
    artifact = get_artifact(conn, payload["diff_ref"])
    if artifact is None:
        return {
            "diff_lines_added": None,
            "diff_lines_deleted": None,
            "diff_tokens": None,
            "diff_metrics_status": "unavailable_missing_diff_artifact",
        }
    content = try_read_artifact(config, artifact["content_ref"])
    if not content.available or content.content is None:
        return {
            "diff_lines_added": None,
            "diff_lines_deleted": None,
            "diff_tokens": None,
            "diff_metrics_status": "unavailable_missing_diff_file",
        }
    lines = content.content.splitlines()
    added = sum(1 for line in lines if line.startswith("+") and not line.startswith("+++"))
    deleted = sum(1 for line in lines if line.startswith("-") and not line.startswith("---"))
    return {
        "diff_lines_added": added,
        "diff_lines_deleted": deleted,
        "diff_tokens": estimate_token_usage("", content.content)["completion_tokens"],
        "diff_metrics_status": "captured",
    }


def _changed_files(payload: dict[str, Any] | None) -> list[str]:
    if payload is None:
        return []
    raw = payload.get("changed_files", [])
    return sorted({path for path in raw if isinstance(path, str)}) if isinstance(raw, list) else []


def _model_invocation_phase(invocation: Any) -> str:
    metadata = {}
    try:
        metadata = json.loads(invocation["metadata"] or "{}")
    except (TypeError, json.JSONDecodeError, KeyError, IndexError):
        metadata = {}
    operation = str(metadata.get("operation") or "")
    if operation in {"decompose_worker_team_task", "decompose_worker_team_package", "replan_worker_team"}:
        return "decomposition"
    if operation:
        return operation
    if metadata.get("worker_run_id"):
        tool_round = metadata.get("tool_round")
        return "worker_initial" if tool_round in {None, "", "None", "1", 1} else "worker_tool_round"
    role = str(_row_value(invocation, "role") or "")
    if role == "team_lead":
        return "team_lead"
    if role:
        return role
    return "unknown"


def _json_list(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return []
    return [item for item in parsed if isinstance(item, str)] if isinstance(parsed, list) else []
