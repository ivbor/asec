from __future__ import annotations

import sqlite3

from .helpers import execute_schema_tables


TABLES = ["async_dispatch_jobs"]


def apply(conn: sqlite3.Connection) -> None:
    execute_schema_tables(conn, TABLES)
