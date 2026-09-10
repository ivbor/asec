"""Worker dispatch branch execution and parallel fanout.

This module is the dispatch execution hub after task selection and lock
acquisition. It runs one parent task through the worker-team subgraph, fans one
broad task into parallel worker-team branches when decomposition yields several
assignments, and records branch/group trace events around those graph runs.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable

from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event
from asec.model_clients.base import ModelClient
from asec.planning.team_plans import mark_team_package_completed
from asec.runtime.config import Config
from asec.storage.db import connect, transaction
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event
from asec.worker.dispatch_results import DispatchTaskResult, dispatch_result_from_subloop_result
from asec.worker.dispatch_team_tasks import (
    prepare_engineering_team_assignments,
    prepare_worker_team_slice,
    record_worker_team_slice_result,
    team_task_status_from_subloop_status,
)
from asec.worker.direct_validation import (
    can_execute_direct_parent_validation,
    run_direct_parent_validation_subloop,
)
from asec.worker.storage.repositories import worker_dispatcher as dispatcher_repo
from asec.worker.team_evidence import worker_team_memory_packet
from asec.worker.worker_subloops import run_worker_subloop_until_terminal_async
from asec.worker.worker_teams import worker_team_task_plan


ClientFactory = Callable[[], ModelClient]


def execute_selected_tasks(
    config: Config,
    rows: list[sqlite3.Row],
    *,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    max_workers: int,
    isolate_worktrees: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
) -> list[DispatchTaskResult]:
    if not rows:
        return []
    if len(rows) == 1 and max_workers > 1:
        return execute_one_worker_team_parallel(
            config,
            rows[0]["id"],
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            plan=plan,
            actor=actor,
            execute_metadata=execute_metadata,
            concurrent_owned_paths=concurrent_owned_paths,
            max_team_slices=max_workers,
            isolate_worktree=isolate_worktrees,
            worktree_base_ref=worktree_base_ref,
            enforce_tool_loop=enforce_tool_loop,
            max_tool_rounds=max_tool_rounds,
            sprint_plan_id=sprint_plan_id,
        )
    if max_workers == 1:
        return [
            execute_one(
                config,
                row["id"],
                client_factory,
                team_lead_client_factory,
                plan,
                actor,
                execute_metadata,
                concurrent_owned_paths,
                isolate_worktrees,
                worktree_base_ref,
                enforce_tool_loop,
                max_tool_rounds,
                sprint_plan_id,
            )
            for row in rows
        ]
    results: list[DispatchTaskResult] = []
    with ThreadPoolExecutor(max_workers=min(max_workers, len(rows))) as executor:
        futures = {
            executor.submit(
                execute_one,
                config,
                row["id"],
                client_factory,
                team_lead_client_factory,
                plan,
                actor,
                execute_metadata,
                concurrent_owned_paths,
                isolate_worktrees,
                worktree_base_ref,
                enforce_tool_loop,
                max_tool_rounds,
                sprint_plan_id,
            ): row["id"]
            for row in rows
        }
        for future in as_completed(futures):
            results.append(future.result())
    return sorted(results, key=lambda result: rows.index(next(row for row in rows if row["id"] == result.task_id)))


async def execute_selected_tasks_async(
    config: Config,
    rows: list[sqlite3.Row],
    *,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    max_workers: int,
    isolate_worktrees: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
) -> list[DispatchTaskResult]:
    if not rows:
        return []
    if len(rows) == 1 and max_workers > 1:
        return await execute_one_worker_team_parallel_async(
            config,
            rows[0]["id"],
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            plan=plan,
            actor=actor,
            execute_metadata=execute_metadata,
            concurrent_owned_paths=concurrent_owned_paths,
            max_team_slices=max_workers,
            isolate_worktree=isolate_worktrees,
            worktree_base_ref=worktree_base_ref,
            enforce_tool_loop=enforce_tool_loop,
            max_tool_rounds=max_tool_rounds,
            sprint_plan_id=sprint_plan_id,
        )
    tasks = [
        execute_one_async(
            config,
            row["id"],
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            plan=plan,
            actor=actor,
            execute_metadata=execute_metadata,
            concurrent_owned_paths=concurrent_owned_paths,
            isolate_worktree=isolate_worktrees,
            worktree_base_ref=worktree_base_ref,
            enforce_tool_loop=enforce_tool_loop,
            max_tool_rounds=max_tool_rounds,
            sprint_plan_id=sprint_plan_id,
        )
        for row in rows[:max_workers]
    ]
    results = await asyncio.gather(*tasks)
    order = {row["id"]: index for index, row in enumerate(rows)}
    return sorted(results, key=lambda result: order.get(result.task_id, 0))


def execute_one(
    config: Config,
    task_id: str,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    isolate_worktree: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
) -> DispatchTaskResult:
    conn = connect(config)
    try:
        try:
            from asec.graph import run_graph
            from asec.graph.subgraphs.worker_team import build_worker_team_task_graph

            graph_result = run_graph(
                conn,
                build_worker_team_task_graph(),
                state={
                    "config": config,
                    "task_id": task_id,
                    "plan": plan,
                    "worker_client": client_factory(),
                    "team_lead_client": team_lead_client_factory(),
                    "actor": actor,
                    "execute_metadata": execute_metadata or {"mode": "parallel_dispatch"},
                    "concurrent_owned_paths": concurrent_owned_paths,
                    "isolate_worktree": isolate_worktree,
                    "worktree_base_ref": worktree_base_ref,
                    "enforce_tool_loop": enforce_tool_loop,
                    "max_tool_rounds": max_tool_rounds,
                    "sprint_plan_id": sprint_plan_id,
                },
                actor=actor,
            )
            task_result = graph_result.state["dispatch_task_result"]
            conn.commit()
        except Exception as exc:
            conn.rollback()
            _block_task_for_decomposition_validation_error(conn, config, task_id=task_id, exc=exc, actor=actor)
            return DispatchTaskResult(
                task_id=task_id,
                worker_run_id=None,
                result_ref=None,
                error=f"{type(exc).__name__}: {exc}",
            )
        return task_result
    finally:
        conn.close()


async def execute_one_async(
    config: Config,
    task_id: str,
    *,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    isolate_worktree: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
) -> DispatchTaskResult:
    conn = connect(config)
    try:
        try:
            with transaction(conn):
                worker_team_id, team_task = prepare_worker_team_slice(
                    conn,
                    config,
                    task_id=task_id,
                    plan=plan,
                    team_lead_client=team_lead_client_factory(),
                    actor=actor,
                )
        except Exception as exc:
            conn.rollback()
            _block_task_for_decomposition_validation_error(conn, config, task_id=task_id, exc=exc, actor=actor)
            return DispatchTaskResult(task_id=task_id, worker_run_id=None, result_ref=None, error=f"{type(exc).__name__}: {exc}")
    finally:
        conn.close()
    return await execute_worker_team_task_async(
        config,
        task_id,
        worker_team_id,
        team_task,
        client=client_factory(),
        team_lead_client=team_lead_client_factory(),
        plan=plan,
        actor=actor,
        execute_metadata=execute_metadata,
        concurrent_owned_paths=concurrent_owned_paths,
        isolate_worktree=isolate_worktree,
        worktree_base_ref=worktree_base_ref,
        enforce_tool_loop=enforce_tool_loop,
        max_tool_rounds=max_tool_rounds,
        sprint_plan_id=sprint_plan_id,
    )


def execute_one_worker_team_parallel(
    config: Config,
    task_id: str,
    *,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    max_team_slices: int,
    isolate_worktree: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
) -> list[DispatchTaskResult]:
    conn = connect(config)
    try:
        try:
            with transaction(conn):
                team_assignments = prepare_engineering_team_assignments(
                    conn,
                    config,
                    task_id=task_id,
                    plan=plan,
                    engineering_lead_client=team_lead_client_factory(),
                    max_parallel_teams=max_team_slices,
                    actor=actor,
                )
                project_id = task_project_id(conn, task_id)
        except Exception as exc:
            conn.rollback()
            _block_task_for_decomposition_validation_error(conn, config, task_id=task_id, exc=exc, actor=actor)
            return [
                DispatchTaskResult(
                    task_id=task_id,
                    worker_run_id=None,
                    result_ref=None,
                    error=f"{type(exc).__name__}: {exc}",
                )
            ]
    finally:
        conn.close()

    if len(team_assignments) == 1:
        worker_team_id, team_task = team_assignments[0]
        return [
            execute_worker_team_task(
                config,
                task_id,
                worker_team_id,
                team_task,
                client=client_factory(),
                team_lead_client=team_lead_client_factory(),
                plan=plan,
                actor=actor,
                execute_metadata=execute_metadata,
                concurrent_owned_paths=concurrent_owned_paths,
                isolate_worktree=isolate_worktree,
                worktree_base_ref=worktree_base_ref,
                enforce_tool_loop=enforce_tool_loop,
                max_tool_rounds=max_tool_rounds,
                sprint_plan_id=sprint_plan_id,
            )
        ]

    parallel_context = TraceContext.new_graph_run(project_id=project_id, task_id=task_id)
    record_parallel_event_with_new_connection(
        config,
        "parallel.group.started",
        context=parallel_context,
        actor=actor,
        source="worker_dispatcher.parallel_team_assignments",
        summary=f"Started parallel worker-team fanout for {len(team_assignments)} team task(s)",
        status="started",
        metadata={"branch_count": len(team_assignments), "max_team_slices": max_team_slices},
    )
    results: list[DispatchTaskResult] = []
    with ThreadPoolExecutor(max_workers=min(max_team_slices, len(team_assignments))) as executor:
        record_parallel_event_with_new_connection(
            config,
            "parallel.group.join.started",
            context=parallel_context,
            actor=actor,
            source="worker_dispatcher.parallel_team_assignments",
            summary="Waiting for parallel worker-team branches",
            status="started",
            metadata={"branch_count": len(team_assignments)},
        )
        futures = {
            executor.submit(
                execute_worker_team_task,
                config,
                task_id,
                worker_team_id,
                team_task,
                client_factory(),
                team_lead_client_factory(),
                plan,
                actor,
                execute_metadata,
                concurrent_owned_paths,
                isolate_worktree,
                worktree_base_ref,
                enforce_tool_loop,
                max_tool_rounds,
                sprint_plan_id,
                parallel_context,
            ): team_task["id"]
            for worker_team_id, team_task in team_assignments
        }
        for future in as_completed(futures):
            results.append(future.result())
    order = {team_task["id"]: index for index, (_, team_task) in enumerate(team_assignments)}
    sorted_results = sorted(results, key=lambda result: order.get(result.worker_team_task_id or "", 0))
    record_parallel_event_with_new_connection(
        config,
        "parallel.group.join.finished",
        context=parallel_context,
        actor=actor,
        source="worker_dispatcher.parallel_team_assignments",
        summary=f"Joined {len(sorted_results)} parallel worker-team branch result(s)",
        status="finished",
        metadata={
            "branch_count": len(team_assignments),
            "result_count": len(sorted_results),
            "error_count": len([result for result in sorted_results if result.error]),
        },
    )
    return sorted_results


async def execute_one_worker_team_parallel_async(
    config: Config,
    task_id: str,
    *,
    client_factory: ClientFactory,
    team_lead_client_factory: ClientFactory,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    max_team_slices: int,
    isolate_worktree: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
) -> list[DispatchTaskResult]:
    conn = connect(config)
    try:
        try:
            with transaction(conn):
                team_assignments = prepare_engineering_team_assignments(
                    conn,
                    config,
                    task_id=task_id,
                    plan=plan,
                    engineering_lead_client=team_lead_client_factory(),
                    max_parallel_teams=max_team_slices,
                    actor=actor,
                )
                project_id = task_project_id(conn, task_id)
        except Exception as exc:
            conn.rollback()
            _block_task_for_decomposition_validation_error(conn, config, task_id=task_id, exc=exc, actor=actor)
            return [
                DispatchTaskResult(
                    task_id=task_id,
                    worker_run_id=None,
                    result_ref=None,
                    error=f"{type(exc).__name__}: {exc}",
                )
            ]
    finally:
        conn.close()

    parallel_context = TraceContext.new_graph_run(project_id=project_id, task_id=task_id)
    record_parallel_event_with_new_connection(
        config,
        "parallel.group.started",
        context=parallel_context,
        actor=actor,
        source="worker_dispatcher.async_parallel_team_assignments",
        summary=f"Started async parallel worker-team fanout for {len(team_assignments)} team task(s)",
        status="started",
        metadata={"branch_count": len(team_assignments), "max_team_slices": max_team_slices, "execution_mode": "async"},
    )
    record_parallel_event_with_new_connection(
        config,
        "parallel.group.join.started",
        context=parallel_context,
        actor=actor,
        source="worker_dispatcher.async_parallel_team_assignments",
        summary="Waiting for async parallel worker-team branches",
        status="started",
        metadata={"branch_count": len(team_assignments), "execution_mode": "async"},
    )
    results = await asyncio.gather(
        *[
            execute_worker_team_task_async(
                config,
                task_id,
                worker_team_id,
                team_task,
                client=client_factory(),
                team_lead_client=team_lead_client_factory(),
                plan=plan,
                actor=actor,
                execute_metadata=execute_metadata,
                concurrent_owned_paths=concurrent_owned_paths,
                isolate_worktree=isolate_worktree,
                worktree_base_ref=worktree_base_ref,
                enforce_tool_loop=enforce_tool_loop,
                max_tool_rounds=max_tool_rounds,
                sprint_plan_id=sprint_plan_id,
                trace_context=parallel_context,
            )
            for worker_team_id, team_task in team_assignments
        ]
    )
    order = {team_task["id"]: index for index, (_, team_task) in enumerate(team_assignments)}
    sorted_results = sorted(results, key=lambda result: order.get(result.worker_team_task_id or "", 0))
    record_parallel_event_with_new_connection(
        config,
        "parallel.group.join.finished",
        context=parallel_context,
        actor=actor,
        source="worker_dispatcher.async_parallel_team_assignments",
        summary=f"Joined {len(sorted_results)} async parallel worker-team branch result(s)",
        status="finished",
        metadata={
            "branch_count": len(team_assignments),
            "result_count": len(sorted_results),
            "error_count": len([result for result in sorted_results if result.error]),
            "execution_mode": "async",
        },
    )
    return sorted_results


def execute_worker_team_task(
    config: Config,
    task_id: str,
    worker_team_id: str,
    team_task: dict[str, object],
    client: ModelClient,
    team_lead_client: ModelClient,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    isolate_worktree: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
    trace_context: TraceContext | None = None,
) -> DispatchTaskResult:
    conn = connect(config)
    branch_context = (trace_context or TraceContext.new_graph_run(task_id=task_id)).with_worker_team(
        worker_team_id=worker_team_id,
        worker_team_task_id=str(team_task["id"]),
    )
    try:
        try:
            from asec.graph import run_graph
            from asec.graph.subgraphs.worker_team import build_prepared_worker_team_task_graph

            record_parallel_event_with_new_connection(
                config,
                "parallel.branch.started",
                context=branch_context,
                actor=actor,
                source="worker_dispatcher.worker_team_branch",
                summary=f"Started worker-team branch {team_task['id']}",
                status="started",
                target_type="worker_team_task",
                target_id=str(team_task["id"]),
                metadata={"worker_team_id": worker_team_id, "worker_team_task_id": str(team_task["id"])},
            )
            if can_execute_direct_parent_validation(team_task):
                result = run_direct_parent_validation_subloop(
                    conn,
                    config,
                    task_id=task_id,
                    team_task=team_task,
                    plan=plan,
                    sprint_plan_id=sprint_plan_id,
                    actor=actor,
                    started_by=actor,
                    review_actor="team_lead",
                )
                record_worker_team_slice_result(
                    conn,
                    config,
                    task_id=task_id,
                    worker_team_id=worker_team_id,
                    worker_team_task_id=str(team_task["id"]),
                    result=result,
                    actor=actor,
                )
                task_result = dispatch_result_from_subloop_result(
                    conn,
                    task_id,
                    result,
                    worker_team_id=worker_team_id,
                    worker_team_task_id=str(team_task["id"]),
                )
                package_id = _engineering_team_package_id(team_task)
                if package_id:
                    mark_team_package_completed(
                        conn,
                        config,
                        package_id=package_id,
                        status=team_task_status_from_subloop_status(task_result.worker_subloop_status or "failed"),
                        result_ref=task_result.result_ref,
                        blocker=", ".join(task_result.failures) if task_result.failures else None,
                        actor="engineering_lead",
                    )
                conn.commit()
            else:
                graph_result = run_graph(
                    conn,
                    build_prepared_worker_team_task_graph(),
                    state={
                        "config": config,
                        "task_id": task_id,
                        "plan": plan,
                        "worker_client": client,
                        "team_lead_client": team_lead_client,
                        "actor": actor,
                        "execute_metadata": execute_metadata or {"mode": "parallel_dispatch"},
                        "concurrent_owned_paths": concurrent_owned_paths,
                        "isolate_worktree": isolate_worktree,
                        "worktree_base_ref": worktree_base_ref,
                        "enforce_tool_loop": enforce_tool_loop,
                        "max_tool_rounds": max_tool_rounds,
                        "sprint_plan_id": sprint_plan_id,
                        "worker_team_id": worker_team_id,
                        "worker_team_task": team_task,
                        "worker_team_task_id": str(team_task["id"]),
                    },
                    trace_context=branch_context,
                    actor=actor,
                )
                task_result = graph_result.state["dispatch_task_result"]
                conn.commit()
            record_parallel_event_with_new_connection(
                config,
                "parallel.branch.finished",
                context=branch_context,
                actor=actor,
                source="worker_dispatcher.worker_team_branch",
                summary=f"Finished worker-team branch {team_task['id']}",
                status="finished",
                target_type="worker_team_task",
                target_id=str(team_task["id"]),
                metadata={
                    "worker_team_id": worker_team_id,
                    "worker_team_task_id": str(team_task["id"]),
                    "worker_subloop_status": task_result.worker_subloop_status,
                },
            )
        except Exception as exc:
            conn.rollback()
            record_parallel_event_with_new_connection(
                config,
                "parallel.branch.failed",
                context=branch_context,
                actor=actor,
                source="worker_dispatcher.worker_team_branch",
                summary=f"Failed worker-team branch {team_task['id']}",
                status="failed",
                target_type="worker_team_task",
                target_id=str(team_task["id"]),
                metadata={
                    "worker_team_id": worker_team_id,
                    "worker_team_task_id": str(team_task["id"]),
                    "error": f"{type(exc).__name__}: {exc}",
                },
            )
            return DispatchTaskResult(
                task_id=task_id,
                worker_run_id=None,
                result_ref=None,
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
                error=f"{type(exc).__name__}: {exc}",
            )
        return task_result
    finally:
        conn.close()


async def execute_worker_team_task_async(
    config: Config,
    task_id: str,
    worker_team_id: str,
    team_task: dict[str, object],
    client: ModelClient,
    team_lead_client: ModelClient,
    plan: str | dict[str, object] | list[object] | None,
    actor: str,
    execute_metadata: dict[str, object] | None,
    concurrent_owned_paths: list[str],
    isolate_worktree: bool,
    worktree_base_ref: str,
    enforce_tool_loop: bool,
    max_tool_rounds: int,
    sprint_plan_id: str | None,
    trace_context: TraceContext | None = None,
) -> DispatchTaskResult:
    conn = connect(config)
    branch_context = (trace_context or TraceContext.new_graph_run(task_id=task_id)).with_worker_team(
        worker_team_id=worker_team_id,
        worker_team_task_id=str(team_task["id"]),
    )
    try:
        try:
            record_parallel_event_with_new_connection(
                config,
                "parallel.branch.started",
                context=branch_context,
                actor=actor,
                source="worker_dispatcher.async_worker_team_branch",
                summary=f"Started async worker-team branch {team_task['id']}",
                status="started",
                target_type="worker_team_task",
                target_id=str(team_task["id"]),
                metadata={"worker_team_id": worker_team_id, "worker_team_task_id": str(team_task["id"]), "execution_mode": "async"},
            )
            scoped_plan = worker_team_task_plan(
                team_task,
                plan,
                team_memory=worker_team_memory_packet(
                    conn,
                    config,
                    worker_team_id=worker_team_id,
                    current_team_task=team_task,
                ),
            )
            if can_execute_direct_parent_validation(team_task):
                result = run_direct_parent_validation_subloop(
                    conn,
                    config,
                    task_id=task_id,
                    team_task=team_task,
                    plan=scoped_plan,
                    sprint_plan_id=sprint_plan_id,
                    actor=actor,
                    started_by=actor,
                    review_actor="team_lead",
                )
            else:
                result = await run_worker_subloop_until_terminal_async(
                    conn,
                    config,
                    task_id=task_id,
                    worker_subloop_id=team_task.get("worker_subloop_id") if team_task.get("status") == "running" else None,
                    client=client,
                    team_lead_client=team_lead_client,
                    plan=scoped_plan,
                    sprint_plan_id=sprint_plan_id,
                    actor=actor,
                    started_by=actor,
                    review_actor="team_lead",
                    metadata={
                        **(execute_metadata or {"mode": "async_parallel_dispatch"}),
                        "worker_team_id": worker_team_id,
                        "worker_team_task_id": str(team_task["id"]),
                        "worker_team_task_metadata": team_task.get("metadata") if isinstance(team_task.get("metadata"), dict) else {},
                        "validation_scope": (team_task.get("metadata") if isinstance(team_task.get("metadata"), dict) else {}).get(
                            "validation_scope", "slice"
                        ),
                    },
                    concurrent_owned_paths=concurrent_owned_paths,
                    isolate_worktree=isolate_worktree,
                    worktree_base_ref=worktree_base_ref,
                    enforce_tool_loop=enforce_tool_loop,
                    max_tool_rounds=max_tool_rounds,
                    trace_context=branch_context,
                )
            record_worker_team_slice_result(
                conn,
                config,
                task_id=task_id,
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
                result=result,
                actor=actor,
            )
            task_result = dispatch_result_from_subloop_result(
                conn,
                task_id,
                result,
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
            )
            package_id = _engineering_team_package_id(team_task)
            if package_id:
                mark_team_package_completed(
                    conn,
                    config,
                    package_id=package_id,
                    status=team_task_status_from_subloop_status(task_result.worker_subloop_status or "failed"),
                    result_ref=task_result.result_ref,
                    blocker=", ".join(task_result.failures) if task_result.failures else None,
                    actor="engineering_lead",
                )
            conn.commit()
            record_parallel_event_with_new_connection(
                config,
                "parallel.branch.finished",
                context=branch_context,
                actor=actor,
                source="worker_dispatcher.async_worker_team_branch",
                summary=f"Finished async worker-team branch {team_task['id']}",
                status="finished",
                target_type="worker_team_task",
                target_id=str(team_task["id"]),
                metadata={
                    "worker_team_id": worker_team_id,
                    "worker_team_task_id": str(team_task["id"]),
                    "worker_subloop_status": task_result.worker_subloop_status,
                    "execution_mode": "async",
                },
            )
        except Exception as exc:
            conn.rollback()
            record_parallel_event_with_new_connection(
                config,
                "parallel.branch.failed",
                context=branch_context,
                actor=actor,
                source="worker_dispatcher.async_worker_team_branch",
                summary=f"Failed async worker-team branch {team_task['id']}",
                status="failed",
                target_type="worker_team_task",
                target_id=str(team_task["id"]),
                metadata={
                    "worker_team_id": worker_team_id,
                    "worker_team_task_id": str(team_task["id"]),
                    "error": f"{type(exc).__name__}: {exc}",
                    "execution_mode": "async",
                },
            )
            return DispatchTaskResult(
                task_id=task_id,
                worker_run_id=None,
                result_ref=None,
                worker_team_id=worker_team_id,
                worker_team_task_id=str(team_task["id"]),
                error=f"{type(exc).__name__}: {exc}",
            )
        return task_result
    finally:
        conn.close()


def _engineering_team_package_id(team_task: object) -> str | None:
    if not isinstance(team_task, dict):
        return None
    metadata = team_task.get("metadata")
    if not isinstance(metadata, dict):
        return None
    package_id = metadata.get("engineering_team_package_id")
    return str(package_id) if package_id else None


def task_project_id(conn: DatabaseConnection, task_id: str) -> str:
    row = dispatcher_repo.get_task_project(conn, task_id)
    if row is None:
        raise ValueError(f"task not found: {task_id}")
    return row["project_id"]


def _block_task_for_decomposition_validation_error(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    exc: Exception,
    actor: str,
) -> None:
    error = f"{type(exc).__name__}: {exc}"
    if "team lead decomposition failed validation" not in error:
        return
    with transaction(conn):
        dispatcher_repo.set_task_status(conn, task_id=task_id, status="blocked", updated_at=now())
        record_event(
            conn,
            config,
            actor=actor,
            event_type="task.blocked_by_decomposition_validation",
            target_type="task",
            target_id=task_id,
            metadata={
                "error": error,
                "recommended_action": "reformulate_task_or_adjust_team_decomposition",
            },
        )


def record_parallel_event_with_new_connection(
    config: Config,
    event_type: str,
    *,
    context: TraceContext,
    actor: str,
    source: str,
    summary: str,
    status: str,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, object] | None = None,
) -> None:
    conn = connect(config)
    try:
        record_trace_event(
            conn,
            TraceEventCreate(
                event_type=event_type,
                actor=actor,
                source=source,
                summary=summary,
                context=context,
                target_type=target_type,
                target_id=target_id,
                status=status,
                metadata=metadata or {},
            ),
        )
        conn.commit()
    finally:
        conn.close()
