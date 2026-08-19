from __future__ import annotations

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.tracing import TraceContext

from ..common import planning_node_result


def pm_context_summary_node(_conn: sqlite3.Connection, _context: TraceContext, _state: GraphState) -> NodeResult:
    return planning_node_result("pm_context_summary")
