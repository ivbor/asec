"""Dictionary views for tool request traces and summaries."""

from __future__ import annotations

import json
import sqlite3
from typing import Any


def tool_request_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "requesting_agent": row["requesting_agent"],
        "tool_name": row["tool_name"],
        "arguments": json.loads(row["arguments"]),
        "working_directory": row["working_directory"],
        "permission_class": row["permission_class"],
        "schema_validation_status": row["schema_validation_status"],
        "lock_keys": json.loads(row["lock_keys"]),
        "approval_status": row["approval_status"],
        "status": row["status"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
    }


def tool_result_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "tool_request_id": row["tool_request_id"],
        "exit_code": row["exit_code"],
        "stdout_ref": row["stdout_ref"],
        "stderr_ref": row["stderr_ref"],
        "result_summary": row["result_summary"],
        "artifacts": json.loads(row["artifacts"]),
        "error_class": row["error_class"],
        "duration_ms": row["duration_ms"],
        "token_usage": json.loads(row["token_usage"]) if row["token_usage"] else None,
    }


def approval_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "decision": row["decision"],
        "actor": row["actor"],
        "reason": row["reason"],
        "metadata": json.loads(row["metadata"]),
        "created_at": row["created_at"],
    }


def audit_event_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "actor": row["actor"],
        "event_type": row["event_type"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "metadata": json.loads(row["metadata"]),
        "artifact_id": row["artifact_id"],
        "created_at": row["created_at"],
    }


def tool_request_summary_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "requesting_agent": row["requesting_agent"],
        "tool_name": row["tool_name"],
        "permission_class": row["permission_class"],
        "approval_status": row["approval_status"],
        "status": row["status"],
        "lock_keys": json.loads(row["lock_keys"]),
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "result": {
            "exit_code": row["result_exit_code"],
            "error_class": row["result_error_class"],
            "summary": row["result_summary"],
            "duration_ms": row["result_duration_ms"],
        }
        if row["result_exit_code"] is not None
        else None,
    }
