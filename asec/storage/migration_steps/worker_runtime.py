from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from .helpers import add_missing_columns, execute_schema_tables


TABLES = [
    "worker_runs",
    "sprint_worker_runs",
    "worker_subloops",
    "worker_teams",
    "engineering_team_plans",
    "engineering_team_plan_packages",
    "worker_team_tasks",
    "worker_attempts",
    "worker_reviews",
    "worker_review_follow_up_task_candidates",
    "worker_blocker_follow_up_task_candidates",
]


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, TABLES)
    add_missing_columns(conn, "worker_reviews", {"policy_outcome": "TEXT NOT NULL DEFAULT '{}'"})
