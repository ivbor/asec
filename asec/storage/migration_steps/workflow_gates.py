from __future__ import annotations

from asec.storage.types import DatabaseConnection

from .helpers import add_missing_columns, execute_schema_tables


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, ["workflow_gates"])
    add_missing_columns(
        conn,
        "pm_interview_turns",
        {
            "origin": "TEXT",
            "origin_id": "TEXT",
            "purpose": "TEXT",
            "metadata": "TEXT NOT NULL DEFAULT '{}'",
        },
    )
