from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.results import MainTickActionResult
from asec.planning.pm import ask_next_questions
from asec.tracing import TraceContext

from ..common import append_pm_action, state_actor, state_config, state_project_id


def ask_client_questions_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    config = state_config(state)
    project_id = state_project_id(state)
    questions = ask_next_questions(conn, config, project_id, actor=state_actor(state), limit=3)
    append_pm_action(
        state,
        MainTickActionResult(
            action_type="pm_interview.ask_client_questions",
            target_type="project",
            target_id=project_id,
            status="blocked",
            summary=f"asked {len(questions)} PM interview question(s); waiting for answers",
            metadata={"questions": questions},
        ),
    )
    return NodeResult(
        status="blocked",
        summary=f"Asked {len(questions)} PM interview question(s)",
        output={"questions": questions},
        metadata={"question_count": len(questions)},
    )
