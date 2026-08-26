from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.results import MainTickActionResult
from asec.planning.pm import list_interview_turns
from asec.tracing import TraceContext

from ..common import append_pm_action, state_project_id


def receive_client_answer_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    project_id = state_project_id(state)
    pending_turn_ids = [
        turn["id"]
        for turn in list_interview_turns(conn, project_id)
        if not str(turn["answer"] or "").strip()
    ]
    append_pm_action(
        state,
        MainTickActionResult(
            action_type="pm_interview.receive_client_answer",
            target_type="project",
            target_id=project_id,
            status="blocked",
            summary=f"waiting for {len(pending_turn_ids)} PM interview answer(s)",
            metadata={"pending_turn_ids": pending_turn_ids},
        ),
    )
    return NodeResult(
        status="blocked",
        summary=f"Waiting for {len(pending_turn_ids)} PM interview answer(s)",
        output={"pending_turn_ids": pending_turn_ids},
        metadata={"pending_turn_count": len(pending_turn_ids)},
    )
