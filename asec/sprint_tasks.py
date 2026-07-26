from __future__ import annotations

import json
import sqlite3
import uuid

from .artifacts import now
from .audit import record_event
from .config import Config
from .models import SprintTaskCandidateCreate, TaskCreate
from .tasks import create_task


def create_sprint_task_candidate(
    conn: sqlite3.Connection,
    config: Config,
    candidate: SprintTaskCandidateCreate,
    *,
    actor: str = "operator",
) -> str:
    candidate.validate()
    plan = _require_sprint_plan(conn, candidate.sprint_plan_id)
    if plan["project_id"] != candidate.project_id:
        raise ValueError("sprint task candidate project must match sprint plan project")
    if candidate.team_boundary_id is not None:
        _require_matching_team_boundary(
            conn,
            team_boundary_id=candidate.team_boundary_id,
            architecture_package_id=plan["architecture_package_id"],
        )
    candidate_id = str(uuid.uuid4())
    timestamp = now()
    conn.execute(
        """
        INSERT INTO sprint_task_candidates
            (id, sprint_plan_id, project_id, team_boundary_id, title, goal, owner_role,
             owned_paths, dependencies, required_capabilities, acceptance_criteria,
             test_expectations, risk_notes, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            candidate_id,
            candidate.sprint_plan_id,
            candidate.project_id,
            candidate.team_boundary_id,
            candidate.title,
            candidate.goal,
            candidate.owner_role,
            json.dumps(candidate.owned_paths),
            json.dumps(candidate.dependencies),
            json.dumps(candidate.required_capabilities),
            json.dumps(candidate.acceptance_criteria),
            json.dumps(candidate.test_expectations),
            json.dumps(candidate.risk_notes),
            "draft",
            timestamp,
            timestamp,
        ),
    )
    _append_task_candidate_id(conn, candidate.sprint_plan_id, candidate_id, timestamp)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="sprint_task_candidate.created",
        target_type="sprint_task_candidate",
        target_id=candidate_id,
        metadata={
            "sprint_plan_id": candidate.sprint_plan_id,
            "project_id": candidate.project_id,
            "team_boundary_id": candidate.team_boundary_id,
            "status": "draft",
        },
    )
    return candidate_id


def get_sprint_task_candidate(conn: sqlite3.Connection, candidate_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM sprint_task_candidates WHERE id = ?", (candidate_id,)).fetchone()
    if row is None:
        raise ValueError(f"sprint task candidate not found: {candidate_id}")
    return row


def list_sprint_task_candidates(
    conn: sqlite3.Connection,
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
    return list(
        conn.execute(
            f"SELECT * FROM sprint_task_candidates {where} ORDER BY created_at",
            params,
        ).fetchall()
    )


def promote_sprint_task_candidates(
    conn: sqlite3.Connection,
    config: Config,
    sprint_plan_id: str,
    *,
    actor: str = "operator",
) -> list[str]:
    plan = _require_sprint_plan(conn, sprint_plan_id)
    if plan["status"] != "approved":
        raise ValueError("sprint task candidates can only be promoted from an approved sprint plan")
    candidates = list_sprint_task_candidates(conn, sprint_plan_id=sprint_plan_id)
    if not candidates:
        raise ValueError("sprint task promotion requires at least one task candidate")
    task_ids = []
    timestamp = now()
    for candidate in candidates:
        if candidate["status"] == "promoted" and candidate["promoted_task_id"]:
            task_ids.append(candidate["promoted_task_id"])
            continue
        task_id = create_task(
            conn,
            config,
            TaskCreate(
                project_id=candidate["project_id"],
                sprint_id=sprint_plan_id,
                title=candidate["title"],
                goal=candidate["goal"],
                owner_role=candidate["owner_role"],
                owned_paths=json.loads(candidate["owned_paths"]),
                acceptance_criteria=json.loads(candidate["acceptance_criteria"]),
                dependencies=json.loads(candidate["dependencies"]),
                required_capabilities=json.loads(candidate["required_capabilities"]),
                test_expectations=json.loads(candidate["test_expectations"]),
            ),
            actor=actor,
        )
        conn.execute(
            """
            UPDATE sprint_task_candidates
            SET status = 'promoted', promoted_task_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (task_id, timestamp, candidate["id"]),
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="sprint_task_candidate.promoted",
            target_type="sprint_task_candidate",
            target_id=candidate["id"],
            metadata={"sprint_plan_id": sprint_plan_id, "task_id": task_id},
        )
        task_ids.append(task_id)
    return task_ids


def _require_sprint_plan(conn: sqlite3.Connection, sprint_plan_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM sprint_plans WHERE id = ?", (sprint_plan_id,)).fetchone()
    if row is None:
        raise ValueError(f"sprint plan not found: {sprint_plan_id}")
    return row


def _require_matching_team_boundary(
    conn: sqlite3.Connection,
    *,
    team_boundary_id: str,
    architecture_package_id: str,
) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM team_boundaries WHERE id = ?", (team_boundary_id,)).fetchone()
    if row is None:
        raise ValueError(f"team boundary not found: {team_boundary_id}")
    if row["architecture_package_id"] != architecture_package_id:
        raise ValueError("sprint task candidate team boundary must match sprint plan architecture package")
    return row


def _append_task_candidate_id(
    conn: sqlite3.Connection,
    sprint_plan_id: str,
    candidate_id: str,
    updated_at: str,
) -> None:
    row = conn.execute(
        "SELECT task_candidate_ids FROM sprint_plans WHERE id = ?",
        (sprint_plan_id,),
    ).fetchone()
    task_candidate_ids = json.loads(row["task_candidate_ids"])
    task_candidate_ids.append(candidate_id)
    conn.execute(
        "UPDATE sprint_plans SET task_candidate_ids = ?, updated_at = ? WHERE id = ?",
        (json.dumps(task_candidate_ids), updated_at, sprint_plan_id),
    )
