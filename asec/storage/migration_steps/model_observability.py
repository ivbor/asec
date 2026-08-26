from __future__ import annotations

from asec.storage.types import DatabaseConnection

from .helpers import add_missing_columns


def apply(conn: DatabaseConnection) -> None:
    add_missing_columns(conn, "model_invocation_results", {"duration_ms": "INTEGER"})
