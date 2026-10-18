"""Payload loading and scope checks for worker execution."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from ..runtime.config import Config
from ..tools.allowlist import test_command_permanent_denial_reason
from .storage.repositories import worker_execution as worker_execution_repo
from .validation_obligations import task_validation_obligations


def task_payload(conn: DatabaseConnection, task_id: str) -> dict[str, Any]:
    row = worker_execution_repo.get_task(conn, task_id)
    if row is None:
        raise ValueError(f"task not found: {task_id}")
    payload = {
        "id": row["id"],
        "project_id": row["project_id"],
        "repo_path": row["repo_path"],
        "title": row["title"],
        "goal": row["goal"],
        "owner_role": row["owner_role"],
        "status": row["status"],
        "owned_paths": json.loads(row["owned_paths"]),
        "dependencies": json.loads(row["dependencies"]),
        "required_capabilities": json.loads(row["required_capabilities"]),
        "acceptance_criteria": json.loads(row["acceptance_criteria"]),
        "test_expectations": json.loads(row["test_expectations"]),
        "metadata": _json_object_column(row, "metadata"),
    }
    payload["validation_obligations"] = task_validation_obligations(payload)
    return payload


def context_bundle_payload(conn: DatabaseConnection, config: Config, context_bundle_id: str) -> dict[str, Any]:
    artifact = worker_execution_repo.get_artifact(conn, context_bundle_id)
    if artifact is None:
        raise ValueError(f"context bundle artifact not found: {context_bundle_id}")
    content = (config.root / artifact["content_ref"]).read_text(encoding="utf-8")
    payload = json.loads(content)
    if not isinstance(payload, dict):
        raise ValueError("context bundle artifact must contain a JSON object")
    return payload


def path_in_scope(path: str, owned_paths: list[str]) -> bool:
    normalized = path.strip("/")
    for owned_path in owned_paths:
        owner = str(owned_path).strip("/")
        if normalized == owner or normalized.startswith(f"{owner}/"):
            return True
    return False


def _json_object_column(row: sqlite3.Row, column: str) -> dict[str, Any]:
    if column not in row.keys():
        return {}
    try:
        parsed = json.loads(row[column])
    except (TypeError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def execution_failures(
    exit_code: int,
    changed_files: list[str],
    out_of_scope_changes: list[str],
    *,
    reported_result: dict[str, Any],
) -> list[str]:
    failures: list[str] = []
    if exit_code != 0:
        failures.append(f"worker model exited with code {exit_code}")
    if out_of_scope_changes:
        failures.append(f"worker modified paths outside task ownership: {', '.join(out_of_scope_changes)}")
    return failures


def execution_failure_records(
    exit_code: int,
    out_of_scope_changes: list[str],
    *,
    direct_edit_failures: list[str],
    tool_traces: list[Any],
    result_control_failures: list[str],
    reported_failures: list[str],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if exit_code != 0:
        interrupted = exit_code == 130
        records.append(
            {
                "error_class": (
                    "model_interrupted"
                    if interrupted
                    else "model_timeout"
                    if exit_code == 124
                    else "model_transport_failure"
                ),
                "source": "model_client",
                "retryable": True,
                "operator_action": "retry",
                "summary": (
                    "worker model process was interrupted before completion"
                    if interrupted
                    else f"worker model exited with code {exit_code}"
                ),
            }
        )
    if out_of_scope_changes:
        records.append(
            {
                "error_class": "ownership_violation",
                "source": "workspace_snapshot",
                "retryable": True,
                "operator_action": "request_changes",
                "paths": list(out_of_scope_changes),
                "summary": "worker modified paths outside task ownership",
            }
        )
    for failure in direct_edit_failures:
        records.append(
            {
                "error_class": "outside_repo_mutation",
                "source": "workspace_snapshot",
                "retryable": False,
                "operator_action": "reject",
                "summary": failure,
            }
        )
    for trace in tool_traces:
        record = _tool_trace_failure_record(trace)
        if record is not None:
            records.append(record)
    for failure in result_control_failures:
        records.append(
            {
                "error_class": "result_contract_error",
                "source": "result_control",
                "retryable": True,
                "operator_action": "request_changes",
                "summary": failure,
            }
        )
    for failure in reported_failures:
        records.append(
            {
                "error_class": "worker_reported_failure",
                "source": "worker_result",
                "retryable": True,
                "operator_action": "request_changes",
                "summary": failure,
            }
        )
    return records


def _tool_trace_failure_record(trace: Any) -> dict[str, Any] | None:
    if getattr(trace, "status", "succeeded") == "succeeded" and not getattr(trace, "blocking", False):
        return None
    error_class = getattr(trace, "error_class", "none") or "none"
    policy_outcome = getattr(trace, "policy_outcome", None)
    outcome_kind = policy_outcome.get("kind") if isinstance(policy_outcome, dict) else None
    if error_class == "none" and outcome_kind in {None, "accept"}:
        return None
    operator_action = _operator_action_for_tool_failure(
        error_class,
        outcome_kind,
        tool_name=getattr(trace, "tool_name", None),
        arguments=getattr(trace, "arguments", {}),
    )
    return {
        "error_class": error_class,
        "source": "tool_execution",
        "retryable": bool(policy_outcome.get("retryable", True)) if isinstance(policy_outcome, dict) else True,
        "operator_action": operator_action,
        "tool_name": getattr(trace, "tool_name", None),
        "tool_request_id": getattr(trace, "request_id", None),
        "policy_outcome": policy_outcome,
        "summary": getattr(trace, "summary", ""),
    }


def _operator_action_for_tool_failure(
    error_class: str,
    outcome_kind: str | None,
    *,
    tool_name: str | None,
    arguments: dict[str, Any],
) -> str:
    if tool_name == "test_command":
        command = arguments.get("command") if isinstance(arguments, dict) else None
        if isinstance(command, list) and test_command_permanent_denial_reason([str(part) for part in command]) is not None:
            return "request_denied_tool_command_correction"
    if error_class == "tool_contract_error":
        return "request_tool_contract_correction"
    if error_class == "permission_denied" or outcome_kind == "needs_capability":
        return "request_tool_policy_remediation"
    return "request_changes"
