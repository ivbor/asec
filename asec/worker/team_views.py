"""Row-to-dictionary views for worker-team records."""

from __future__ import annotations

import json
import sqlite3
from typing import Any


def team_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "project_id": row["project_id"],
        "status": row["status"],
        "team_lead_role": row["team_lead_role"],
        "max_internal_tasks": row["max_internal_tasks"],
        "started_by": row["started_by"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "metadata": json.loads(row["metadata"]),
    }


def team_task_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "worker_team_id": row["worker_team_id"],
        "task_id": row["task_id"],
        "project_id": row["project_id"],
        "sequence": row["sequence"],
        "title": row["title"],
        "goal": row["goal"],
        "status": row["status"],
        "owned_paths": json.loads(row["owned_paths"]),
        "acceptance_criteria": json.loads(row["acceptance_criteria"]),
        "test_expectations": json.loads(row["test_expectations"]),
        "dependencies": json.loads(row["dependencies"]),
        "assigned_role": row["assigned_role"],
        "worker_subloop_id": row["worker_subloop_id"],
        "result_ref": row["result_ref"],
        "blocker": row["blocker"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "metadata": json.loads(row["metadata"]),
    }
