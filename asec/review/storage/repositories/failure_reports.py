from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.failure_reports import (
    INSERT_FAILURE_REPORT,
    SELECT_FAILURE_REPORT_BY_ID,
    SELECT_FAILURE_REPORT_FOR_MERGE_CHECK,
    SELECT_FAILURE_REPORTS_BASE,
)


def insert_failure_report(
    conn: DatabaseConnection,
    *,
    report_id: str,
    project_id: str,
    task_id: str,
    worker_run_id: str | None,
    merge_readiness_check_id: str | None,
    source_type: str,
    failure_class: str,
    severity: str,
    summary: str,
    root_cause: str | None,
    evidence_refs_json: str,
    recommended_action: str,
    operator_attention_required_json: str,
    metadata_json: str,
    status: str,
    report_ref: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_FAILURE_REPORT,
        (
            report_id,
            project_id,
            task_id,
            worker_run_id,
            merge_readiness_check_id,
            source_type,
            failure_class,
            severity,
            summary,
            root_cause,
            evidence_refs_json,
            recommended_action,
            operator_attention_required_json,
            metadata_json,
            status,
            report_ref,
            created_at,
        ),
    )


def get_failure_report(conn: DatabaseConnection, report_id: str) -> Any | None:
    return conn.execute(SELECT_FAILURE_REPORT_BY_ID, (report_id,)).fetchone()


def list_failure_reports(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(f"{SELECT_FAILURE_REPORTS_BASE} {where} ORDER BY created_at", params).fetchall())


def get_failure_report_for_merge_check(
    conn: DatabaseConnection,
    *,
    merge_readiness_check_id: str,
    failure_class: str,
    source_type: str,
) -> Any | None:
    return conn.execute(
        SELECT_FAILURE_REPORT_FOR_MERGE_CHECK,
        (merge_readiness_check_id, failure_class, source_type),
    ).fetchone()
