from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from ..sql.sprint_work import (
    INSERT_SPRINT_PLAN,
    INSERT_SPRINT_TASK_CANDIDATE,
    INSERT_TEAM_BOUNDARY,
    SELECT_ARCHITECTURE_PACKAGE_REVISION_BY_ID,
    SELECT_LATEST_CAPABILITY_REPORT_BY_PLAN,
    SELECT_SPRINT_PLAN_BY_ID,
    SELECT_SPRINT_PLANS_BASE,
    SELECT_SPRINT_PLAN_TASK_CANDIDATE_IDS,
    SELECT_SPRINT_TASK_CANDIDATE_BY_ID,
    SELECT_SPRINT_TASK_CANDIDATES_BASE,
    SELECT_SPRINT_TASK_CANDIDATES_BY_PLAN,
    SELECT_TEAM_BOUNDARIES_BY_ARCHITECTURE_PACKAGE,
    SELECT_TEAM_BOUNDARY_BY_ID,
    UPDATE_SPRINT_PLAN_APPROVED,
    UPDATE_SPRINT_PLAN_TASK_CANDIDATE_IDS,
    UPDATE_SPRINT_TASK_CANDIDATE_PROMOTED,
)


def insert_sprint_plan(
    conn: DatabaseConnection,
    *,
    plan_id: str,
    project_id: str,
    architecture_package_id: str,
    architecture_revision_id: str,
    number: int,
    goal: str,
    status: str,
    task_candidate_ids_json: str,
    capacity_budget: str | None,
    token_budget: int | None,
    approved_by: str | None,
    approved_at: str | None,
    created_at: str,
    updated_at: str,
) -> None:
    conn.execute(
        INSERT_SPRINT_PLAN,
        (
            plan_id,
            project_id,
            architecture_package_id,
            architecture_revision_id,
            number,
            goal,
            status,
            task_candidate_ids_json,
            capacity_budget,
            token_budget,
            approved_by,
            approved_at,
            created_at,
            updated_at,
        ),
    )


def get_sprint_plan(conn: DatabaseConnection, plan_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_SPRINT_PLAN_BY_ID, (plan_id,)).fetchone()


def list_sprint_plans(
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
    return list(conn.execute(f"{SELECT_SPRINT_PLANS_BASE} {where} ORDER BY project_id, number", params).fetchall())


def mark_sprint_plan_approved(
    conn: DatabaseConnection,
    *,
    plan_id: str,
    approved_by: str,
    approved_at: str,
) -> None:
    conn.execute(UPDATE_SPRINT_PLAN_APPROVED, (approved_by, approved_at, approved_at, plan_id))


def get_architecture_package_revision(conn: DatabaseConnection, revision_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_ARCHITECTURE_PACKAGE_REVISION_BY_ID, (revision_id,)).fetchone()


def list_sprint_task_candidates_for_plan(conn: DatabaseConnection, sprint_plan_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(SELECT_SPRINT_TASK_CANDIDATES_BY_PLAN, (sprint_plan_id,)).fetchall())


def get_latest_capability_report(conn: DatabaseConnection, sprint_plan_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_LATEST_CAPABILITY_REPORT_BY_PLAN, (sprint_plan_id,)).fetchone()


def insert_sprint_task_candidate(
    conn: DatabaseConnection,
    *,
    candidate_id: str,
    sprint_plan_id: str,
    project_id: str,
    team_boundary_id: str | None,
    title: str,
    goal: str,
    owner_role: str,
    owned_paths_json: str,
    dependencies_json: str,
    required_capabilities_json: str,
    acceptance_criteria_json: str,
    test_expectations_json: str,
    risk_notes_json: str,
    status: str,
    created_at: str,
    updated_at: str,
) -> None:
    conn.execute(
        INSERT_SPRINT_TASK_CANDIDATE,
        (
            candidate_id,
            sprint_plan_id,
            project_id,
            team_boundary_id,
            title,
            goal,
            owner_role,
            owned_paths_json,
            dependencies_json,
            required_capabilities_json,
            acceptance_criteria_json,
            test_expectations_json,
            risk_notes_json,
            status,
            created_at,
            updated_at,
        ),
    )


def get_sprint_task_candidate(conn: DatabaseConnection, candidate_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_SPRINT_TASK_CANDIDATE_BY_ID, (candidate_id,)).fetchone()


def list_sprint_task_candidates(
    conn: DatabaseConnection,
    *,
    sprint_plan_id: str | None = None,
    project_id: str | None = None,
    team_boundary_id: str | None = None,
) -> list[sqlite3.Row]:
    clauses: list[str] = []
    params: list[str] = []
    if sprint_plan_id is not None:
        clauses.append("sprint_plan_id = ?")
        params.append(sprint_plan_id)
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if team_boundary_id is not None:
        clauses.append("team_boundary_id = ?")
        params.append(team_boundary_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(f"{SELECT_SPRINT_TASK_CANDIDATES_BASE} {where} ORDER BY created_at", params).fetchall())


def mark_sprint_task_candidate_promoted(
    conn: DatabaseConnection,
    *,
    candidate_id: str,
    promoted_task_id: str,
    updated_at: str,
) -> None:
    conn.execute(UPDATE_SPRINT_TASK_CANDIDATE_PROMOTED, (promoted_task_id, updated_at, candidate_id))


def get_team_boundary(conn: DatabaseConnection, team_boundary_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_TEAM_BOUNDARY_BY_ID, (team_boundary_id,)).fetchone()


def get_sprint_plan_task_candidate_ids(conn: DatabaseConnection, sprint_plan_id: str) -> sqlite3.Row | None:
    return conn.execute(SELECT_SPRINT_PLAN_TASK_CANDIDATE_IDS, (sprint_plan_id,)).fetchone()


def update_sprint_plan_task_candidate_ids(
    conn: DatabaseConnection,
    *,
    sprint_plan_id: str,
    task_candidate_ids_json: str,
    updated_at: str,
) -> None:
    conn.execute(UPDATE_SPRINT_PLAN_TASK_CANDIDATE_IDS, (task_candidate_ids_json, updated_at, sprint_plan_id))


def insert_team_boundary(
    conn: DatabaseConnection,
    *,
    boundary_id: str,
    architecture_package_id: str,
    name: str,
    responsibilities_json: str,
    owned_paths_json: str,
    interfaces_json: str,
    dependencies_json: str,
    risks_json: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_TEAM_BOUNDARY,
        (
            boundary_id,
            architecture_package_id,
            name,
            responsibilities_json,
            owned_paths_json,
            interfaces_json,
            dependencies_json,
            risks_json,
            created_at,
        ),
    )


def list_team_boundaries(conn: DatabaseConnection, architecture_package_id: str) -> list[sqlite3.Row]:
    return list(conn.execute(SELECT_TEAM_BOUNDARIES_BY_ARCHITECTURE_PACKAGE, (architecture_package_id,)).fetchall())
