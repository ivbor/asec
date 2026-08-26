from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from .helpers import add_missing_columns, execute_schema_tables


TABLES = [
    "project_quality_benchmarks",
    "requirements_history",
    "architecture_packages",
    "architecture_package_revisions",
    "architecture_reviews",
    "team_boundaries",
]

REQUIREMENT_COLUMN_ADDITIONS = {
    "target_users": "TEXT NOT NULL DEFAULT '[]'",
    "core_workflows": "TEXT NOT NULL DEFAULT '[]'",
    "data_model_expectations": "TEXT NOT NULL DEFAULT '[]'",
    "integrations": "TEXT NOT NULL DEFAULT '[]'",
    "summary": "TEXT",
    "rejected_by": "TEXT",
    "rejected_at": "TEXT",
}

PROJECT_COLUMN_ADDITIONS = {
    "project_kind": "TEXT NOT NULL DEFAULT 'implementation'",
}


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, TABLES)
    add_missing_columns(conn, "projects", PROJECT_COLUMN_ADDITIONS)
    add_missing_columns(conn, "requirements", REQUIREMENT_COLUMN_ADDITIONS)
