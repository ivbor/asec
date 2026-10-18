from __future__ import annotations

from asec.storage.types import DatabaseConnection

from asec.graph import GraphState, NodeResult
from asec.graph.main.results import MainTickActionResult
from asec.tracing import TraceContext
from asec.worker.async_dispatch_jobs import AsyncDispatchJobCreate, create_async_dispatch_job, execute_async_dispatch_job
from asec.worker.worker_dispatcher import list_resumable_worker_task_ids

from .common import append_actions, state_actor, state_config, state_project_id


async def dispatch_workers_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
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
    resumable_task_ids = list_resumable_worker_task_ids(conn, project_id=project_id, limit=max_workers)
    dispatch_options = {
        "task_ids": resumable_task_ids or None,
        "max_workers": max_workers,
        "execute_metadata": state.get("execute_metadata") or {"mode": "parent_graph_tick"},
        "max_tool_rounds": max_tool_rounds,
        "enforce_tool_loop": enforce_tool_loop,
        "isolate_worktrees": isolate_worktrees,
    }
    job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(
            project_id=project_id,
            dispatch_options=dispatch_options,
            requested_by=actor,
            metadata={"source": "main_tick.dispatch_workers"},
        ),
        actor=actor,
    )
    if not bool(state.get("background_async_worker_dispatch", False)):
        # Worker dispatch owns separate connections for model calls and branch
        # execution.  Persist graph-node writes before entering it; otherwise
        # this graph connection can retain SQLite's writer lock while the
        # worker connection records its first runtime/model event.
        conn.commit()
        execution = await execute_async_dispatch_job(
            conn,
            config,
            job_id,
            client_factory=client_factory,
            team_lead_client_factory=team_lead_client_factory,
            actor=actor,
        )
        dispatch_result = execution.dispatch_result
        action = MainTickActionResult(
            action_type="worker.dispatch",
            target_type="project" if project_id is not None else "workspace",
            target_id=project_id or "all",
            status="done",
            summary="dispatched workers through async job",
            metadata={
                "async_dispatch_job_id": job_id,
                "sprint_worker_run_id": dispatch_result.sprint_worker_run_id if dispatch_result is not None else None,
                "task_result_count": len(dispatch_result.task_results) if dispatch_result is not None else 0,
            },
        )
        append_actions(state, [action])
        state["dispatch_result"] = dispatch_result
        return NodeResult(
            status="succeeded",
            summary=action.summary,
            output={"actions": [action.__dict__], "async_dispatch_job_id": job_id},
            metadata={
                "action_count": 1,
                "task_result_count": len(dispatch_result.task_results) if dispatch_result is not None else 0,
                "async_dispatch_job_id": job_id,
            },
        )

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
