from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.capability_reports import (
    INSERT_CAPABILITY_CHECK_REPORT,
    SELECT_AVAILABLE_CAPABILITIES_FOR_PROJECT,
    SELECT_CAPABILITY_CHECK_REPORT_BY_ID,
    SELECT_CAPABILITY_CHECK_REPORTS_BASE,
    SELECT_REQUIRED_CAPABILITIES_FOR_SPRINT_PLAN,
)


def insert_capability_check_report(
    conn: DatabaseConnection,
    *,
    report_id: str,
    sprint_plan_id: str,
    project_id: str,
    available_capabilities_json: str,
    missing_capabilities_json: str,
    waived_capabilities_json: str,
    ready: bool,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_CAPABILITY_CHECK_REPORT,
        (
            report_id,
            sprint_plan_id,
            project_id,
            available_capabilities_json,
            missing_capabilities_json,
            waived_capabilities_json,
            int(ready),
            created_at,
        ),
    )


def get_capability_check_report(conn: DatabaseConnection, report_id: str) -> Any | None:
    return conn.execute(SELECT_CAPABILITY_CHECK_REPORT_BY_ID, (report_id,)).fetchone()


def list_capability_check_reports(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(f"{SELECT_CAPABILITY_CHECK_REPORTS_BASE} {where} ORDER BY created_at", params).fetchall())


def list_required_capabilities_for_plan(conn: DatabaseConnection, sprint_plan_id: str) -> list[Any]:
    return list(conn.execute(SELECT_REQUIRED_CAPABILITIES_FOR_SPRINT_PLAN, (sprint_plan_id,)).fetchall())


def list_available_capabilities(conn: DatabaseConnection, *, project_id: str, required: set[str]) -> list[Any]:
    if not required:
        return []
    placeholders = ",".join("?" for _ in required)
    query = SELECT_AVAILABLE_CAPABILITIES_FOR_PROJECT.format(placeholders=placeholders)
    return list(conn.execute(query, (project_id, *sorted(required))).fetchall())
