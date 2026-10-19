from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.review_actions import review_submitted_worker_results
from asec.tracing import TraceContext

from .common import append_actions, node_result, state_actor, state_config, state_project_id


async def review_worker_results_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    actions = await review_submitted_worker_results(
        conn,
        state_config(state),
        project_id=state_project_id(state),
        actor=state_actor(state),
        team_lead_client_factory=state.get("team_lead_client_factory"),
        automatic_team_recovery=bool(state.get("automatic_team_recovery", True)),
    )
    append_actions(state, actions)
    return node_result("review_worker_results", actions)
