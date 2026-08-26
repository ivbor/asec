from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from .helpers import add_missing_columns, execute_schema_tables


TABLES = [
    "sprint_plans",
    "sprint_task_candidates",
]

SPRINT_TASK_CANDIDATE_COLUMN_ADDITIONS = {
    "promoted_task_id": "TEXT",
}


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, TABLES)
    add_missing_columns(conn, "sprint_task_candidates", SPRINT_TASK_CANDIDATE_COLUMN_ADDITIONS)
