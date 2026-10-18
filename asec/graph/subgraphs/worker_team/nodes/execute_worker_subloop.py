from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.tracing import TraceContext
from asec.worker.direct_validation import (
    can_execute_direct_parent_validation,
    run_direct_parent_validation_subloop,
)
from asec.worker.team_evidence import worker_team_memory_packet
from asec.worker.worker_subloops import run_worker_subloop_until_terminal_async
from asec.worker.worker_teams import worker_team_task_plan

from .common import state_actor, state_bool, state_client, state_config, state_int, state_plan, state_task_id


async def execute_worker_subloop_node(conn: DatabaseConnection, context: TraceContext, state: GraphState) -> NodeResult:
    team_task = state.get("worker_team_task")
    if not isinstance(team_task, dict):
        raise ValueError("execute worker subloop node requires prepared worker team task")
    worker_team_id = str(state["worker_team_id"])
    config = state_config(state)
    scoped_plan = worker_team_task_plan(
        team_task,
        state_plan(state),
        team_memory=worker_team_memory_packet(
            conn,
            config,
            worker_team_id=worker_team_id,
            current_team_task=team_task,
        ),
    )
    if can_execute_direct_parent_validation(team_task):
        result = await run_direct_parent_validation_subloop(
            conn,
            config,
            task_id=state_task_id(state),
            team_task=team_task,
            plan=scoped_plan,
            sprint_plan_id=state.get("sprint_plan_id"),
            actor=state_actor(state),
            started_by=state_actor(state),
            review_actor="team_lead",
        )
    else:
        result = await run_worker_subloop_until_terminal_async(
            conn,
            config,
            task_id=state_task_id(state),
            worker_subloop_id=team_task.get("worker_subloop_id") if team_task.get("status") == "running" else None,
            client=state_client(state, "worker_client"),
            team_lead_client=state_client(state, "team_lead_client"),
            plan=scoped_plan,
            sprint_plan_id=state.get("sprint_plan_id"),
            actor=state_actor(state),
            started_by=state_actor(state),
            review_actor="team_lead",
            metadata={
                **(state.get("execute_metadata") or {"mode": "worker_team_graph"}),
                "worker_team_id": worker_team_id,
                "worker_team_task_id": str(team_task["id"]),
                "worker_team_task_metadata": team_task.get("metadata") if isinstance(team_task.get("metadata"), dict) else {},
                "validation_scope": (team_task.get("metadata") if isinstance(team_task.get("metadata"), dict) else {}).get(
                    "validation_scope", "slice"
                ),
            },
            concurrent_owned_paths=state.get("concurrent_owned_paths") or [],
            isolate_worktree=state_bool(state, "isolate_worktree", False),
            worktree_base_ref=str(state.get("worktree_base_ref") or "HEAD"),
            enforce_tool_loop=state_bool(state, "enforce_tool_loop", True),
            max_tool_rounds=state_int(state, "max_tool_rounds", 3),
            trace_context=context,
        )
    state["worker_subloop_result"] = result
    return NodeResult(
        status=result.status,
        summary=f"Worker subloop finished with status {result.status}",
        output=result.to_dict(),
        metadata={
            "worker_team_id": worker_team_id,
            "worker_team_task_id": str(team_task["id"]),
            "worker_subloop_id": result.worker_subloop_id,
            "review_count": len(result.review_ids),
            "attempt_count": len(result.attempt_results),
        },
    )
