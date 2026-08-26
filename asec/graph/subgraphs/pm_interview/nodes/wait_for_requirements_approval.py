from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.results import MainTickActionResult
from asec.planning.requirements import check_completeness
from asec.tracing import TraceContext

from ..common import append_pm_action, state_project_id


def wait_for_requirements_approval_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    project_id = state_project_id(state)
    status = check_completeness(conn, project_id)
    append_pm_action(
        state,
        MainTickActionResult(
            action_type="requirements.approval.wait",
            target_type="requirements",
            target_id=project_id,
            status="blocked",
            summary="complete requirements are waiting for operator approval",
            metadata={"approval_status": status["approval_status"]},
        ),
    )
    return NodeResult(
        status="blocked",
        summary="Requirements are waiting for operator approval",
        output={"approval_status": status["approval_status"]},
        metadata={"approval_status": status["approval_status"]},
    )
