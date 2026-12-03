"""Execution-kernel persistence introduced during the orchestration cutover."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

from .helpers import execute_schema_tables


TABLES = [
    "plan_revisions",
    "work_items",
    "work_item_attempts",
    "work_item_leases",
    "work_item_evidence",
    "work_item_decisions",
    "objective_escalations",
    "work_item_retry_authorizations",
    "objective_exceptions",
    "execution_commands",
]


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, TABLES)
