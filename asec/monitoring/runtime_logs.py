from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from dataclasses import dataclass, field
from typing import Any

from .artifacts import now, write_artifact
from .audit import record_event
from ..runtime.config import Config
from ..storage.retries import is_database_locked_error
from .storage.repositories import monitoring as monitoring_repo


_SENSITIVE_KEY_MARKERS = {"api_key", "apikey", "authorization", "credential", "password", "secret", "token"}


@dataclass(frozen=True)
class RuntimeLogCreate:
    log_type: str
    action_type: str
    status: str
    summary: str
    project_id: str | None = None
    task_id: str | None = None
    run_id: str | None = None
    node_name: str | None = None
    target_type: str | None = None
    target_id: str | None = None
    arguments_summary: dict[str, Any] = field(default_factory=dict)
    payload: dict[str, Any] | list[Any] | str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    started_at: str | None = None
    completed_at: str | None = None
    duration_ms: int | None = None

    def validate(self) -> "RuntimeLogCreate":
        _require_text(self.log_type, "log_type")
        _require_text(self.action_type, "action_type")
        _require_text(self.status, "status")
        _require_text(self.summary, "summary")
        if not isinstance(self.arguments_summary, dict):
            raise ValueError("arguments_summary must be a dict")
        if not isinstance(self.metadata, dict):
            raise ValueError("metadata must be a dict")
        if self.duration_ms is not None and self.duration_ms < 0:
            raise ValueError("duration_ms must not be negative")
        return self


def record_runtime_log(
    conn: DatabaseConnection,
    config: Config,
    log: RuntimeLogCreate,
    *,
    actor: str = "runtime_logger",
) -> str:
    log.validate()
    log_id = str(uuid.uuid4())
    created_at = now()
    project_id, task_id, metadata = _safe_foreign_refs(conn, log)
    payload_ref = None
    try:
        if log.payload is not None:
            payload_ref = write_artifact(
                conn,
                config,
                "runtime_log",
                log.payload,
                created_by=actor,
                project_id=project_id,
                task_id=task_id,
            )
        monitoring_repo.insert_runtime_log(
            conn,
            log_id=log_id,
            project_id=project_id,
            task_id=task_id,
            run_id=log.run_id,
            log_type=log.log_type,
            node_name=log.node_name,
            action_type=log.action_type,
            target_type=log.target_type,
            target_id=log.target_id,
            status=log.status,
            summary=log.summary,
            arguments_summary_json=json.dumps(log.arguments_summary, sort_keys=True),
            payload_ref=payload_ref,
            metadata_json=json.dumps(metadata, sort_keys=True),
            started_at=log.started_at,
            completed_at=log.completed_at,
            duration_ms=log.duration_ms,
            created_at=created_at,
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="runtime_log.recorded",
            target_type="runtime_log",
            target_id=log_id,
            metadata={
                "project_id": project_id,
                "task_id": task_id,
                "run_id": log.run_id,
                "log_type": log.log_type,
                "action_type": log.action_type,
                "status": log.status,
                "target_type": log.target_type,
                "target_id": log.target_id,
            },
        )
    except sqlite3.OperationalError as exc:
        if not is_database_locked_error(exc):
            raise
    return log_id


def get_runtime_log(conn: DatabaseConnection, log_id: str) -> dict[str, Any]:
    row = monitoring_repo.get_runtime_log(conn, log_id)
    if row is None:
        raise ValueError(f"runtime log not found: {log_id}")
    return _runtime_log_dict(row)


def list_runtime_logs(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    run_id: str | None = None,
    log_type: str | None = None,
    action_type: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [
        ("project_id", project_id),
        ("task_id", task_id),
        ("run_id", run_id),
        ("log_type", log_type),
        ("action_type", action_type),
        ("status", status),
    ]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    rows = monitoring_repo.list_runtime_logs(conn, clauses=clauses, params=params)
    return [_runtime_log_dict(row) for row in rows]


def summarize_arguments(arguments: dict[str, Any], *, max_string_length: int = 160) -> dict[str, Any]:
    return {
        str(key): _summarize_argument_value(str(key), value, max_string_length=max_string_length)
        for key, value in arguments.items()
    }


def _summarize_argument_value(key: str, value: Any, *, max_string_length: int) -> Any:
    if _is_sensitive_key(key):
        return "[redacted]"
    if isinstance(value, str):
        return _truncate(value, max_string_length)
    if isinstance(value, int | float | bool) or value is None:
        return value
    if isinstance(value, list):
        return [_summarize_argument_value(key, item, max_string_length=max_string_length) for item in value[:12]]
    if isinstance(value, dict):
        return summarize_arguments(value, max_string_length=max_string_length)
    return _truncate(str(value), max_string_length)


def _runtime_log_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "run_id": row["run_id"],
        "log_type": row["log_type"],
        "node_name": row["node_name"],
        "action_type": row["action_type"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "status": row["status"],
        "summary": row["summary"],
        "arguments_summary": json.loads(row["arguments_summary"]),
        "payload_ref": row["payload_ref"],
        "metadata": json.loads(row["metadata"]),
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "duration_ms": row["duration_ms"],
        "created_at": row["created_at"],
    }


def _is_sensitive_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return any(marker in normalized for marker in _SENSITIVE_KEY_MARKERS)


def _safe_foreign_refs(
    conn: DatabaseConnection,
    log: RuntimeLogCreate,
) -> tuple[str | None, str | None, dict[str, Any]]:
    metadata = dict(log.metadata)
    project_id = log.project_id
    task_id = log.task_id
    if project_id is not None and not monitoring_repo.project_exists(conn, project_id):
        metadata["unresolved_project_id"] = project_id
        project_id = None
    if task_id is not None and not monitoring_repo.task_exists(conn, task_id):
        metadata["unresolved_task_id"] = task_id
        task_id = None
    return project_id, task_id, metadata


def _truncate(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[:limit] + "...[truncated]"


def _require_text(value: str, field_name: str) -> None:
    if not value or not value.strip():
        raise ValueError(f"{field_name} is required")
