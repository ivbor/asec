"""Worker-team decomposition and internal task selection.

This module bridges parent dispatch tasks to scoped worker-team tasks. It
resumes active teams when possible, asks the model-backed team-lead path for
new decomposition when needed, persists internal task slices, and marks selected
team tasks running before the worker-team subgraph executes them.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import json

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
from .team_specs import DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS, WorkerTeamTaskSpec


async def prepare_worker_team_slice(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    plan: str | dict[str, object] | list[object] | None,
    team_lead_client: ModelClient,
    actor: str,
) -> tuple[str, dict[str, object]]:
    worker_team_id, team_tasks = await prepare_worker_team_slices(
        conn,
        config,
        task_id=task_id,
        plan=plan,
        team_lead_client=team_lead_client,
        max_slices=1,
        actor=actor,
    )
    return worker_team_id, team_tasks[0]


async def prepare_engineering_team_assignments(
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
            await replan_worker_team_if_requested(
                conn,
                config,
                worker_team_id=team["id"],
                team_lead_client=engineering_lead_client,
                actor="team_lead",
            )
            ready_tasks = select_parallel_ready_team_tasks(conn, team["id"], limit=remaining_capacity, config=config)
            if not ready_tasks:
                resumable = select_resumable_running_team_tasks(conn, team["id"], limit=remaining_capacity)
                if resumable:
                    assignments.extend((team["id"], team_task) for team_task in resumable)
                elif await handle_worker_team_without_ready_tasks(conn, config, worker_team_id=team["id"]):
                    continue
            else:
                for team_task in ready_tasks:
                    start_worker_team_task(conn, config, worker_team_task_id=team_task["id"], actor="team_lead")
                    assignments.append((team["id"], team_task))
                _commit_best_effort(conn)
            if len(assignments) >= max_parallel_teams:
                break
        if assignments:
            return assignments

    team_plan = await ensure_engineering_team_plan(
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
        max_internal_tasks = _max_internal_tasks_for_package(package)
        worker_team_id = create_worker_team(
            conn,
            config,
            task_id=task_id,
            team_lead_role=package["team_lead_role"],
            max_internal_tasks=max_internal_tasks,
            started_by=actor,
            metadata={
                "mode": "engineering_team_package",
                "parent_plan": plan,
                "engineering_team_plan_id": team_plan["id"],
                "engineering_team_package_id": package["id"],
                "decomposition_limit": max_internal_tasks,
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
        _commit_best_effort(conn)
        specs, invocation_id = await decompose_worker_team_package_with_model(
            conn,
            config,
            task_id=task_id,
            package=package,
            team_plan=team_plan,
            client=engineering_lead_client,
            max_internal_tasks=max_internal_tasks,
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
            config=config,
        )
        for team_task in ready_tasks:
            start_worker_team_task(conn, config, worker_team_task_id=team_task["id"], actor="team_lead")
            assignments.append((worker_team_id, team_task))
        _commit_best_effort(conn)
        if len(assignments) >= max_parallel_teams:
            break
    return assignments


async def prepare_worker_team_slices(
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
        await replan_worker_team_if_requested(
            conn,
            config,
            worker_team_id=worker_team_id,
            team_lead_client=team_lead_client,
            actor="team_lead",
        )
    else:
        worker_team_id = await create_decomposed_worker_team(
            conn,
            config,
            task_id=task_id,
            plan=plan,
            team_lead_client=team_lead_client,
            actor=actor,
        )
    ready_team_tasks = select_parallel_ready_team_tasks(conn, worker_team_id, limit=max_slices, config=config)
    if not ready_team_tasks:
        resumable = select_resumable_running_team_tasks(conn, worker_team_id, limit=max_slices)
        if resumable:
            return worker_team_id, resumable
        if await handle_worker_team_without_ready_tasks(conn, config, worker_team_id=worker_team_id):
            worker_team_id = await create_decomposed_worker_team(
                conn,
                config,
                task_id=task_id,
                plan=plan,
                team_lead_client=team_lead_client,
                actor=actor,
            )
            ready_team_tasks = select_parallel_ready_team_tasks(conn, worker_team_id, limit=max_slices, config=config)
        if not ready_team_tasks:
            raise ValueError("worker team has no pending internal task")
    for team_task in ready_team_tasks:
        start_worker_team_task(conn, config, worker_team_task_id=team_task["id"], actor="team_lead")
    _commit_best_effort(conn)
    return worker_team_id, ready_team_tasks


async def create_decomposed_worker_team(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    plan: str | dict[str, object] | list[object] | None,
    team_lead_client: ModelClient,
    actor: str,
) -> str:
    task = _task_row(conn, task_id)
    max_internal_tasks = _max_internal_tasks_for_task(task)
    direct_spec = _direct_task_spec(task)
    if direct_spec is None:
        specs, invocation_id = await decompose_worker_team_task_with_model(
            conn,
            config,
            task_id=task_id,
            client=team_lead_client,
            max_internal_tasks=max_internal_tasks,
        )
    worker_team_id = create_worker_team(
        conn,
        config,
        task_id=task_id,
        max_internal_tasks=max_internal_tasks,
        started_by=actor,
        metadata={
            "mode": "dispatcher_worker_team",
            "parent_plan": plan,
            "decomposition_limit": max_internal_tasks,
        },
        actor=actor,
    )
    if direct_spec is not None:
        decomposition_source = str(direct_spec.metadata.get("decomposition_source") or "direct_compact_task")
        attach_worker_team_decomposition_metadata(
            conn,
            worker_team_id=worker_team_id,
            decomposition_source=decomposition_source,
            model_invocation_id=None,
        )
        create_worker_team_tasks(conn, config, worker_team_id=worker_team_id, specs=[direct_spec], actor="team_lead")
        _commit_best_effort(conn)
        return worker_team_id
    attach_worker_team_decomposition_metadata(
        conn,
        worker_team_id=worker_team_id,
        decomposition_source="model",
        model_invocation_id=invocation_id,
    )
    create_worker_team_tasks(conn, config, worker_team_id=worker_team_id, specs=specs, actor="team_lead")
    _commit_best_effort(conn)
    return worker_team_id


def _commit_best_effort(conn: DatabaseConnection) -> None:
    try:
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise


def _task_row(conn: DatabaseConnection, task_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise ValueError(f"task not found: {task_id}")
    return row


def _direct_task_spec(task: sqlite3.Row) -> WorkerTeamTaskSpec | None:
    if _is_small_bugfix_task(task):
        decomposition_source = "direct_small_task"
        split_reason = "small bugfix single-worker fast path"
    elif _is_compact_single_worker_task(task):
        decomposition_source = "direct_compact_task"
        split_reason = "compact cohesive task single-worker fast path"
    else:
        return None
    owned_paths = json.loads(task["owned_paths"])
    return WorkerTeamTaskSpec(
        title=str(task["title"]),
        goal=str(task["goal"]),
        owned_paths=owned_paths,
        acceptance_criteria=json.loads(task["acceptance_criteria"]),
        test_expectations=json.loads(task["test_expectations"]),
        assigned_role=str(task["owner_role"]),
        metadata={
            "decomposition_source": decomposition_source,
            "validation_scope": "parent",
            "estimated_reads": min(max(len(owned_paths), 1), 4),
            "estimated_writes": min(max(len(owned_paths), 1), 2),
            "split_reason": split_reason,
        },
    )


def uses_direct_single_worker_path(task: sqlite3.Row) -> bool:
    return _direct_task_spec(task) is not None


def _is_small_bugfix_task(task: sqlite3.Row) -> bool:
    text = f"{task['title']} {task['goal']}".lower()
    owned_paths = json.loads(task["owned_paths"])
    acceptance = json.loads(task["acceptance_criteria"])
    tests = json.loads(task["test_expectations"])
    return (
        any(term in text for term in ("bug", "fix", "regression"))
        and not any(term in text for term in ("upgrade", "greenfield", "from scratch", "build entire", "new program"))
        and len(owned_paths) <= 2
        and len(acceptance) <= 3
        and len(tests) <= 2
    )


def _is_compact_single_worker_task(task: sqlite3.Row) -> bool:
    text = f"{task['title']} {task['goal']}".lower()
    owned_paths = json.loads(task["owned_paths"])
    acceptance = json.loads(task["acceptance_criteria"])
    tests = json.loads(task["test_expectations"])
    if any(term in text for term in ("refactor", "migration", "distributed", "multi-service", "platform")):
        return False
    compact_greenfield = any(
        term in text
        for term in ("from scratch", "greenfield", "new program", "build entire", "create", "build")
    )
    compact_upgrade = any(term in text for term in ("upgrade", "extend", "feature"))
    compact_repair = any(term in text for term in ("follow-up", "repair", "gate validation", "baseline", "continuity"))
    medium_single_package_upgrade = "substantial" in text and compact_upgrade and len(owned_paths) == 1
    acceptance_limit = 4 if compact_repair else 7 if compact_greenfield else 8 if medium_single_package_upgrade else 6
    owned_path_limit = 6 if compact_repair else 2
    return (
        (compact_greenfield or compact_upgrade or compact_repair)
        and len(owned_paths) <= owned_path_limit
        and len(acceptance) <= acceptance_limit
        and len(tests) <= 2
    )


def _max_internal_tasks_for_task(task: sqlite3.Row) -> int:
    text = f"{task['title']} {task['goal']}".lower()
    acceptance_count = len(json.loads(task["acceptance_criteria"]))
    owned_path_count = len(json.loads(task["owned_paths"]))
    if _is_small_bugfix_task(task) or _is_compact_single_worker_task(task):
        return 1
    if any(term in text for term in ("from scratch", "greenfield", "new program", "build entire")):
        return min(DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS, max(4, min(5, acceptance_count + owned_path_count)))
    if any(term in text for term in ("upgrade", "extend", "substantial", "feature")):
        return min(DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS, max(4, min(6, acceptance_count + 2)))
    return min(DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS, max(3, min(5, acceptance_count + owned_path_count)))


def _max_internal_tasks_for_package(package: dict[str, object]) -> int:
    metadata = package.get("metadata") if isinstance(package.get("metadata"), dict) else {}
    estimated = metadata.get("estimated_worker_slices")
    if isinstance(estimated, bool) or not isinstance(estimated, int) or estimated < 1:
        return DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS
    # The team decomposition parser may append one final parent-validation
    # slice after implementation slices. Preserve that slot while still
    # honoring the engineering lead's package-size estimate.
    return min(DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS, estimated + 1)
