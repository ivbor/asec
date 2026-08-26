from __future__ import annotations

from asec.storage.types import DatabaseConnection

import asyncio
import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.results import MainTickActionResult
from asec.tracing import TraceContext
from asec.worker.async_dispatch_jobs import AsyncDispatchJobCreate, create_async_dispatch_job, execute_next_queued_async_dispatch_job
from asec.worker.worker_dispatcher import (
    dispatch_parallel_workers,
    list_resumable_worker_task_ids,
)

from .common import append_actions, state_actor, state_config, state_project_id


def dispatch_workers_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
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
    enforce_tool_loop = bool(state.get("enforce_tool_loop", True))
    isolate_worktrees = bool(state.get("isolate_worktrees", True))
    async_worker_dispatch = bool(state.get("async_worker_dispatch", False))
    background_async_worker_dispatch = bool(state.get("background_async_worker_dispatch", False))
    resumable_task_ids = list_resumable_worker_task_ids(conn, project_id=project_id, limit=max_workers)
    dispatch_kwargs = {
        "client_factory": client_factory,
        "team_lead_client_factory": team_lead_client_factory,
        "task_ids": resumable_task_ids or None,
        "project_id": project_id,
        "max_workers": max_workers,
        "actor": actor,
        "execute_metadata": state.get("execute_metadata") or {"mode": "parent_graph_tick"},
        "max_tool_rounds": max_tool_rounds,
        "enforce_tool_loop": enforce_tool_loop,
        "isolate_worktrees": isolate_worktrees,
    }
    if async_worker_dispatch:
        job_id = create_async_dispatch_job(
            conn,
            config,
            AsyncDispatchJobCreate(
                project_id=project_id,
                dispatch_options={
                    "task_ids": resumable_task_ids or None,
                    "max_workers": max_workers,
                    "execute_metadata": state.get("execute_metadata") or {"mode": "parent_graph_tick"},
                    "max_tool_rounds": max_tool_rounds,
                    "enforce_tool_loop": enforce_tool_loop,
                    "isolate_worktrees": isolate_worktrees,
                },
                requested_by=actor,
                metadata={"source": "main_tick.dispatch_workers"},
            ),
            actor=actor,
        )
        if background_async_worker_dispatch:
            action = MainTickActionResult(
                action_type="worker.dispatch",
                target_type="project" if project_id is not None else "workspace",
                target_id=project_id or "all",
                status="queued",
                summary="queued async worker dispatch job",
                metadata={"async_dispatch_job_id": job_id},
            )
            append_actions(state, [action])
            return NodeResult(
                status="succeeded",
                summary=action.summary,
                output={"actions": [action.__dict__], "async_dispatch_job_id": job_id},
                metadata={"action_count": 1, "task_result_count": 0, "async_dispatch_job_id": job_id},
            )
        job_result = asyncio.run(
            execute_next_queued_async_dispatch_job(
                conn,
                config,
                project_id=project_id,
                client_factory=client_factory,
                team_lead_client_factory=team_lead_client_factory,
                actor=actor,
            )
        )
        if job_result is None:
            raise RuntimeError(f"queued async dispatch job was not executable: {job_id}")
        dispatch_result = job_result.dispatch_result
    else:
        dispatch_result = dispatch_parallel_workers(conn, config, **dispatch_kwargs)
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
