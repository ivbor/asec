from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.merge_readiness import (
    INSERT_MERGE_READINESS_CHECK,
    SELECT_MERGE_READINESS_CHECK_BY_ID,
    SELECT_MERGE_READINESS_CHECKS_BASE,
    SELECT_WORKER_REVIEW_FOR_RUN,
)


def insert_merge_readiness_check(
    conn: DatabaseConnection,
    *,
    check_id: str,
    project_id: str,
    task_id: str,
    worker_run_id: str,
    worker_result_artifact_id: str,
    engineering_review_id: str,
    operator_decision_id: str,
    status: str,
    blocking_reasons_json: str,
    checks_json: str,
    required_test_evidence_json: str,
    ownership_review_json: str,
    tool_failure_review_json: str,
    conflict_review_json: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_MERGE_READINESS_CHECK,
        (
            check_id,
            project_id,
            task_id,
            worker_run_id,
            worker_result_artifact_id,
            engineering_review_id,
            operator_decision_id,
            status,
            blocking_reasons_json,
            checks_json,
            required_test_evidence_json,
            ownership_review_json,
            tool_failure_review_json,
            conflict_review_json,
            created_at,
        ),
    )


def get_merge_readiness_check(conn: DatabaseConnection, check_id: str) -> Any | None:
    return conn.execute(SELECT_MERGE_READINESS_CHECK_BY_ID, (check_id,)).fetchone()


def list_merge_readiness_checks(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(f"{SELECT_MERGE_READINESS_CHECKS_BASE} {where} ORDER BY created_at", params).fetchall())


def get_worker_review_for_run(conn: DatabaseConnection, *, worker_run_id: str, review_id: str) -> Any | None:
    return conn.execute(SELECT_WORKER_REVIEW_FOR_RUN, (worker_run_id, review_id)).fetchone()
