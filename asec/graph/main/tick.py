"""Public server tick runner for the main graph.

The runtime topology is declared in `graph.py` and `edges.py`. Tick state and
public result assembly live in `state.py`. This module only validates the caller
contract, invokes the graph runner, records aggregate tick observability, and
optionally repeats ticks for server loop usage.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import asyncio
import time

import sqlite3

from asec.graph.main.logging import record_tick
from asec.graph.main.results import MainTickResult
from asec.graph.main.state import ClientFactory, MainTickOptions, build_main_tick_state, main_tick_result_from_graph_result
from asec.runtime.config import Config
from asec.worker.async_dispatch_jobs import schedule_queued_async_dispatch_jobs


def run_main_tick(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None = None,
    actor: str = "orchestrator",
    dispatch_workers: bool = False,
    client_factory: ClientFactory | None = None,
    team_lead_client_factory: ClientFactory | None = None,
    architecture_client_factory: ClientFactory | None = None,
    engineering_lead_client_factory: ClientFactory | None = None,
    sprint_planner_client_factory: ClientFactory | None = None,
    max_workers: int = 1,
    max_tool_rounds: int = 3,
    enforce_tool_loop: bool = True,
    isolate_worktrees: bool = True,
    async_worker_dispatch: bool = False,
    background_async_worker_dispatch: bool = False,
    execute_metadata: dict[str, object] | None = None,
) -> MainTickResult:
    from asec.graph import run_graph
    from asec.graph.main import build_main_tick_graph

    options = MainTickOptions(
        project_id=project_id,
        actor=actor,
        dispatch_workers=dispatch_workers,
        client_factory=client_factory,
        team_lead_client_factory=team_lead_client_factory,
        architecture_client_factory=architecture_client_factory,
        engineering_lead_client_factory=engineering_lead_client_factory,
        sprint_planner_client_factory=sprint_planner_client_factory,
        max_workers=max_workers,
        max_tool_rounds=max_tool_rounds,
        enforce_tool_loop=enforce_tool_loop,
        isolate_worktrees=isolate_worktrees,
        async_worker_dispatch=async_worker_dispatch,
        background_async_worker_dispatch=background_async_worker_dispatch,
        execute_metadata=execute_metadata,
    )
    graph_result = run_graph(
        conn,
        build_main_tick_graph(),
        state=build_main_tick_state(config, options),
        actor=actor,
    )
    tick_result = main_tick_result_from_graph_result(graph_result, project_id=project_id)
    record_tick(conn, config, project_id=project_id, actor=actor, actions=tick_result.actions)
    return tick_result


def run_main_loop(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None = None,
    actor: str = "orchestrator",
    interval_seconds: float = 30,
    max_ticks: int | None = None,
    dispatch_workers: bool = False,
    client_factory: ClientFactory | None = None,
    team_lead_client_factory: ClientFactory | None = None,
    architecture_client_factory: ClientFactory | None = None,
    engineering_lead_client_factory: ClientFactory | None = None,
    sprint_planner_client_factory: ClientFactory | None = None,
    max_workers: int = 1,
    max_tool_rounds: int = 3,
    enforce_tool_loop: bool = True,
    isolate_worktrees: bool = True,
    async_worker_dispatch: bool = False,
    background_async_worker_dispatch: bool = False,
    execute_metadata: dict[str, object] | None = None,
) -> list[MainTickResult]:
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be greater than 0")
    if max_ticks is not None and max_ticks < 1:
        raise ValueError("max_ticks must be at least 1")
    results: list[MainTickResult] = []
    tick_count = 0
    while max_ticks is None or tick_count < max_ticks:
        try:
            results.append(
                run_main_tick(
                    conn,
                    config,
                    project_id=project_id,
                    actor=actor,
                    dispatch_workers=dispatch_workers,
                    client_factory=client_factory,
                    team_lead_client_factory=team_lead_client_factory,
                    architecture_client_factory=architecture_client_factory,
                    engineering_lead_client_factory=engineering_lead_client_factory,
                    sprint_planner_client_factory=sprint_planner_client_factory,
                    max_workers=max_workers,
                    max_tool_rounds=max_tool_rounds,
                    enforce_tool_loop=enforce_tool_loop,
                    isolate_worktrees=isolate_worktrees,
                    async_worker_dispatch=async_worker_dispatch,
                    background_async_worker_dispatch=background_async_worker_dispatch,
                    execute_metadata=execute_metadata,
                )
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        tick_count += 1
        if max_ticks is None or tick_count < max_ticks:
            time.sleep(interval_seconds)
    return results


async def run_main_loop_async(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None = None,
    actor: str = "orchestrator",
    interval_seconds: float = 30,
    max_ticks: int | None = None,
    dispatch_workers: bool = False,
    client_factory: ClientFactory | None = None,
    team_lead_client_factory: ClientFactory | None = None,
    architecture_client_factory: ClientFactory | None = None,
    engineering_lead_client_factory: ClientFactory | None = None,
    sprint_planner_client_factory: ClientFactory | None = None,
    max_workers: int = 1,
    max_tool_rounds: int = 3,
    enforce_tool_loop: bool = True,
    isolate_worktrees: bool = True,
    async_worker_dispatch: bool = False,
    background_async_worker_dispatch: bool = False,
    execute_metadata: dict[str, object] | None = None,
) -> list[MainTickResult]:
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be greater than 0")
    if max_ticks is not None and max_ticks < 1:
        raise ValueError("max_ticks must be at least 1")
    if background_async_worker_dispatch and (client_factory is None or team_lead_client_factory is None):
        raise ValueError("background_async_worker_dispatch requires worker client factories")
    results: list[MainTickResult] = []
    background_tasks: set[asyncio.Task[object]] = set()
    tick_count = 0
    try:
        while max_ticks is None or tick_count < max_ticks:
            try:
                result = run_main_tick(
                    conn,
                    config,
                    project_id=project_id,
                    actor=actor,
                    dispatch_workers=dispatch_workers,
                    client_factory=client_factory,
                    team_lead_client_factory=team_lead_client_factory,
                    architecture_client_factory=architecture_client_factory,
                    engineering_lead_client_factory=engineering_lead_client_factory,
                    sprint_planner_client_factory=sprint_planner_client_factory,
                    max_workers=max_workers,
                    max_tool_rounds=max_tool_rounds,
                    enforce_tool_loop=enforce_tool_loop,
                    isolate_worktrees=isolate_worktrees,
                    async_worker_dispatch=async_worker_dispatch,
                    background_async_worker_dispatch=background_async_worker_dispatch,
                    execute_metadata=execute_metadata,
                )
                results.append(result)
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            if background_async_worker_dispatch:
                try:
                    schedule_result = await schedule_queued_async_dispatch_jobs(
                        conn,
                        config,
                        project_id=project_id,
                        client_factory=client_factory,
                        team_lead_client_factory=team_lead_client_factory,
                        actor=actor,
                        limit=max_workers,
                    )
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                background_tasks.update(schedule_result.tasks)
                background_tasks = {task for task in background_tasks if not task.done()}
                if schedule_result.scheduled_job_ids:
                    await asyncio.sleep(0)
            tick_count += 1
            if max_ticks is None or tick_count < max_ticks:
                await asyncio.sleep(interval_seconds)
        if background_tasks:
            await asyncio.gather(*background_tasks)
    finally:
        for task in background_tasks:
            if not task.done():
                task.cancel()
    return results
