from __future__ import annotations

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.graph.main.actions import gate_pending_code_audit_triggers
from asec.tracing import TraceContext

from .common import append_actions, node_result, state_project_id


def gate_code_audits_node(conn: sqlite3.Connection, _context: TraceContext, state: GraphState) -> NodeResult:
    actions = gate_pending_code_audit_triggers(conn, project_id=state_project_id(state))
    append_actions(state, actions)
    return node_result("gate_code_audits", actions)
