from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from .helpers import add_missing_columns, execute_schema_tables


TABLES = [
    "path_expansion_requests",
]

PATH_EXPANSION_COLUMN_ADDITIONS = {
    "expired_at": "TEXT",
    "expiration_reason": "TEXT",
    "revoked_at": "TEXT",
    "revocation_reason": "TEXT",
}


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, TABLES)
    add_missing_columns(conn, "path_expansion_requests", PATH_EXPANSION_COLUMN_ADDITIONS)
