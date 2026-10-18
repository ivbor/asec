from __future__ import annotations

from asec.storage.types import DatabaseConnection

from .helpers import add_missing_columns, execute_schema_tables


TABLES = ["a2a_tasks", "a2a_push_notifications"]


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, TABLES)
    add_missing_columns(
        conn,
        "a2a_tasks",
        {
            "events": "TEXT NOT NULL DEFAULT '[]'",
            "push_notification": "TEXT NOT NULL DEFAULT '{}'",
        },
    )
    add_missing_columns(
        conn,
        "a2a_push_notifications",
        {
            "attempt_count": "INTEGER NOT NULL DEFAULT 0",
            "attempts": "TEXT NOT NULL DEFAULT '[]'",
            "last_error": "TEXT",
            "next_attempt_at": "TEXT",
        },
    )
