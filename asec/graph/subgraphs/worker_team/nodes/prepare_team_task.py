from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.tracing import TraceContext
from asec.worker.dispatch_team_tasks import prepare_worker_team_slice

from .common import state_actor, state_client, state_config, state_plan, state_task_id


async def prepare_team_task_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    worker_team_id, team_task = await prepare_worker_team_slice(
        conn,
        state_config(state),
        task_id=state_task_id(state),
        plan=state_plan(state),
        team_lead_client=state_client(state, "team_lead_client"),
        actor=state_actor(state),
    )
    state["worker_team_id"] = worker_team_id
    state["worker_team_task"] = team_task
    state["worker_team_task_id"] = team_task["id"]
    return NodeResult(
        summary="Prepared worker team task",
        output={
            "worker_team_id": worker_team_id,
            "worker_team_task_id": team_task["id"],
            "title": team_task["title"],
            "status": team_task["status"],
        },
        metadata={
            "worker_team_id": worker_team_id,
            "worker_team_task_id": team_task["id"],
            "owned_paths": team_task["owned_paths"],
        },
    )
