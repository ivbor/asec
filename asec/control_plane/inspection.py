"""Read-only control-plane views for local interfaces.

The interface layer should consume these project-scoped views instead of
reading domain repositories directly or reconstructing task relationships.
"""

from __future__ import annotations

import json
from typing import Any

from asec.control.storage.repositories.tasks import get_task
from asec.storage.types import DatabaseConnection
from asec.worker.worker_teams import get_worker_team, list_worker_team_tasks, list_worker_teams


def get_task_inspection(
    conn: DatabaseConnection,
    *,
    task_id: str,
    project_id: str | None = None,
) -> dict[str, Any]:
    row = get_task(conn, task_id)
    if row is None or (project_id is not None and row["project_id"] != project_id):
        raise ValueError(f"task not found: {task_id}")
    task = {
        "id": row["id"],
        "project_id": row["project_id"],
        "sprint_id": row["sprint_id"],
        "title": row["title"],
        "goal": row["goal"],
        "owner_role": row["owner_role"],
        "status": row["status"],
        "dependencies": _json_list(row["dependencies"]),
        "owned_paths": _json_list(row["owned_paths"]),
        "allowed_tools": _json_list(row["allowed_tools"]),
        "required_capabilities": _json_list(row["required_capabilities"]),
        "context_bundle_id": row["context_bundle_id"],
        "acceptance_criteria": _json_list(row["acceptance_criteria"]),
        "test_expectations": _json_list(row["test_expectations"]),
        "max_attempts": row["max_attempts"],
        "attempt_count": row["attempt_count"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    teams = list_worker_teams(conn, task_id=task_id)
    return {"task": task, "worker_teams": [_team_inspection(conn, team["id"]) for team in teams]}


def get_worker_team_inspection(
    conn: DatabaseConnection,
    *,
    worker_team_id: str,
    project_id: str | None = None,
) -> dict[str, Any]:
    team = get_worker_team(conn, worker_team_id)
    if project_id is not None and team["project_id"] != project_id:
        raise ValueError(f"worker team not found: {worker_team_id}")
    return _team_inspection(conn, worker_team_id)


def _team_inspection(conn: DatabaseConnection, worker_team_id: str) -> dict[str, Any]:
    team = get_worker_team(conn, worker_team_id)
    return {
        "team": team,
        "tasks": list_worker_team_tasks(conn, worker_team_id),
    }


def _json_list(raw: str | None) -> list[Any]:
    if raw is None:
        return []
    value = json.loads(raw)
    if not isinstance(value, list):
        raise ValueError("stored task field must be a JSON list")
    return value
