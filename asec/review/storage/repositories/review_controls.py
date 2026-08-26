from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from ..sql.review_controls import (
    INSERT_POST_MERGE_VALIDATION,
    INSERT_PROJECT_QUALITY_BENCHMARK,
    INSERT_REVIEW,
    SELECT_MERGE_READINESS_CHECK_BY_ID,
    SELECT_POST_MERGE_VALIDATION_BY_ID,
    SELECT_POST_MERGE_VALIDATIONS_BASE,
    SELECT_PROJECT_QUALITY_BENCHMARK_BY_NAME,
    SELECT_PROJECT_QUALITY_BENCHMARK_ROW_BY_NAME,
)


def insert_review(
    conn: DatabaseConnection,
    *,
    review_id: str,
    task_id: str,
    reviewer_role: str,
    verdict: str,
    findings_json: str,
    required_changes_json: str,
    tests_reviewed_json: str,
    architecture_alignment: str | None,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_REVIEW,
        (
            review_id,
            task_id,
            reviewer_role,
            verdict,
            findings_json,
            required_changes_json,
            tests_reviewed_json,
            architecture_alignment,
            created_at,
        ),
    )


def get_merge_readiness_check(conn: DatabaseConnection, check_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_MERGE_READINESS_CHECK_BY_ID, (check_id,)).fetchone()


def insert_post_merge_validation(
    conn: DatabaseConnection,
    *,
    validation_id: str,
    project_id: str,
    task_id: str,
    worker_run_id: str,
    merge_readiness_check_id: str,
    commit_ref: str | None,
    commands_run_json: str,
    status: str,
    failures_json: str,
    artifact_refs_json: str,
    follow_up_recommendation: str | None,
    metadata_json: str,
    report_ref: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_POST_MERGE_VALIDATION,
        (
            validation_id,
            project_id,
            task_id,
            worker_run_id,
            merge_readiness_check_id,
            commit_ref,
            commands_run_json,
            status,
            failures_json,
            artifact_refs_json,
            follow_up_recommendation,
            metadata_json,
            report_ref,
            created_at,
        ),
    )


def get_post_merge_validation(conn: DatabaseConnection, validation_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_POST_MERGE_VALIDATION_BY_ID, (validation_id,)).fetchone()


def list_post_merge_validations(
    conn: DatabaseConnection,
    *,
    clauses: list[str],
    params: list[str],
) -> list[sqlite3.Row]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(f"{SELECT_POST_MERGE_VALIDATIONS_BASE} {where} ORDER BY created_at", params).fetchall())


def get_project_quality_benchmark_id(
    conn: DatabaseConnection,
    *,
    project_id: str,
    name: str,
) -> str | None:
    row = conn.execute(SELECT_PROJECT_QUALITY_BENCHMARK_BY_NAME, (project_id, name)).fetchone()
    return None if row is None else row["id"]


def insert_project_quality_benchmark(
    conn: DatabaseConnection,
    *,
    benchmark_id: str,
    project_id: str,
    name: str,
    benchmark_type: str,
    command_json: str,
    minimum_percent: int | None,
    measured_package: str | None,
    prompts_excluded: bool,
    lifecycle: str,
    created_by: str,
    metadata_json: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_PROJECT_QUALITY_BENCHMARK,
        (
            benchmark_id,
            project_id,
            name,
            benchmark_type,
            command_json,
            minimum_percent,
            measured_package,
            1 if prompts_excluded else 0,
            lifecycle,
            created_by,
            metadata_json,
            created_at,
        ),
    )


def get_project_quality_benchmark(
    conn: DatabaseConnection,
    *,
    project_id: str,
    name: str,
) -> sqlite3.Row | None:
    return conn.execute(SELECT_PROJECT_QUALITY_BENCHMARK_ROW_BY_NAME, (project_id, name)).fetchone()
