from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.code_audits import (
    COUNT_CODE_AUDIT_TRIGGERS,
    INSERT_CODE_AUDIT,
    INSERT_CODE_AUDIT_FOLLOW_UP_TASK_CANDIDATE,
    INSERT_CODE_AUDIT_TRIGGER,
    SELECT_ACCEPTED_WORKER_RUNS_BY_PROJECT,
    SELECT_ACCEPTED_WORKER_RUNS_BY_PROJECT_AFTER,
    SELECT_CODE_AUDIT_BY_ID,
    SELECT_CODE_AUDIT_BY_TRIGGER_ID,
    SELECT_CODE_AUDIT_FOLLOW_UP_TASK_CANDIDATE,
    SELECT_CODE_AUDIT_TRIGGER_BY_ID,
    SELECT_CODE_AUDIT_TRIGGERS_BASE,
    SELECT_CODE_AUDITS_BASE,
    SELECT_LAST_CODE_AUDIT_TRIGGER_BY_PROJECT,
    SELECT_PENDING_CODE_AUDIT_TRIGGER_BY_PROJECT,
    SELECT_SPRINT_PLAN_BY_ID,
    UPDATE_CODE_AUDIT_TRIGGER_STATUS,
)


def get_pending_trigger_for_project(conn: DatabaseConnection, project_id: str) -> Any | None:
    return conn.execute(SELECT_PENDING_CODE_AUDIT_TRIGGER_BY_PROJECT, (project_id,)).fetchone()


def insert_code_audit_trigger(
    conn: DatabaseConnection,
    *,
    trigger_id: str,
    project_id: str,
    triggering_worker_run_id: str,
    status: str,
    reason: str,
    worker_run_ids_json: str,
    changed_files_json: str,
    metrics_json: str,
    created_at: str,
    updated_at: str,
) -> None:
    conn.execute(
        INSERT_CODE_AUDIT_TRIGGER,
        (
            trigger_id,
            project_id,
            triggering_worker_run_id,
            status,
            reason,
            worker_run_ids_json,
            changed_files_json,
            metrics_json,
            created_at,
            updated_at,
        ),
    )


def get_code_audit_trigger(conn: DatabaseConnection, trigger_id: str) -> Any | None:
    return conn.execute(SELECT_CODE_AUDIT_TRIGGER_BY_ID, (trigger_id,)).fetchone()


def list_code_audit_triggers(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(f"{SELECT_CODE_AUDIT_TRIGGERS_BASE} {where} ORDER BY created_at", params).fetchall())


def count_code_audit_triggers(conn: DatabaseConnection, *, project_id: str | None, status: str) -> int:
    clauses = ["status = ?"]
    params: list[Any] = [status]
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    row = conn.execute(COUNT_CODE_AUDIT_TRIGGERS.format(where=" AND ".join(clauses)), params).fetchone()
    return int(row["count"])


def insert_code_audit(
    conn: DatabaseConnection,
    *,
    audit_id: str,
    project_id: str,
    trigger_id: str | None,
    reviewer_role: str,
    verdict: str,
    report_ref: str,
    findings_json: str,
    recommendations_json: str,
    follow_up_proposals_json: str,
    changed_files_reviewed_json: str,
    worker_run_ids_reviewed_json: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_CODE_AUDIT,
        (
            audit_id,
            project_id,
            trigger_id,
            reviewer_role,
            verdict,
            report_ref,
            findings_json,
            recommendations_json,
            follow_up_proposals_json,
            changed_files_reviewed_json,
            worker_run_ids_reviewed_json,
            created_at,
        ),
    )


def get_code_audit(conn: DatabaseConnection, audit_id: str) -> Any | None:
    return conn.execute(SELECT_CODE_AUDIT_BY_ID, (audit_id,)).fetchone()


def list_code_audits(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(f"{SELECT_CODE_AUDITS_BASE} {where} ORDER BY created_at", params).fetchall())


def get_code_audit_by_trigger_id(conn: DatabaseConnection, trigger_id: str) -> Any | None:
    return conn.execute(SELECT_CODE_AUDIT_BY_TRIGGER_ID, (trigger_id,)).fetchone()


def update_code_audit_trigger_status(conn: DatabaseConnection, *, trigger_id: str, status: str, updated_at: str) -> None:
    conn.execute(UPDATE_CODE_AUDIT_TRIGGER_STATUS, (status, updated_at, trigger_id))


def get_follow_up_task_candidate(conn: DatabaseConnection, *, audit_id: str, proposal_index: int) -> Any | None:
    return conn.execute(SELECT_CODE_AUDIT_FOLLOW_UP_TASK_CANDIDATE, (audit_id, proposal_index)).fetchone()


def insert_follow_up_task_candidate(
    conn: DatabaseConnection,
    *,
    link_id: str,
    audit_id: str,
    sprint_task_candidate_id: str,
    proposal_index: int,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_CODE_AUDIT_FOLLOW_UP_TASK_CANDIDATE,
        (link_id, audit_id, sprint_task_candidate_id, proposal_index, created_at),
    )


def list_accepted_worker_runs_since_last_trigger(conn: DatabaseConnection, project_id: str) -> list[Any]:
    last_trigger = conn.execute(SELECT_LAST_CODE_AUDIT_TRIGGER_BY_PROJECT, (project_id,)).fetchone()
    if last_trigger is None:
        return list(conn.execute(SELECT_ACCEPTED_WORKER_RUNS_BY_PROJECT, (project_id,)).fetchall())
    return list(
        conn.execute(SELECT_ACCEPTED_WORKER_RUNS_BY_PROJECT_AFTER, (project_id, last_trigger["created_at"])).fetchall()
    )


def get_sprint_plan(conn: DatabaseConnection, sprint_plan_id: str) -> Any | None:
    return conn.execute(SELECT_SPRINT_PLAN_BY_ID, (sprint_plan_id,)).fetchone()
