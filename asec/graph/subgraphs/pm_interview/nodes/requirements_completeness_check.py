from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.planning.pm import list_interview_turns
from asec.planning.requirements import check_completeness, get_requirements
from asec.tracing import TraceContext

from ..common import state_project_id


def requirements_completeness_check_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    project_id = state_project_id(state)
    status = check_completeness(conn, project_id)
    requirements = get_requirements(conn, project_id)
    pending_turn_ids = [
        turn["id"]
        for turn in list_interview_turns(conn, project_id)
        if not str(turn["answer"] or "").strip()
    ]
    output = {
        "complete": status["complete"],
        "missing": status["missing"],
        "approval_status": status["approval_status"],
        "summary": requirements["summary"],
        "pending_turn_ids": pending_turn_ids,
    }
    return NodeResult(
        status="succeeded",
        summary="Requirements completeness checked",
        output=output,
        metadata={
            "complete": status["complete"],
            "missing_count": len(status["missing"]),
            "approval_status": status["approval_status"],
            "pending_turn_count": len(pending_turn_ids),
        },
    )
