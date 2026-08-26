from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from ..sql.architecture import (
    INSERT_ARCHITECTURE_DECISION,
    INSERT_ARCHITECTURE_PACKAGE,
    INSERT_ARCHITECTURE_PACKAGE_REVISION,
    INSERT_ARCHITECTURE_REVIEW,
    SELECT_APPROVABLE_ARCHITECTURE_DECISION,
    SELECT_APPROVED_ARCHITECTURE_PACKAGES_BY_PROJECT,
    SELECT_ARCHITECTURE_DECISION_BY_ID,
    SELECT_ARCHITECTURE_DECISIONS,
    SELECT_ARCHITECTURE_DECISIONS_BY_PROJECT,
    SELECT_ARCHITECTURE_PACKAGE_APPROVAL,
    SELECT_ARCHITECTURE_PACKAGE_BY_ID,
    SELECT_ARCHITECTURE_PACKAGE_PROJECT_ID,
    SELECT_ARCHITECTURE_PACKAGE_REVISION_BY_ID,
    SELECT_ARCHITECTURE_PACKAGE_REVISIONS_BASE,
    SELECT_ARCHITECTURE_PACKAGES,
    SELECT_ARCHITECTURE_PACKAGES_BY_PROJECT,
    SELECT_LATEST_ARCHITECTURE_PACKAGE_BY_PROJECT,
    SELECT_ARCHITECTURE_REVIEWS_BY_PACKAGE,
    SELECT_ENGINEERING_LEAD_ARCHITECTURE_REVIEW,
    SELECT_LATEST_ARCHITECTURE_PACKAGE_APPROVAL,
    SELECT_LATEST_REQUIREMENTS_HISTORY_ID,
    SELECT_NEXT_ARCHITECTURE_PACKAGE_VERSION,
    SELECT_PROJECT_BY_ID,
    SELECT_REQUIREMENTS_APPROVAL_STATUS_BY_PROJECT,
    UPDATE_ARCHITECTURE_DECISION_STATUS,
    UPDATE_ARCHITECTURE_PACKAGE_APPROVED,
    UPDATE_ARCHITECTURE_PACKAGE_CHANGES_REQUESTED,
    UPDATE_ARCHITECTURE_PACKAGE_INVALIDATED,
    UPDATE_ARCHITECTURE_PACKAGE_VALUES,
)


def insert_architecture_package(
    conn: DatabaseConnection,
    *,
    package_id: str,
    project_id: str,
    requirements_history_id: str | None,
    status: str,
    summary: str,
    stack_direction: str,
    data_model_direction: str,
    api_boundaries_json: str,
    testing_strategy: str,
    deployment_assumptions_json: str,
    security_assumptions_json: str,
    observability_assumptions_json: str,
    integration_list_json: str,
    approved_by: str | None,
    approved_at: str | None,
    created_at: str,
    updated_at: str,
) -> None:
    conn.execute(
        INSERT_ARCHITECTURE_PACKAGE,
        (
            package_id,
            project_id,
            requirements_history_id,
            status,
            summary,
            stack_direction,
            data_model_direction,
            api_boundaries_json,
            testing_strategy,
            deployment_assumptions_json,
            security_assumptions_json,
            observability_assumptions_json,
            integration_list_json,
            approved_by,
            approved_at,
            created_at,
            updated_at,
        ),
    )


def get_architecture_package(conn: DatabaseConnection, package_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_ARCHITECTURE_PACKAGE_BY_ID, (package_id,)).fetchone()


def list_architecture_packages(conn: DatabaseConnection, project_id: str | None = None) -> list[sqlite3.Row]:
    if project_id is None:
        return list(conn.execute(SELECT_ARCHITECTURE_PACKAGES).fetchall())
    return list(conn.execute(SELECT_ARCHITECTURE_PACKAGES_BY_PROJECT, (project_id,)).fetchall())


def get_latest_architecture_package_for_project(conn: DatabaseConnection, project_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_LATEST_ARCHITECTURE_PACKAGE_BY_PROJECT, (project_id,)).fetchone()


def update_architecture_package_values(
    conn: DatabaseConnection,
    *,
    package_id: str,
    summary: str,
    stack_direction: str,
    data_model_direction: str,
    api_boundaries_json: str,
    testing_strategy: str,
    deployment_assumptions_json: str,
    security_assumptions_json: str,
    observability_assumptions_json: str,
    integration_list_json: str,
    updated_at: str,
) -> None:
    conn.execute(
        UPDATE_ARCHITECTURE_PACKAGE_VALUES,
        (
            summary,
            stack_direction,
            data_model_direction,
            api_boundaries_json,
            testing_strategy,
            deployment_assumptions_json,
            security_assumptions_json,
            observability_assumptions_json,
            integration_list_json,
            updated_at,
            package_id,
        ),
    )


def mark_architecture_package_approved(
    conn: DatabaseConnection,
    *,
    package_id: str,
    approved_by: str,
    approved_at: str,
) -> None:
    conn.execute(UPDATE_ARCHITECTURE_PACKAGE_APPROVED, (approved_by, approved_at, approved_at, package_id))


def mark_architecture_package_changes_requested(
    conn: DatabaseConnection,
    *,
    package_id: str,
    updated_at: str,
) -> None:
    conn.execute(UPDATE_ARCHITECTURE_PACKAGE_CHANGES_REQUESTED, (updated_at, package_id))


def list_approved_architecture_packages_for_project(
    conn: DatabaseConnection,
    project_id: str,
) -> list[sqlite3.Row]:
    return list(conn.execute(SELECT_APPROVED_ARCHITECTURE_PACKAGES_BY_PROJECT, (project_id,)).fetchall())


