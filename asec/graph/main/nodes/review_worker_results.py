from __future__ import annotations

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.review_actions import review_submitted_worker_results
from asec.tracing import TraceContext

from .common import append_actions, node_result, state_actor, state_config, state_project_id


def review_worker_results_node(conn: sqlite3.Connection, _context: TraceContext, state: GraphState) -> NodeResult:
    actions = review_submitted_worker_results(
        conn,
        state_config(state),
        project_id=state_project_id(state),
        actor=state_actor(state),
    )
    append_actions(state, actions)
    return node_result("review_worker_results", actions)
