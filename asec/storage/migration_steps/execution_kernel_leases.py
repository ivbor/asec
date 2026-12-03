"""Durable path claims for atomic execution-kernel lease acquisition."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

from .helpers import execute_schema_tables


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, ["work_item_lease_paths"])
