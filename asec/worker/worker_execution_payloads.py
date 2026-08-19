"""Payload loading and scope checks for worker execution."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from ..runtime.config import Config
from .storage.repositories import worker_execution as worker_execution_repo


def task_payload(conn: sqlite3.Connection, task_id: str) -> dict[str, Any]:
    row = worker_execution_repo.get_task(conn, task_id)
    if row is None:
        raise ValueError(f"task not found: {task_id}")
    return {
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
    }


def context_bundle_payload(conn: sqlite3.Connection, config: Config, context_bundle_id: str) -> dict[str, Any]:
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
