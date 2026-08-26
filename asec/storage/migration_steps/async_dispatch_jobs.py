from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from .helpers import execute_schema_tables


TABLES = ["async_dispatch_jobs"]


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, TABLES)