def invalidate_architecture_packages(conn: DatabaseConnection, *, package_ids: list[str], updated_at: str) -> None:
    conn.executemany(UPDATE_ARCHITECTURE_PACKAGE_INVALIDATED, [(updated_at, package_id) for package_id in package_ids])


def insert_architecture_decision(
    conn: DatabaseConnection,
    *,
    decision_id: str,
    project_id: str,
    title: str,
    context: str,
    decision: str,
    consequences: str,
    alternatives_considered_json: str,
    status: str,
    owner: str | None,
    created_at: str,
    supersedes: str | None,
) -> None:
    conn.execute(
        INSERT_ARCHITECTURE_DECISION,
        (
            decision_id,
            project_id,
            title,
            context,
            decision,
            consequences,
            alternatives_considered_json,
            status,
            owner,
            created_at,
            supersedes,
        ),
    )


def get_architecture_decision(conn: DatabaseConnection, decision_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_ARCHITECTURE_DECISION_BY_ID, (decision_id,)).fetchone()


def list_architecture_decisions(conn: DatabaseConnection, project_id: str | None = None) -> list[sqlite3.Row]:
    if project_id is None:
        return list(conn.execute(SELECT_ARCHITECTURE_DECISIONS).fetchall())
    return list(conn.execute(SELECT_ARCHITECTURE_DECISIONS_BY_PROJECT, (project_id,)).fetchall())


def update_architecture_decision_status(conn: DatabaseConnection, *, decision_id: str, status: str) -> None:
    conn.execute(UPDATE_ARCHITECTURE_DECISION_STATUS, (status, decision_id))


def get_requirements_approval_status(conn: DatabaseConnection, project_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_REQUIREMENTS_APPROVAL_STATUS_BY_PROJECT, (project_id,)).fetchone()


def has_approvable_architecture_decision(conn: DatabaseConnection, project_id: str) -> bool:
    return conn.execute(SELECT_APPROVABLE_ARCHITECTURE_DECISION, (project_id,)).fetchone() is not None


def has_engineering_lead_architecture_review(conn: DatabaseConnection, package_id: str) -> bool:
    return conn.execute(SELECT_ENGINEERING_LEAD_ARCHITECTURE_REVIEW, (package_id,)).fetchone() is not None


def project_exists(conn: DatabaseConnection, project_id: str) -> bool:
    return conn.execute(SELECT_PROJECT_BY_ID, (project_id,)).fetchone() is not None


def get_latest_requirements_history_id(conn: DatabaseConnection, project_id: str) -> str | None:
    row = conn.execute(SELECT_LATEST_REQUIREMENTS_HISTORY_ID, (project_id,)).fetchone()
    return None if row is None else row["id"]


def insert_architecture_review(
    conn: DatabaseConnection,
    *,
    review_id: str,
    architecture_package_id: str,
    reviewer_role: str,
    verdict: str,
    findings_json: str,
    required_changes_json: str,
    risks_json: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_ARCHITECTURE_REVIEW,
        (
            review_id,
            architecture_package_id,
            reviewer_role,
            verdict,
            findings_json,
            required_changes_json,
            risks_json,
            created_at,
        ),
    )


def list_architecture_reviews(conn: DatabaseConnection, architecture_package_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(SELECT_ARCHITECTURE_REVIEWS_BY_PACKAGE, (architecture_package_id,)).fetchall())


def insert_architecture_package_revision(
    conn: DatabaseConnection,
    *,
    revision_id: str,
    architecture_package_id: str,
    project_id: str,
    version: int,
    supersedes_package_id: str | None,
    requirements_history_id: str | None,
    approval_id: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_ARCHITECTURE_PACKAGE_REVISION,
        (
            revision_id,
            architecture_package_id,
            project_id,
            version,
            supersedes_package_id,
            requirements_history_id,
            approval_id,
            created_at,
        ),
    )


def get_architecture_package_revision(conn: DatabaseConnection, revision_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_ARCHITECTURE_PACKAGE_REVISION_BY_ID, (revision_id,)).fetchone()


def list_architecture_package_revisions(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    architecture_package_id: str | None = None,
) -> list[sqlite3.Row]:
    clauses: list[str] = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if architecture_package_id is not None:
        clauses.append("architecture_package_id = ?")
        params.append(architecture_package_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(
        conn.execute(f"{SELECT_ARCHITECTURE_PACKAGE_REVISIONS_BASE} {where} ORDER BY project_id, version", params)
        .fetchall()
    )


def get_latest_architecture_package_approval_id(conn: DatabaseConnection, package_id: str) -> str | None:
    row = conn.execute(SELECT_LATEST_ARCHITECTURE_PACKAGE_APPROVAL, (package_id,)).fetchone()
    return None if row is None else row["id"]


def has_matching_architecture_package_approval(
    conn: DatabaseConnection,
    *,
    approval_id: str,
    package_id: str,
) -> bool:
    return conn.execute(SELECT_ARCHITECTURE_PACKAGE_APPROVAL, (approval_id, package_id)).fetchone() is not None


def get_architecture_package_project_id(conn: DatabaseConnection, package_id: str) -> str | None:
    row = conn.execute(SELECT_ARCHITECTURE_PACKAGE_PROJECT_ID, (package_id,)).fetchone()
    return None if row is None else row["project_id"]


def get_next_architecture_package_version(conn: DatabaseConnection, project_id: str) -> int:
    row = conn.execute(SELECT_NEXT_ARCHITECTURE_PACKAGE_VERSION, (project_id,)).fetchone()
    return int(row["next_version"])
