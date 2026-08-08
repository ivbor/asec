"""Dictionary views for worker subloops and attempts."""

from __future__ import annotations

import json
import sqlite3
from typing import Any


def subloop_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "project_id": row["project_id"],
        "status": row["status"],
        "max_attempts": row["max_attempts"],
        "started_by": row["started_by"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "metadata": json.loads(row["metadata"]),
    }


def attempt_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "worker_subloop_id": row["worker_subloop_id"],
        "worker_run_id": row["worker_run_id"],
        "attempt_number": row["attempt_number"],
        "status": row["status"],
        "review_id": row["review_id"],
        "critique": row["critique"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
        "metadata": json.loads(row["metadata"]),
    }
