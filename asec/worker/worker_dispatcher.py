"""Sprint/task dispatch facade for worker-team execution.

This module is the worker domain entrypoint called by the main graph or CLI.
It selects runnable tasks, owns dispatch-level path locks, starts and completes
sprint-worker-run records, and delegates actual branch execution to
``dispatch_execution``.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import uuid
from typing import Callable

from ..monitoring.audit import record_event
from ..runtime.config import Config
from ..storage.db import transaction
from ..tools.locks import acquire_locks, expire_locks, release_locks
from ..model_clients.base import ModelClient
from .storage.repositories import worker_dispatcher as dispatcher_repo
from ..tracing import TraceContext
from .dispatch_locks import lock_keys_for_rows, owned_paths_for_rows, overlapping_locked_paths
from .dispatch_results import (
    DispatchSkippedTask,
    WorkerDispatchResult,
)
from .dispatch_team_tasks import (
    has_resumable_worker_team,
)
from .dispatch_execution import execute_selected_tasks
from .dispatch_execution import execute_selected_tasks_async
from .dispatch_selection import candidate_tasks, dispatch_grouping, select_dispatchable_tasks
from .sprint_worker_runs import (
    complete_sprint_worker_run,
    create_sprint_worker_run,
    get_sprint_worker_run as get_sprint_worker_run_record,
    list_sprint_worker_runs as list_sprint_worker_run_records,
)


ClientFactory = Callable[[], ModelClient]


def dispatch_parallel_workers(
    conn: DatabaseConnection,
    config: Config,
    *,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    task_ids: list[str] | None = None,
    project_id: str | None = None,
    sprint_plan_id: str | None = None,
    max_workers: int = 2,
    plan: str | dict[str, object] | list[object] | None = None,
    actor: str = "dispatcher",
    execute_metadata: dict[str, object] | None = None,
    lock_ttl_seconds: int = 1800,
    isolate_worktrees: bool = True,
    worktree_base_ref: str = "HEAD",
    enforce_tool_loop: bool = True,
    max_tool_rounds: int = 3,
) -> WorkerDispatchResult:
    if max_workers < 1:
        raise ValueError("max_workers must be at least 1")
    if team_lead_client_factory is None:
        raise ValueError("worker dispatch requires team_lead_client_factory")
    rows = candidate_tasks(conn, task_ids=task_ids, project_id=project_id, sprint_plan_id=sprint_plan_id)
    if not rows:
        return WorkerDispatchResult(
            sprint_worker_run_id=None,
            selected_task_ids=[],
            skipped_tasks=[],
            task_results=[],
            max_workers=max_workers,
        )
    grouping = dispatch_grouping(conn, rows, project_id=project_id, sprint_plan_id=sprint_plan_id)

    selected, skipped = select_dispatchable_tasks(conn, rows, limit=max_workers)
    lock_keys = lock_keys_for_rows(selected)
    owner = f"{actor}:parallel-dispatch"
    sprint_worker_run_id = str(uuid.uuid4())
    lock_trace_context = TraceContext(project_id=grouping["project_id"]).with_lock(sprint_worker_run_id)
    with transaction(conn):
        create_sprint_worker_run(
            conn,
            config,
            sprint_worker_run_id=sprint_worker_run_id,
            grouping=grouping,
            max_workers=max_workers,
            started_by=actor,
            metadata=execute_metadata or {"mode": "parallel_dispatch"},
            actor=actor,
        )
        expire_locks(conn)
        overlapping = overlapping_locked_paths(conn, owned_paths_for_rows(selected))
        if overlapping:
            skipped.extend(DispatchSkippedTask(task_id=row["id"], reason=f"owned path is locked: {overlapping}") for row in selected)
            selected = []
            lock_keys = []
        elif lock_keys and not acquire_locks(
            conn,
            lock_keys,
            owner,
            ttl_seconds=lock_ttl_seconds,
            trace_context=lock_trace_context,
            actor=actor,
            source="worker_dispatcher",
        ):
            skipped.extend(DispatchSkippedTask(task_id=row["id"], reason="owned path lock could not be acquired") for row in selected)
            selected = []
            lock_keys = []
        record_event(
            conn,
            config,
            actor=actor,
            event_type="worker_dispatch.started",
            target_type="worker_dispatch",
            target_id=sprint_worker_run_id,
            metadata={
                "selected_task_ids": [row["id"] for row in selected],
                "skipped_tasks": [task.__dict__ for task in skipped],
                "max_workers": max_workers,
                "dispatch_owner": owner,
            },
        )

    selected_task_ids = [row["id"] for row in selected]
    concurrent_owned_paths = owned_paths_for_rows(selected)
    try:
        task_results = execute_selected_tasks(
            config,
            selected,
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            plan=plan,
            actor=actor,
            execute_metadata=execute_metadata,
            concurrent_owned_paths=concurrent_owned_paths,
            max_workers=max_workers,
            isolate_worktrees=isolate_worktrees,
            worktree_base_ref=worktree_base_ref,
            enforce_tool_loop=enforce_tool_loop,
            max_tool_rounds=max_tool_rounds,
            sprint_plan_id=grouping["sprint_plan_id"],
        )
    finally:
        with transaction(conn):
            release_locks(conn, lock_keys, owner, trace_context=lock_trace_context, actor=actor, source="worker_dispatcher")

    with transaction(conn):
        complete_sprint_worker_run(
            conn,
            config,
            sprint_worker_run_id=sprint_worker_run_id,
            selected_task_ids=selected_task_ids,
            skipped_tasks=skipped,
            task_results=task_results,
            actor=actor,
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="worker_dispatch.completed",
            target_type="worker_dispatch",
            target_id=sprint_worker_run_id,
            metadata={
                "selected_task_ids": selected_task_ids,
                "skipped_tasks": [task.__dict__ for task in skipped],
                "task_results": [result.__dict__ for result in task_results],
                "dispatch_owner": owner,
            },
        )

    return WorkerDispatchResult(
        sprint_worker_run_id=sprint_worker_run_id,
        selected_task_ids=selected_task_ids,
        skipped_tasks=skipped,
        task_results=task_results,
        max_workers=max_workers,
    )


async def dispatch_parallel_workers_async(
    conn: DatabaseConnection,
    config: Config,
    *,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    task_ids: list[str] | None = None,
    project_id: str | None = None,
    sprint_plan_id: str | None = None,
    max_workers: int = 2,
    plan: str | dict[str, object] | list[object] | None = None,
    actor: str = "dispatcher",
    execute_metadata: dict[str, object] | None = None,
    lock_ttl_seconds: int = 1800,
    isolate_worktrees: bool = True,
    worktree_base_ref: str = "HEAD",
    enforce_tool_loop: bool = False,
    max_tool_rounds: int = 3,
) -> WorkerDispatchResult:
    if max_workers < 1:
        raise ValueError("max_workers must be at least 1")
    if team_lead_client_factory is None:
        raise ValueError("worker dispatch requires team_lead_client_factory")
    rows = candidate_tasks(conn, task_ids=task_ids, project_id=project_id, sprint_plan_id=sprint_plan_id)
    if not rows:
        return WorkerDispatchResult(
            sprint_worker_run_id=None,
            selected_task_ids=[],
            skipped_tasks=[],
            task_results=[],
            max_workers=max_workers,
        )
    grouping = dispatch_grouping(conn, rows, project_id=project_id, sprint_plan_id=sprint_plan_id)

    selected, skipped = select_dispatchable_tasks(conn, rows, limit=max_workers)
    lock_keys = lock_keys_for_rows(selected)
    owner = f"{actor}:async-parallel-dispatch"
    sprint_worker_run_id = str(uuid.uuid4())
    lock_trace_context = TraceContext(project_id=grouping["project_id"]).with_lock(sprint_worker_run_id)
    async_execute_metadata = {**(execute_metadata or {"mode": "async_parallel_dispatch"}), "execution_mode": "async"}
    with transaction(conn):
        create_sprint_worker_run(
            conn,
            config,
            sprint_worker_run_id=sprint_worker_run_id,
            grouping=grouping,
            max_workers=max_workers,
            started_by=actor,
            metadata=async_execute_metadata,
            actor=actor,
        )
        expire_locks(conn)
        overlapping = overlapping_locked_paths(conn, owned_paths_for_rows(selected))
        if overlapping:
            skipped.extend(DispatchSkippedTask(task_id=row["id"], reason=f"owned path is locked: {overlapping}") for row in selected)
            selected = []
            lock_keys = []
        elif lock_keys and not acquire_locks(
            conn,
            lock_keys,
            owner,
            ttl_seconds=lock_ttl_seconds,
            trace_context=lock_trace_context,
            actor=actor,
            source="worker_dispatcher",
        ):
            skipped.extend(DispatchSkippedTask(task_id=row["id"], reason="owned path lock could not be acquired") for row in selected)
            selected = []
            lock_keys = []
        record_event(
            conn,
            config,
            actor=actor,
            event_type="worker_dispatch.started",
            target_type="worker_dispatch",
            target_id=sprint_worker_run_id,
            metadata={
                "selected_task_ids": [row["id"] for row in selected],
                "skipped_tasks": [task.__dict__ for task in skipped],
                "max_workers": max_workers,
                "dispatch_owner": owner,
                "execution_mode": "async",
            },
        )

    selected_task_ids = [row["id"] for row in selected]
    concurrent_owned_paths = owned_paths_for_rows(selected)
    try:
        task_results = await execute_selected_tasks_async(
            config,
            selected,
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            plan=plan,
            actor=actor,
            execute_metadata=async_execute_metadata,
            concurrent_owned_paths=concurrent_owned_paths,
            max_workers=max_workers,
            isolate_worktrees=isolate_worktrees,
            worktree_base_ref=worktree_base_ref,
            enforce_tool_loop=enforce_tool_loop,
            max_tool_rounds=max_tool_rounds,
            sprint_plan_id=grouping["sprint_plan_id"],
        )
    finally:
        with transaction(conn):
            release_locks(conn, lock_keys, owner, trace_context=lock_trace_context, actor=actor, source="worker_dispatcher")

    with transaction(conn):
        complete_sprint_worker_run(
            conn,
            config,
            sprint_worker_run_id=sprint_worker_run_id,
            selected_task_ids=selected_task_ids,
            skipped_tasks=skipped,
            task_results=task_results,
            actor=actor,
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="worker_dispatch.completed",
            target_type="worker_dispatch",
            target_id=sprint_worker_run_id,
            metadata={
                "selected_task_ids": selected_task_ids,
                "skipped_tasks": [task.__dict__ for task in skipped],
                "task_results": [result.__dict__ for result in task_results],
                "dispatch_owner": owner,
                "execution_mode": "async",
            },
        )

    return WorkerDispatchResult(
        sprint_worker_run_id=sprint_worker_run_id,
        selected_task_ids=selected_task_ids,
        skipped_tasks=skipped,
        task_results=task_results,
        max_workers=max_workers,
    )


def get_sprint_worker_run(conn: DatabaseConnection, sprint_worker_run_id: str) -> dict[str, object]:
    return get_sprint_worker_run_record(conn, sprint_worker_run_id)


def list_sprint_worker_runs(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    sprint_plan_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, object]]:
    return list_sprint_worker_run_records(conn, project_id=project_id, sprint_plan_id=sprint_plan_id, status=status)


def list_resumable_worker_task_ids(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    limit: int | None = None,
) -> list[str]:
    rows = dispatcher_repo.list_running_task_ids(conn, project_id=project_id)
    task_ids: list[str] = []
    for row in rows:
        if has_resumable_worker_team(conn, row["id"]):
            task_ids.append(row["id"])
            if limit is not None and len(task_ids) >= limit:
                break
    return task_ids
