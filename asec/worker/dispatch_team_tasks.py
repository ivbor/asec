"""Worker-team decomposition and internal task selection.

This module bridges parent dispatch tasks to scoped worker-team tasks. It
resumes active teams when possible, asks the model-backed team-lead path for
new decomposition when needed, persists internal task slices, and marks selected
team tasks running before the worker-team subgraph executes them.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from ..model_clients.base import ModelClient
from ..planning.team_plans import (
    ensure_engineering_team_plan,
    list_ready_team_packages,
    mark_team_package_started,
)
from ..runtime.config import Config
from .dispatch_team_recovery import (
    has_resumable_worker_team,
    select_resumable_running_team_tasks,
    team_task_status_from_subloop_status,
)
from .dispatch_team_results import (
    handle_worker_team_without_ready_tasks,
    record_worker_team_slice_result,
)
from .dispatch_team_selection import select_parallel_ready_team_packages, select_parallel_ready_team_tasks
from .worker_teams import (
    attach_worker_team_decomposition_metadata,
    create_worker_team,
    create_worker_team_tasks,
    list_worker_teams,
    replan_worker_team_if_requested,
    start_worker_team_task,
)
from .team_decomposition import decompose_worker_team_package_with_model, decompose_worker_team_task_with_model


def prepare_worker_team_slice(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    plan: str | dict[str, object] | list[object] | None,
    team_lead_client: ModelClient,
    actor: str,
) -> tuple[str, dict[str, object]]:
    worker_team_id, team_tasks = prepare_worker_team_slices(
        conn,
        config,
        task_id=task_id,
        plan=plan,
        team_lead_client=team_lead_client,
        max_slices=1,
        actor=actor,
    )
    return worker_team_id, team_tasks[0]


def prepare_engineering_team_assignments(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    plan: str | dict[str, object] | list[object] | None,
    engineering_lead_client: ModelClient,
    max_parallel_teams: int,
    actor: str,
) -> list[tuple[str, dict[str, object]]]:
    existing_teams = list_worker_teams(conn, task_id=task_id)
    active_teams = [team for team in existing_teams if team["status"] in {"created", "planning", "running"}]
    if active_teams:
        assignments: list[tuple[str, dict[str, object]]] = []
        for team in active_teams:
            remaining_capacity = max_parallel_teams - len(assignments)
            if remaining_capacity <= 0:
                break
            replan_worker_team_if_requested(
                conn,
                config,
                worker_team_id=team["id"],
                team_lead_client=engineering_lead_client,
                actor="team_lead",
            )
            ready_tasks = select_parallel_ready_team_tasks(conn, team["id"], limit=remaining_capacity)
            if not ready_tasks:
                resumable = select_resumable_running_team_tasks(conn, team["id"], limit=remaining_capacity)
                if resumable:
                    assignments.extend((team["id"], team_task) for team_task in resumable)
                elif handle_worker_team_without_ready_tasks(conn, config, worker_team_id=team["id"]):
                    continue
            else:
                for team_task in ready_tasks:
                    start_worker_team_task(conn, config, worker_team_task_id=team_task["id"], actor="team_lead")
                    assignments.append((team["id"], team_task))
            if len(assignments) >= max_parallel_teams:
                break
        if assignments:
            return assignments

    team_plan = ensure_engineering_team_plan(
        conn,
        config,
        task_id=task_id,
        client=engineering_lead_client,
        max_parallel_teams=max_parallel_teams,
        actor="engineering_lead",
    )
    packages = select_parallel_ready_team_packages(
        list_ready_team_packages(conn, team_plan["id"], limit=max_parallel_teams),
        limit=max_parallel_teams,
    )
    if not packages:
        raise ValueError("engineering team plan has no ready team package")
    assignments = []
    for package in packages:
        worker_team_id = create_worker_team(
            conn,
            config,
            task_id=task_id,
            team_lead_role=package["team_lead_role"],
            started_by=actor,
            metadata={
                "mode": "engineering_team_package",
                "parent_plan": plan,
                "engineering_team_plan_id": team_plan["id"],
                "engineering_team_package_id": package["id"],
            },
            actor=actor,
        )
        mark_team_package_started(
            conn,
            config,
            package_id=package["id"],
            worker_team_id=worker_team_id,
            actor="engineering_lead",
        )
        specs, invocation_id = decompose_worker_team_package_with_model(
            conn,
            config,
            task_id=task_id,
            package=package,
            team_plan=team_plan,
            client=engineering_lead_client,
            actor="team_lead",
        )
        attach_worker_team_decomposition_metadata(
            conn,
            worker_team_id=worker_team_id,
            decomposition_source="model_package",
            model_invocation_id=invocation_id,
        )
        create_worker_team_tasks(
            conn,
            config,
            worker_team_id=worker_team_id,
            specs=specs,
            actor="team_lead",
        )
        ready_tasks = select_parallel_ready_team_tasks(
            conn,
            worker_team_id,
            limit=max_parallel_teams - len(assignments),
        )
        for team_task in ready_tasks:
            start_worker_team_task(conn, config, worker_team_task_id=team_task["id"], actor="team_lead")
            assignments.append((worker_team_id, team_task))
        if len(assignments) >= max_parallel_teams:
            break
    return assignments


def prepare_worker_team_slices(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    plan: str | dict[str, object] | list[object] | None,
    team_lead_client: ModelClient,
    max_slices: int,
    actor: str,
) -> tuple[str, list[dict[str, object]]]:
    existing_teams = list_worker_teams(conn, task_id=task_id)
    active_teams = [team for team in existing_teams if team["status"] in {"created", "planning", "running"}]
    if active_teams:
        worker_team_id = active_teams[-1]["id"]
        replan_worker_team_if_requested(
            conn,
            config,
            worker_team_id=worker_team_id,
            team_lead_client=team_lead_client,
            actor="team_lead",
        )
    else:
        worker_team_id = create_decomposed_worker_team(
            conn,
            config,
            task_id=task_id,
            plan=plan,
            team_lead_client=team_lead_client,
            actor=actor,
        )
    ready_team_tasks = select_parallel_ready_team_tasks(conn, worker_team_id, limit=max_slices)
    if not ready_team_tasks:
        resumable = select_resumable_running_team_tasks(conn, worker_team_id, limit=max_slices)
        if resumable:
            return worker_team_id, resumable
        if handle_worker_team_without_ready_tasks(conn, config, worker_team_id=worker_team_id):
            worker_team_id = create_decomposed_worker_team(
                conn,
                config,
                task_id=task_id,
                plan=plan,
                team_lead_client=team_lead_client,
                actor=actor,
            )
            ready_team_tasks = select_parallel_ready_team_tasks(conn, worker_team_id, limit=max_slices)
        if not ready_team_tasks:
            raise ValueError("worker team has no pending internal task")
    for team_task in ready_team_tasks:
        start_worker_team_task(conn, config, worker_team_task_id=team_task["id"], actor="team_lead")
    return worker_team_id, ready_team_tasks


def create_decomposed_worker_team(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    plan: str | dict[str, object] | list[object] | None,
    team_lead_client: ModelClient,
    actor: str,
) -> str:
    worker_team_id = create_worker_team(
        conn,
        config,
        task_id=task_id,
        started_by=actor,
        metadata={"mode": "dispatcher_worker_team", "parent_plan": plan},
        actor=actor,
    )
    specs, invocation_id = decompose_worker_team_task_with_model(
        conn,
        config,
        task_id=task_id,
        client=team_lead_client,
    )
    attach_worker_team_decomposition_metadata(
        conn,
        worker_team_id=worker_team_id,
        decomposition_source="model",
        model_invocation_id=invocation_id,
    )
    create_worker_team_tasks(conn, config, worker_team_id=worker_team_id, specs=specs, actor="team_lead")
    return worker_team_id
