from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from .helpers import execute_schema_tables


TABLES = [
    "model_invocation_results",
    "runtime_logs",
    "trace_events",
    "test_command_allowlist_requests",
]


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, TABLES)
