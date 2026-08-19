from __future__ import annotations

import sqlite3

from .helpers import execute_schema_tables


TABLES = ["test_command_allowlist_requests"]


def apply(conn: sqlite3.Connection) -> None:
    execute_schema_tables(conn, TABLES)
