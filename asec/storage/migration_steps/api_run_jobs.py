from __future__ import annotations

from asec.storage.types import DatabaseConnection

from .helpers import execute_schema_tables


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, ["api_run_jobs"])
