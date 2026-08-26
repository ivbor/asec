from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.actions import assemble_planned_task_contexts
from asec.tracing import TraceContext

from .common import append_actions, node_result, state_actor, state_config, state_project_id


def assemble_task_contexts_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    actions = assemble_planned_task_contexts(
        conn,
        state_config(state),
        project_id=state_project_id(state),
        actor=state_actor(state),
    )
    append_actions(state, actions)
    return node_result("assemble_task_contexts", actions)
