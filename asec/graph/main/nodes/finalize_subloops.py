from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.actions import finalize_exhausted_worker_subloops
from asec.tracing import TraceContext

from .common import append_actions, node_result, state_actor, state_config, state_project_id


def finalize_subloops_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    actions = finalize_exhausted_worker_subloops(
        conn,
        state_config(state),
        project_id=state_project_id(state),
        actor=state_actor(state),
    )
    append_actions(state, actions)
    return node_result("finalize_subloops", actions)
