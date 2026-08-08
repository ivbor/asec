from __future__ import annotations

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.results import MainTickActionResult
from asec.tracing import TraceContext
from asec.worker.worker_dispatcher import dispatch_parallel_workers, list_resumable_worker_task_ids

from .common import append_actions, state_actor, state_config, state_project_id


def dispatch_workers_node(conn: sqlite3.Connection, _context: TraceContext, state: GraphState) -> NodeResult:
    config = state_config(state)
    client_factory = state.get("client_factory")
    team_lead_client_factory = state.get("team_lead_client_factory")
    if client_factory is None:
        raise ValueError("dispatch_workers node requires state['client_factory']")
    if team_lead_client_factory is None:
        raise ValueError("dispatch_workers node requires state['team_lead_client_factory']")
    actor = state_actor(state)
    project_id = state_project_id(state)
    max_workers = int(state.get("max_workers", 1))
    max_tool_rounds = int(state.get("max_tool_rounds", 3))
    isolate_worktrees = bool(state.get("isolate_worktrees", True))
    resumable_task_ids = list_resumable_worker_task_ids(conn, project_id=project_id, limit=max_workers)
    dispatch_result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=client_factory,
        team_lead_client_factory=team_lead_client_factory,
        task_ids=resumable_task_ids or None,
        project_id=project_id,
        max_workers=max_workers,
        actor=actor,
        execute_metadata=state.get("execute_metadata") or {"mode": "parent_graph_tick"},
        max_tool_rounds=max_tool_rounds,
        isolate_worktrees=isolate_worktrees,
    )
    state["dispatch_result"] = dispatch_result
    action = MainTickActionResult(
        action_type="worker.dispatch",
        target_type="project" if project_id is not None else "workspace",
        target_id=project_id or "all",
        status="done",
        summary=f"dispatched {len(dispatch_result.task_results)} worker task(s)",
        metadata=dispatch_result.to_dict(),
    )
    append_actions(state, [action])
    return NodeResult(
        status="succeeded",
        summary=action.summary,
        output={"actions": [action.__dict__], "dispatch_result": dispatch_result.to_dict()},
        metadata={"action_count": 1, "task_result_count": len(dispatch_result.task_results)},
    )
