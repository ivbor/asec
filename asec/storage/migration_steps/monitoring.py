from __future__ import annotations

import sqlite3

from .helpers import execute_schema_tables


TABLES = [
    "model_invocation_results",
    "runtime_logs",
    "trace_events",
]


def apply(conn: sqlite3.Connection) -> None:
    execute_schema_tables(conn, TABLES)
