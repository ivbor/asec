from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.tracing import TraceContext

from ..common import create_sprint_pm_clarifications, planning_node_result


def pm_reviews_scope_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    clarification = create_sprint_pm_clarifications(conn, state)
    if clarification is not None:
        return clarification
    return planning_node_result("pm_reviews_scope")
