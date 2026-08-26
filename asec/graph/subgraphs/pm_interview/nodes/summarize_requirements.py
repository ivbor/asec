from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.results import MainTickActionResult
from asec.planning.requirements import summarize_requirements
from asec.tracing import TraceContext

from ..common import append_pm_action, state_actor, state_config, state_project_id


def summarize_requirements_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    config = state_config(state)
    project_id = state_project_id(state)
    summary = summarize_requirements(conn, config, project_id, actor=state_actor(state))
    append_pm_action(
        state,
        MainTickActionResult(
            action_type="requirements.summarize",
            target_type="requirements",
            target_id=project_id,
            status="done",
            summary="summarized complete requirements",
            metadata={"summary": summary},
        ),
    )
    return NodeResult(
        status="succeeded",
        summary="Requirements summarized",
        output={"summary": summary},
        metadata={"summary_length": len(summary)},
    )
