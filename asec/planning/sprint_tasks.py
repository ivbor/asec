from __future__ import annotations

import json
import sqlite3
import uuid

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.control.models import TaskCreate
from asec.planning.models import SprintTaskCandidateCreate
from .storage.repositories import sprint_work as sprint_work_repo
from .task_packaging import validate_split_task_fallback
from ..control.tasks import create_task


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
    sprint_work_repo.insert_sprint_task_candidate(
        conn,
        candidate_id=candidate_id,
        sprint_plan_id=candidate.sprint_plan_id,
        project_id=candidate.project_id,
        team_boundary_id=candidate.team_boundary_id,
        title=candidate.title,
        goal=candidate.goal,
        owner_role=candidate.owner_role,
        owned_paths_json=json.dumps(candidate.owned_paths),
        dependencies_json=json.dumps(candidate.dependencies),
        required_capabilities_json=json.dumps(candidate.required_capabilities),
        acceptance_criteria_json=json.dumps(candidate.acceptance_criteria),
        test_expectations_json=json.dumps(candidate.test_expectations),
        risk_notes_json=json.dumps(candidate.risk_notes),
        status="draft",
        created_at=timestamp,
        updated_at=timestamp,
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
    row = sprint_work_repo.get_sprint_task_candidate(conn, candidate_id)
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
    return sprint_work_repo.list_sprint_task_candidates(
        conn,
        sprint_plan_id=sprint_plan_id,
        project_id=project_id,
        team_boundary_id=team_boundary_id,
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
    _validate_task_packaging_before_promotion(candidates)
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
        sprint_work_repo.mark_sprint_task_candidate_promoted(
            conn,
            candidate_id=candidate["id"],
            promoted_task_id=task_id,
            updated_at=timestamp,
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


def _validate_task_packaging_before_promotion(candidates: list[sqlite3.Row]) -> None:
    draft_candidates = [
        candidate
        for candidate in candidates
        if not (candidate["status"] == "promoted" and candidate["promoted_task_id"])
    ]
    issues = validate_split_task_fallback(draft_candidates)
    if issues:
        issue = issues[0]
        raise ValueError(
            "sprint task candidate packaging requires consolidation or split rationale: "
            f"candidate {issue.left_index} and candidate {issue.right_index}; "
            + "; ".join(issue.reasons)
        )


def _require_sprint_plan(conn: sqlite3.Connection, sprint_plan_id: str) -> sqlite3.Row:
    row = sprint_work_repo.get_sprint_plan(conn, sprint_plan_id)
    if row is None:
        raise ValueError(f"sprint plan not found: {sprint_plan_id}")
    return row


def _require_matching_team_boundary(
    conn: sqlite3.Connection,
    *,
    team_boundary_id: str,
    architecture_package_id: str,
) -> sqlite3.Row:
    row = sprint_work_repo.get_team_boundary(conn, team_boundary_id)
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
    row = sprint_work_repo.get_sprint_plan_task_candidate_ids(conn, sprint_plan_id)
    task_candidate_ids = json.loads(row["task_candidate_ids"])
    task_candidate_ids.append(candidate_id)
    sprint_work_repo.update_sprint_plan_task_candidate_ids(
        conn,
        sprint_plan_id=sprint_plan_id,
        task_candidate_ids_json=json.dumps(task_candidate_ids),
        updated_at=updated_at,
    )
