from __future__ import annotations

import sqlite3

from .helpers import execute_schema_tables


TABLES = [
    "code_audit_triggers",
    "code_audits",
    "code_audit_follow_up_task_candidates",
    "merge_readiness_checks",
    "failure_reports",
    "reconciliation_proposals",
    "post_merge_validations",
    "capability_check_reports",
]


def apply(conn: sqlite3.Connection) -> None:
    execute_schema_tables(conn, TABLES)
