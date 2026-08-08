"""Worker-team record and internal-task lifecycle facade.

This module owns the persistent lifecycle for worker teams and their internal
tasks: create teams, create task records from prepared specs, list and fetch team
state, start/complete team tasks, and complete teams.

Team-lead decomposition, team-task prompt plans, terminal result artifacts, and
blocker consolidation live in adjacent modules and are re-exported here for the
existing worker-domain API.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from ..runtime.constants import WORKER_TEAM_STATUSES, WORKER_TEAM_TASK_STATUSES
from .storage.repositories import worker_teams as team_repo
from .team_results import aggregate_worker_team_result, consolidate_worker_team_blockers
from .team_specs import (
    DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS,
    WorkerTeamTaskSpec,
)
from .team_task_plans import worker_team_task_plan
from .team_validation import validate_task_spec, validate_task_specs_dependencies
from .team_views import team_dict, team_task_dict


def create_worker_team(
    conn: sqlite3.Connection,
    config: Config,
    *,
    task_id: str,
    team_lead_role: str = "team_lead",
    max_internal_tasks: int = DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS,
    started_by: str = "orchestrator",
    metadata: dict[str, Any] | None = None,
    actor: str = "orchestrator",
) -> str:
    task = team_repo.get_task(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    if max_internal_tasks < 1:
        raise ValueError("max_internal_tasks must be at least 1")
    team_id = str(uuid.uuid4())
    timestamp = now()
    team_repo.insert_worker_team(
        conn,
        team_id=team_id,
        task_id=task_id,
        project_id=task["project_id"],
        team_lead_role=team_lead_role,
        max_internal_tasks=max_internal_tasks,
        started_by=started_by,
        started_at=timestamp,
        metadata_json=json.dumps(metadata or {}, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.created",
        target_type="worker_team",
        target_id=team_id,
        metadata={
            "task_id": task_id,
            "project_id": task["project_id"],
            "team_lead_role": team_lead_role,
            "max_internal_tasks": max_internal_tasks,
        },
    )
    return team_id


def create_worker_team_tasks(
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_team_id: str,
    specs: list[WorkerTeamTaskSpec],
    actor: str = "team_lead",
) -> list[str]:
    team = team_repo.get_worker_team(conn, worker_team_id)
    if team is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    if not specs:
        raise ValueError("worker team requires at least one internal task")
    if len(specs) > team["max_internal_tasks"]:
        raise ValueError("worker team internal task limit exceeded")
    if team_repo.count_worker_team_tasks(conn, worker_team_id):
        raise ValueError("worker team tasks already exist")
    validate_task_specs_dependencies(specs)
    timestamp = now()
    ids: list[str] = []
    for sequence, spec in enumerate(specs, start=1):
        validate_task_spec(spec)
        team_task_id = str(uuid.uuid4())
        ids.append(team_task_id)
        team_repo.insert_worker_team_task(
            conn,
            team_task_id=team_task_id,
            worker_team_id=worker_team_id,
            task_id=team["task_id"],
            project_id=team["project_id"],
            sequence=sequence,
            title=spec.title,
            goal=spec.goal,
            owned_paths_json=json.dumps(spec.owned_paths),
            acceptance_criteria_json=json.dumps(spec.acceptance_criteria),
            test_expectations_json=json.dumps(spec.test_expectations),
            dependencies_json=json.dumps(spec.dependencies),
            assigned_role=spec.assigned_role,
            metadata_json=json.dumps(spec.metadata, sort_keys=True),
        )
    team_repo.set_worker_team_status(conn, worker_team_id=worker_team_id, status="planning")
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.decomposed",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata={"task_count": len(ids), "created_at": timestamp},
    )
    return ids


def attach_worker_team_decomposition_metadata(
    conn: sqlite3.Connection,
    *,
    worker_team_id: str,
    decomposition_source: str,
    model_invocation_id: str | None,
) -> None:
    row = team_repo.get_worker_team_metadata(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    metadata = json.loads(row["metadata"])
    metadata["decomposition_source"] = decomposition_source
    if model_invocation_id is not None:
        metadata["decomposition_model_invocation_id"] = model_invocation_id
    team_repo.update_worker_team_metadata(
        conn,
        worker_team_id=worker_team_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )


def get_worker_team(conn: sqlite3.Connection, worker_team_id: str) -> dict[str, Any]:
    row = team_repo.get_worker_team(conn, worker_team_id)
    if row is None:
        raise ValueError(f"worker team not found: {worker_team_id}")
    return team_dict(row)


def list_worker_teams(
    conn: sqlite3.Connection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None and status not in WORKER_TEAM_STATUSES:
        raise ValueError(f"invalid worker team status: {status}")
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [("project_id", project_id), ("task_id", task_id), ("status", status)]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    rows = team_repo.list_worker_teams(conn, clauses=clauses, params=params)
    return [team_dict(row) for row in rows]


def list_worker_team_tasks(
    conn: sqlite3.Connection,
    worker_team_id: str,
    *,
    status: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None and status not in WORKER_TEAM_TASK_STATUSES:
        raise ValueError(f"invalid worker team task status: {status}")
    clauses = ["worker_team_id = ?"]
    params = [worker_team_id]
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    rows = team_repo.list_worker_team_tasks(conn, worker_team_id=worker_team_id, clauses=clauses, params=params)
    return [team_task_dict(row) for row in rows]


def get_worker_team_task(conn: sqlite3.Connection, worker_team_task_id: str) -> dict[str, Any]:
    row = team_repo.get_worker_team_task(conn, worker_team_task_id)
    if row is None:
        raise ValueError(f"worker team task not found: {worker_team_task_id}")
    return team_task_dict(row)


def next_pending_worker_team_task(conn: sqlite3.Connection, worker_team_id: str) -> dict[str, Any] | None:
    ready_tasks = list_ready_worker_team_tasks(conn, worker_team_id, limit=1)
    return ready_tasks[0] if ready_tasks else None


def list_ready_worker_team_tasks(
    conn: sqlite3.Connection,
    worker_team_id: str,
    *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    rows = team_repo.list_all_worker_team_tasks(conn, worker_team_id)
    succeeded_titles = {row["title"] for row in rows if row["status"] == "succeeded"}
    succeeded_ids = {row["id"] for row in rows if row["status"] == "succeeded"}
    ready: list[dict[str, Any]] = []
    for row in rows:
        if row["status"] != "pending":
            continue
        dependencies = json.loads(row["dependencies"])
        if all(dependency in succeeded_titles or dependency in succeeded_ids for dependency in dependencies):
            ready.append(team_task_dict(row))
            if limit is not None and len(ready) >= limit:
                break
    return ready


def start_worker_team_task(
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_team_task_id: str,
    actor: str = "team_lead",
) -> None:
    _set_worker_team_task_status(conn, config, worker_team_task_id=worker_team_task_id, status="running", actor=actor)
    task = team_repo.get_worker_team_task_owner(conn, worker_team_task_id)
    if task is not None:
        team_repo.set_worker_team_status(conn, worker_team_id=task["worker_team_id"], status="running")


def complete_worker_team_task(
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_team_task_id: str,
    status: str,
    worker_subloop_id: str | None = None,
    result_ref: str | None = None,
    blocker: str | None = None,
    actor: str = "team_lead",
) -> None:
    if status not in WORKER_TEAM_TASK_STATUSES - {"pending", "running"}:
        raise ValueError(f"invalid terminal worker team task status: {status}")
    timestamp = now()
    team_repo.complete_worker_team_task(
        conn,
        worker_team_task_id=worker_team_task_id,
        status=status,
        worker_subloop_id=worker_subloop_id,
        result_ref=result_ref,
        blocker=blocker,
        completed_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team_task.completed",
        target_type="worker_team_task",
        target_id=worker_team_task_id,
        metadata={
            "status": status,
            "worker_subloop_id": worker_subloop_id,
            "result_ref": result_ref,
            "blocker": blocker,
        },
    )


def complete_worker_team(
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_team_id: str,
    status: str,
    actor: str = "team_lead",
) -> None:
    if status not in WORKER_TEAM_STATUSES - {"created", "planning", "running"}:
        raise ValueError(f"invalid terminal worker team status: {status}")
    timestamp = now()
    team_repo.complete_worker_team(conn, worker_team_id=worker_team_id, status=status, completed_at=timestamp)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team.completed",
        target_type="worker_team",
        target_id=worker_team_id,
        metadata={"status": status},
    )


def _set_worker_team_task_status(
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_team_task_id: str,
    status: str,
    actor: str,
) -> None:
    if status not in WORKER_TEAM_TASK_STATUSES:
        raise ValueError(f"invalid worker team task status: {status}")
    timestamp = now()
    team_repo.set_worker_team_task_started_status(
        conn,
        worker_team_task_id=worker_team_task_id,
        status=status,
        started_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_team_task.status_changed",
        target_type="worker_team_task",
        target_id=worker_team_task_id,
        metadata={"status": status},
    )
