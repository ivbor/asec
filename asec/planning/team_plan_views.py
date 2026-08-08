from __future__ import annotations

import json
import sqlite3
from typing import Any


def plan_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "project_id": row["project_id"],
        "status": row["status"],
        "rationale": row["rationale"],
        "max_parallel_teams": row["max_parallel_teams"],
        "created_by": row["created_by"],
        "model_invocation_id": row["model_invocation_id"],
        "created_at": row["created_at"],
        "metadata": json.loads(row["metadata"]),
    }


def package_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "engineering_team_plan_id": row["engineering_team_plan_id"],
        "task_id": row["task_id"],
        "project_id": row["project_id"],
        "sequence": row["sequence"],
        "title": row["title"],
        "goal": row["goal"],
        "owned_paths": json.loads(row["owned_paths"]),
        "acceptance_criteria": json.loads(row["acceptance_criteria"]),
        "test_expectations": json.loads(row["test_expectations"]),
        "dependencies": json.loads(row["dependencies"]),
        "team_lead_role": row["team_lead_role"],
        "status": row["status"],
        "worker_team_id": row["worker_team_id"],
        "created_at": row["created_at"],
        "metadata": json.loads(row["metadata"]),
    }
