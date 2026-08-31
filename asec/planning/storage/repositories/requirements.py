from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from ..sql.requirements import (
    INSERT_PM_INTERVIEW_TURN,
    INSERT_REQUIREMENTS,
    INSERT_REQUIREMENTS_HISTORY,
    SELECT_PM_INTERVIEW_TURN_BY_ID,
    SELECT_PM_INTERVIEW_TURNS_BY_PROJECT,
    SELECT_PROJECT_BY_ID,
    SELECT_REQUIREMENTS_BY_PROJECT,
    SELECT_REQUIREMENTS_EXISTS,
    SELECT_REQUIREMENTS_HISTORY_BY_PROJECT,
    UPDATE_PM_INTERVIEW_TURN_ANSWER,
    UPDATE_REQUIREMENTS_APPROVED,
    UPDATE_REQUIREMENTS_REJECTED,
    UPDATE_REQUIREMENTS_SUMMARY,
    UPDATE_REQUIREMENTS_VALUES,
)


def project_exists(conn: DatabaseConnection, project_id: str) -> bool:
    return conn.execute(SELECT_PROJECT_BY_ID, (project_id,)).fetchone() is not None


def requirements_exist(conn: DatabaseConnection, project_id: str) -> bool:
    return conn.execute(SELECT_REQUIREMENTS_EXISTS, (project_id,)).fetchone() is not None


def insert_requirements(conn: DatabaseConnection, project_id: str) -> None:
    conn.execute(INSERT_REQUIREMENTS, (project_id,))


def get_requirements_for_project(conn: DatabaseConnection, project_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_REQUIREMENTS_BY_PROJECT, (project_id,)).fetchone()


def update_requirements_values(
    conn: DatabaseConnection,
    *,
    project_id: str,
    target_users_json: str,
    core_workflows_json: str,
    data_model_expectations_json: str,
    integrations_json: str,
    confirmed_requirements_json: str,
    assumptions_json: str,
    open_questions_json: str,
    acceptance_criteria_json: str,
    non_functional_requirements_json: str,
    out_of_scope_json: str,
    summary: str,
) -> None:
    conn.execute(
        UPDATE_REQUIREMENTS_VALUES,
        (
            target_users_json,
            core_workflows_json,
            data_model_expectations_json,
            integrations_json,
            confirmed_requirements_json,
            assumptions_json,
            open_questions_json,
            acceptance_criteria_json,
            non_functional_requirements_json,
            out_of_scope_json,
            summary,
            project_id,
        ),
    )


def update_requirements_summary(conn: DatabaseConnection, *, project_id: str, summary: str) -> None:
    conn.execute(UPDATE_REQUIREMENTS_SUMMARY, (summary, project_id))


def mark_requirements_approved(
    conn: DatabaseConnection,
    *,
    project_id: str,
    approved_by: str,
    approved_at: str,
) -> None:
    conn.execute(UPDATE_REQUIREMENTS_APPROVED, (approved_by, approved_at, project_id))


def mark_requirements_rejected(
    conn: DatabaseConnection,
    *,
    project_id: str,
    rejected_by: str,
    rejected_at: str,
) -> None:
    conn.execute(UPDATE_REQUIREMENTS_REJECTED, (rejected_by, rejected_at, project_id))


def insert_requirements_history(
    conn: DatabaseConnection,
    *,
    history_id: str,
    project_id: str,
    change_type: str,
    actor: str,
    changed_fields_json: str,
    before_values_json: str,
    after_values_json: str,
    approval_status_before: str | None,
    approval_status_after: str | None,
    reason: str | None,
    artifact_id: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_REQUIREMENTS_HISTORY,
        (
            history_id,
            project_id,
            change_type,
            actor,
            changed_fields_json,
            before_values_json,
            after_values_json,
            approval_status_before,
            approval_status_after,
            reason,
            artifact_id,
            created_at,
        ),
    )


def list_requirements_history_for_project(conn: DatabaseConnection, project_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(SELECT_REQUIREMENTS_HISTORY_BY_PROJECT, (project_id,)).fetchall())


def insert_pm_interview_turn(
    conn: DatabaseConnection,
    *,
    turn_id: str,
    project_id: str,
    question: str,
    answer: str | None,
    source: str,
    created_at: str,
    answered_at: str | None,
    origin: str | None = None,
    origin_id: str | None = None,
    purpose: str | None = None,
    metadata_json: str = "{}",
) -> None:
    conn.execute(
        INSERT_PM_INTERVIEW_TURN,
        (turn_id, project_id, question, answer, source, origin, origin_id, purpose, metadata_json, created_at, answered_at),
    )


def get_pm_interview_turn(conn: DatabaseConnection, turn_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_PM_INTERVIEW_TURN_BY_ID, (turn_id,)).fetchone()


def update_pm_interview_turn_answer(
    conn: DatabaseConnection,
    *,
    turn_id: str,
    answer: str,
    answered_at: str,
) -> None:
    conn.execute(UPDATE_PM_INTERVIEW_TURN_ANSWER, (answer, answered_at, turn_id))


def list_pm_interview_turns(conn: DatabaseConnection, project_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(SELECT_PM_INTERVIEW_TURNS_BY_PROJECT, (project_id,)).fetchall())
