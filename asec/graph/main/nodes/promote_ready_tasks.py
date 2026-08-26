from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.actions import move_planned_tasks_to_ready
from asec.tracing import TraceContext

from .common import append_actions, node_result, state_actor, state_config, state_project_id


def promote_ready_tasks_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    actions = move_planned_tasks_to_ready(
        conn,
        state_config(state),
        project_id=state_project_id(state),
        actor=state_actor(state),
    )
    append_actions(state, actions)
    return node_result("promote_ready_tasks", actions)
