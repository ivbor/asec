"""Row-to-dictionary views for worker runs and worker reviews."""

from __future__ import annotations

import json
import sqlite3
from typing import Any


def worker_run_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "project_id": row["project_id"],
        "context_bundle_id": row["context_bundle_id"],
        "status": row["status"],
        "attempt_number": row["attempt_number"],
        "plan_ref": row["plan_ref"],
        "result_ref": row["result_ref"],
        "tool_request_ids": json.loads(row["tool_request_ids"]),
        "model_invocation_ids": json.loads(row["model_invocation_ids"]),
        "started_by": row["started_by"],
        "started_at": row["started_at"],
        "submitted_at": row["submitted_at"],
        "completed_at": row["completed_at"],
        "metadata": json.loads(row["metadata"]),
    }


def worker_review_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["worker_review_id"],
        "worker_run_id": row["worker_run_id"],
        "review_id": row["id"],
        "task_id": row["task_id"],
        "reviewer_role": row["reviewer_role"],
        "verdict": row["verdict"],
        "policy_outcome": json.loads(row["policy_outcome"] or "{}"),
        "findings": json.loads(row["findings"]),
        "required_changes": json.loads(row["required_changes"]),
        "tests_reviewed": json.loads(row["tests_reviewed"]),
        "architecture_alignment": row["architecture_alignment"],
        "created_at": row["created_at"],
    }
