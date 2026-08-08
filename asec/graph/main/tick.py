"""Public server tick runner for the main graph.

The runtime topology is declared in `graph.py` and `edges.py`. Tick state and
public result assembly live in `state.py`. This module only validates the caller
contract, invokes the graph runner, records aggregate tick observability, and
optionally repeats ticks for server loop usage.
"""

from __future__ import annotations

import time

import sqlite3

from asec.graph.main.logging import record_tick
from asec.graph.main.results import MainTickResult
from asec.graph.main.state import ClientFactory, MainTickOptions, build_main_tick_state, main_tick_result_from_graph_result
from asec.runtime.config import Config


def run_main_tick(
    conn: sqlite3.Connection,
    config: Config,
    *,
    project_id: str | None = None,
    actor: str = "orchestrator",
    dispatch_workers: bool = False,
    client_factory: ClientFactory | None = None,
    team_lead_client_factory: ClientFactory | None = None,
    max_workers: int = 1,
    max_tool_rounds: int = 3,
    isolate_worktrees: bool = True,
) -> MainTickResult:
    from asec.graph import run_graph
    from asec.graph.main import build_main_tick_graph

    options = MainTickOptions(
        project_id=project_id,
        actor=actor,
        dispatch_workers=dispatch_workers,
        client_factory=client_factory,
        team_lead_client_factory=team_lead_client_factory,
        max_workers=max_workers,
        max_tool_rounds=max_tool_rounds,
        isolate_worktrees=isolate_worktrees,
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
    conn: sqlite3.Connection,
    config: Config,
    *,
    project_id: str | None = None,
    actor: str = "orchestrator",
    interval_seconds: float = 30,
    max_ticks: int | None = None,
    dispatch_workers: bool = False,
    client_factory: ClientFactory | None = None,
    team_lead_client_factory: ClientFactory | None = None,
    max_workers: int = 1,
    max_tool_rounds: int = 3,
    isolate_worktrees: bool = True,
) -> list[MainTickResult]:
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be greater than 0")
    if max_ticks is not None and max_ticks < 1:
        raise ValueError("max_ticks must be at least 1")
    results: list[MainTickResult] = []
    tick_count = 0
    while max_ticks is None or tick_count < max_ticks:
        results.append(
            run_main_tick(
                conn,
                config,
                project_id=project_id,
                actor=actor,
                dispatch_workers=dispatch_workers,
                client_factory=client_factory,
                team_lead_client_factory=team_lead_client_factory,
                max_workers=max_workers,
                max_tool_rounds=max_tool_rounds,
                isolate_worktrees=isolate_worktrees,
            )
        )
        tick_count += 1
        if max_ticks is None or tick_count < max_ticks:
            time.sleep(interval_seconds)
    return results
